const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

/**
 * Connect to Flask Server-Sent Events using fetch() streaming so the Firebase
 * ID token stays in the Authorization header instead of URL query strings.
 */
export async function subscribeProjectStream({
  projectId,
  getToken,
  onEvent,
  onError,
  signal,
}) {
  const token = await getToken();
  const res = await fetch(`${API_BASE}/api/projects/${projectId}/stream`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "text/event-stream",
    },
    signal,
  });

  if (!res.ok || !res.body) {
    const msg = `Stream connection failed (${res.status})`;
    onError?.(new Error(msg));
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const rawBlock = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        boundary = buffer.indexOf("\n\n");

        if (!rawBlock.trim() || rawBlock.startsWith(":")) continue;

        let eventType = "message";
        const dataLines = [];
        for (const line of rawBlock.split("\n")) {
          if (line.startsWith("event:")) {
            eventType = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length > 0) {
          try {
            const parsed = JSON.parse(dataLines.join("\n"));
            onEvent?.(eventType, parsed);
          } catch {
            // Ignore malformed keep-alive chunk
          }
        }
      }
    }
  } catch (err) {
    if (err.name !== "AbortError") {
      onError?.(err);
    }
  }
}
