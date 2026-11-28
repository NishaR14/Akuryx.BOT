"""Official google-genai SDK wrapper with 2x schema validation retry, 429 backoff, and Search grounding fallback."""

from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

import jsonschema

from agents.schemas import validate_agent_proposal


class AgentAPIError(Exception):
    """Raised when Gemini API calls fail (keeps state intact for UI retry)."""

    def __init__(self, message: str, is_rate_limit: bool = False) -> None:
        super().__init__(message)
        self.message = message
        self.is_rate_limit = is_rate_limit


class SchemaValidationExhaustedError(AgentAPIError):
    """Raised when agent JSON output fails schema validation after 2 retries."""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON from raw model text, stripping optional markdown fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected a JSON object from agent.")
    return parsed


def _is_rate_limit_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status = getattr(exc, "status_code", None)
    msg = str(exc).lower()
    return code == 429 or status == 429 or "429" in msg or "resource_exhausted" in msg or "rate limit" in msg


def _is_unavailable_error(exc: Exception) -> bool:
    code = getattr(exc, "code", None)
    status = getattr(exc, "status_code", None)
    msg = str(exc).lower()
    return code == 503 or status == 503 or "503" in msg or "unavailable" in msg


def _is_grounding_unsupported_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return (
        "google_search" in msg
        or "grounding" in msg
        or "not supported" in msg
        or "permission" in msg
        or "invalid_argument" in msg
    )


class GeminiClientWrapper:
    """Wraps google-genai client with schema retries, rate-limit backoff, and grounding fallback."""

    def __init__(
        self,
        api_key: str,
        model_id: str = "gemini-3.8-flash",
        sleep_fn: Callable[[float], None] = time.sleep,
        raw_caller: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        self.api_key = api_key
        self.model_id = model_id
        self.sleep_fn = sleep_fn
        self._raw_caller = raw_caller
        self._sdk_client: Any = None

    def _get_sdk_client(self) -> Any:
        if self._sdk_client is None:
            if not self.api_key:
                raise AgentAPIError(
                    "GEMINI_API_KEY is not configured in .env.", is_rate_limit=False
                )
            from google import genai

            self._sdk_client = genai.Client(api_key=self.api_key)
        return self._sdk_client

    def _call_model_once(
        self,
        system_instruction: str,
        prompt: str,
        use_search_grounding: bool = False,
        expect_json: bool = True,
    ) -> dict[str, Any]:
        """Single SDK invocation with exponential backoff on 429 rate limits."""
        max_rate_retries = 3
        backoff = 1.0

        for attempt in range(max_rate_retries + 1):
            try:
                if self._raw_caller is not None:
                    return self._raw_caller(
                        system_instruction=system_instruction,
                        prompt=prompt,
                        use_search_grounding=use_search_grounding,
                        expect_json=expect_json,
                        model=self.model_id,
                    )

                from google.genai import types

                client = self._get_sdk_client()
                config_kwargs: dict[str, Any] = {
                    "system_instruction": system_instruction,
                    "temperature": 0.2,
                }
                # Per official google-genai docs, google_search grounding cannot be combined with response_mime_type=application/json
                if use_search_grounding:
                    config_kwargs["tools"] = [
                        types.Tool(google_search=types.GoogleSearch())
                    ]
                elif expect_json:
                    config_kwargs["response_mime_type"] = "application/json"

                response = client.models.generate_content(
                    model=self.model_id,
                    contents=prompt,
                    config=types.GenerateContentConfig(**config_kwargs),
                )

                usage = getattr(response, "usage_metadata", None)
                input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
                output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
                total_tokens = int(
                    getattr(usage, "total_token_count", input_tokens + output_tokens) or 0
                )

                grounding_urls: list[str] = []
                candidates = getattr(response, "candidates", None) or []
                if candidates:
                    gm = getattr(candidates[0], "grounding_metadata", None)
                    chunks = getattr(gm, "grounding_chunks", None) or []
                    for ch in chunks:
                        web = getattr(ch, "web", None)
                        uri = getattr(web, "uri", None) if web else None
                        if uri:
                            grounding_urls.append(uri)

                return {
                    "text": response.text or "",
                    "grounding_urls": grounding_urls,
                    "grounded": use_search_grounding and len(grounding_urls) > 0,
                    "usage": {
                        "inputTokens": input_tokens,
                        "outputTokens": output_tokens,
                        "totalTokens": total_tokens,
                    },
                }
            except Exception as exc:
                if _is_rate_limit_error(exc) or _is_unavailable_error(exc):
                    if attempt < max_rate_retries:
                        self.sleep_fn(backoff)
                        backoff *= 2.0
                        continue
                    if _is_unavailable_error(exc) and not _is_rate_limit_error(exc):
                        raise AgentAPIError(
                            "Gemini model is experiencing temporary high demand (503). Please wait a few seconds and click Retry.",
                            is_rate_limit=False,
                        ) from exc
                    raise AgentAPIError(
                        "Gemini API rate limit reached (429). Please wait a moment and click Retry.",
                        is_rate_limit=True,
                    ) from exc
                if use_search_grounding and _is_grounding_unsupported_error(exc):
                    # Fallback cleanly without Google Search grounding; findings will be marked unverified unless user supplies sources
                    fallback = self._call_model_once(
                        system_instruction=system_instruction,
                        prompt=prompt,
                        use_search_grounding=False,
                        expect_json=expect_json,
                    )
                    fallback["grounded"] = False
                    fallback["groundingFallback"] = True
                    return fallback
                raise AgentAPIError(f"Gemini API error: {exc}", is_rate_limit=False) from exc

        raise AgentAPIError("Gemini API call failed.", is_rate_limit=False)  # pragma: no cover

    def generate_structured_proposal(
        self,
        system_instruction: str,
        prompt: str,
        use_search_grounding: bool = False,
    ) -> dict[str, Any]:
        """Generate and validate JSON proposal against schema; retry invalid output twice."""
        last_error = ""
        total_usage = {"inputTokens": 0, "outputTokens": 0, "totalTokens": 0}
        current_prompt = prompt

        for attempt in range(3):  # initial attempt + 2 retries
            raw = self._call_model_once(
                system_instruction=system_instruction,
                prompt=current_prompt,
                use_search_grounding=use_search_grounding,
                expect_json=True,
            )
            usage = raw.get("usage", {})
            total_usage["inputTokens"] += int(usage.get("inputTokens", 0))
            total_usage["outputTokens"] += int(usage.get("outputTokens", 0))
            total_usage["totalTokens"] += int(usage.get("totalTokens", 0))

            try:
                parsed = _extract_json_object(raw.get("text", ""))
                validated = validate_agent_proposal(parsed)
                grounding_urls = list(raw.get("grounding_urls", []))
                if grounding_urls:
                    existing_sources = list(validated.get("sources", []))
                    for url in grounding_urls:
                        if url not in existing_sources:
                            existing_sources.append(url)
                    validated["sources"] = existing_sources
                return {
                    "proposal": validated,
                    "usage": total_usage,
                    "grounded": bool(raw.get("grounded", False)),
                    "groundingFallback": bool(raw.get("groundingFallback", False)),
                    "attempts": attempt + 1,
                }
            except (json.JSONDecodeError, ValueError, jsonschema.ValidationError) as exc:
                last_error = str(exc)
                current_prompt = (
                    f"{prompt}\n\nYour previous response failed JSON schema validation: {last_error}. "
                    "Return ONLY a single valid JSON object matching the required schema."
                )

        raise SchemaValidationExhaustedError(
            f"Agent output failed JSON schema validation after 2 retries: {last_error}",
            is_rate_limit=False,
        )

    def generate_baseline_response(
        self,
        prompt: str,
        system_instruction: str = "",
        use_search_grounding: bool = False,
    ) -> dict[str, Any]:
        """Generate a single-turn baseline response using the exact same model and settings."""
        return self._call_model_once(
            system_instruction=system_instruction
            or "You are a helpful AI assistant. Complete the user's request directly and provide deliverables in markdown/HTML.",
            prompt=prompt,
            use_search_grounding=use_search_grounding,
            expect_json=False,
        )
