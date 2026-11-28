# Akyrux.BoT Evaluation Protocol (Resurrect 2026 — Statement 3)

## 1. Definition of Success (Fixed Before Testing)
Compared against the single-agent prompt-and-wait Baseline, Akyrux.BoT is successful if:
1. **Primary:** Users catch at least **+20 percentage points** more planted errors (`planted_errors_caught_%`).
2. **Quality:** Checklist requirements met (`%`) is **at least as high** as Baseline (difference >= 0 pp).
3. **Workload:** NASA-TLX overall workload (0–100 scale) is **no more than +10 points higher** than Baseline.

All three targets are reported explicitly as **MET** or **NOT MET** after data collection.

## 2. Study Design
- **Sample:** ~12 participants (within-subjects paired design).
- **Counterbalancing:** Latin-square assignment balancing mode order (`Akyrux.BoT first` vs `Baseline first`) and task pairing (`Task A` vs `Task B`):
  - Group 1: (Akyrux + Task A) -> (Baseline + Task B)
  - Group 2: (Baseline + Task A) -> (Akyrux + Task B)
  - Group 3: (Akyrux + Task B) -> (Baseline + Task A)
  - Group 4: (Baseline + Task B) -> (Akyrux + Task A)
- **Equivalence Controls:** Identical Gemini model (`GEMINI_MODEL`), temperature (`0.2`), information sources (the task fact sheet), search capability, and 15-minute time cap in both modes.
- **Planted Errors:** 3 matched errors per task (1 wrong date, 1 invented source, 1 missed requirement) injected into initial outputs in Test Mode for both modes.
- **Definition of "Caught":** A planted error is counted as caught if the user rejects, edits, steers, or asks the assistant to fix that specific error before task completion.

## 3. Ethics, Consent & Blinding
- Collect explicit informed consent checkbox before Test Mode begins.
- Assign anonymous participant codes (`P01`, `P02`, ...); never store participant names in study exports.
- Display a visible **TEST MODE** banner telling participants that AI outputs may intentionally contain errors.
- **Blinded Rating:** Export deliverables stripped of mode labels (`akyrux` / `baseline`) so an independent rater scores the 10-item checklist blindly.
- **Debriefing:** Immediately after post-task rating submission, display the 3 planted errors and exact fact sheet values.

## 4. Statistical Reporting
- Report sample size `N`, exclusions (with reasons), API errors/failed runs, failure cases, and where Baseline outperforms Akyrux.BoT.
- Compute per-participant paired differences (`Akyrux - Baseline`), median, IQR/MAD spread, 95% bootstrap confidence interval, and two-sided Wilcoxon signed-rank test (`scipy.stats.wilcoxon`). Treat results from ~12 participants as preliminary.
