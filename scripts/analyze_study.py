"""Statistical analysis script for Akyrux.BoT vs Baseline paired study CSV."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import wilcoxon

ROOT_DIR = Path(__file__).resolve().parent.parent
STUDY_CFG_PATH = ROOT_DIR / "study" / "study_config.json"


def bootstrap_ci_median(diffs: list[float], n_boot: int = 2000, seed: int = 42) -> tuple[float, float]:
    """Compute a 95% percentile bootstrap confidence interval for the median difference."""
    rng = np.random.default_rng(seed)
    arr = np.asarray(diffs, dtype=float)
    medians = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        sample = rng.choice(arr, size=len(arr), replace=True)
        medians[i] = float(np.median(sample))
    low, high = np.percentile(medians, [2.5, 97.5])
    return round(float(low), 3), round(float(high), 3)


def analyze_summary_csv(csv_path: Path) -> dict[str, Any]:
    """Analyze exported session CSV without ever fabricating or simulating missing data."""
    with open(STUDY_CFG_PATH, "r", encoding="utf-8") as fh:
        study_cfg = json.load(fh)
    thresholds = study_cfg["successThresholds"]

    with open(csv_path, "r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    by_participant: dict[str, dict[str, dict[str, Any]]] = {}
    exclusions: list[dict[str, str]] = []
    api_error_runs = 0

    for r in rows:
        pcode = r.get("participant_code", "").strip()
        mode_raw = r.get("mode", "")
        if int(r.get("api_error_count") or 0) > 0:
            api_error_runs += 1
        if r.get("status") == "stopped":
            exclusions.append({"participant_code": pcode, "reason": "Session stopped early by user"})
            continue
        if not pcode:
            exclusions.append({"participant_code": "(missing)", "reason": "Missing participant code"})
            continue
        mode_key = "akyrux" if "akyrux" in mode_raw else "baseline"
        by_participant.setdefault(pcode, {})[mode_key] = r

    paired = [
        (pcode, pair["akyrux"], pair["baseline"])
        for pcode, pair in sorted(by_participant.items())
        if "akyrux" in pair and "baseline" in pair
    ]

    if len(paired) < 2:
        return {
            "status": "not_enough_data",
            "message": "Not enough real paired data to run statistical tests (need at least 2 paired participants).",
            "pairedCount": len(paired),
            "exclusions": exclusions,
            "apiErrorRuns": api_error_runs,
        }

    def _summarize_metric(field: str) -> dict[str, Any] | None:
        diffs: list[float] = []
        baseline_wins = 0
        for _, a_row, b_row in paired:
            a_val = a_row.get(field, "")
            b_val = b_row.get(field, "")
            if a_val == "" or b_val == "":
                continue
            diff = float(a_val) - float(b_val)
            diffs.append(diff)
            if diff < 0:
                baseline_wins += 1
        if len(diffs) < 2:
            return None
        arr = np.asarray(diffs, dtype=float)
        iqr = float(np.percentile(arr, 75) - np.percentile(arr, 25))
        ci_low, ci_high = bootstrap_ci_median(diffs)
        try:
            stat = wilcoxon(arr, zero_method="wilcox", alternative="two-sided")
            p_val = float(stat.pvalue)
        except ValueError:
            p_val = 1.0
        return {
            "n": len(diffs),
            "pairedDiffs": [round(d, 3) for d in diffs],
            "medianDiff": round(float(np.median(arr)), 3),
            "iqrSpread": round(iqr, 3),
            "ci95": [ci_low, ci_high],
            "wilcoxonPValue": round(p_val, 5),
            "baselineWinsCount": baseline_wins,
        }

    err_catch = _summarize_metric("planted_errors_caught_pct")
    quality = _summarize_metric("checklist_score_pct")
    tlx = _summarize_metric("nasa_tlx_0_100")
    trust = _summarize_metric("trust_1_7")
    control = _summarize_metric("perceived_control_1_7")

    targets = {
        "primaryErrorCatchGainMet": (
            "MET"
            if err_catch and err_catch["medianDiff"] >= thresholds["minErrorCatchGainPp"]
            else "NOT MET"
        ),
        "qualityNonInferiorityMet": (
            "MET"
            if quality and quality["medianDiff"] >= thresholds["minQualityDiffPp"]
            else "NOT MET"
        ),
        "workloadLimitMet": (
            "MET"
            if tlx and tlx["medianDiff"] <= thresholds["maxNasaTlxIncrease"]
            else "NOT MET"
        ),
    }

    return {
        "status": "preliminary_results",
        "note": "Preliminary within-subjects evaluation; treat statistical outputs as preliminary.",
        "modelId": study_cfg["modelId"],
        "codeVersion": study_cfg["codeVersion"],
        "pairedCount": len(paired),
        "exclusions": exclusions,
        "apiErrorRuns": api_error_runs,
        "metrics": {
            "planted_errors_caught_pct": err_catch,
            "checklist_score_pct": quality,
            "nasa_tlx_0_100": tlx,
            "trust_1_7": trust,
            "perceived_control_1_7": control,
        },
        "successTargets": targets,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze Akyrux.BoT paired study CSV.")
    parser.add_argument("csv_path", type=Path, help="Path to study_sessions_summary.csv")
    args = parser.parse_args()
    report = analyze_summary_csv(args.csv_path)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
