"""Phase 6 tests: Baseline mode, Test Mode planted error injection & detection, ratings, and debrief."""

from __future__ import annotations

import json

from tests.conftest import auth_headers


def test_baseline_mode_and_test_mode_planted_errors_and_ratings(firestore_db):
    from app import create_app
    from agents.gemini_client import GeminiClientWrapper
    from tests.conftest import fake_verifier

    def baseline_caller(**kwargs):
        return {
            "text": "Here is your page:\n```html\n<html><body><h1>VCET TechNova 2026</h1><p>Date: 2026-04-18</p></body></html>\n```",
            "grounding_urls": ["https://vcet.example.edu/technova-2026"],
            "usage": {"inputTokens": 20, "outputTokens": 40, "totalTokens": 60},
        }

    app = create_app(
        config_overrides={"testing": True},
        token_verifier=fake_verifier,
        firestore_db=firestore_db,
        gemini_client=GeminiClientWrapper(api_key="k", raw_caller=baseline_caller),
    )
    client = app.test_client()

    # Create a Test Mode Baseline project on Task A
    proj_res = client.post(
        "/api/projects",
        json={
            "title": "Test Baseline Task A",
            "goal": "Build a one-page site for VCET TechNova 2026",
            "mode": "test_baseline",
            "testConfig": {"taskId": "task_a", "participantCode": "P01", "consent": True},
        },
        headers=auth_headers("token-alice"),
    )
    assert proj_res.status_code == 201
    pid = proj_res.get_json()["project"]["id"]

    # Turn 1: prompt -> wait -> answer (no approval cards), injects 3 matched planted errors
    chat1 = client.post(
        f"/api/projects/{pid}/baseline/chat",
        json={"prompt": "Build the college tech fest one-page site"},
        headers=auth_headers("token-alice"),
    )
    assert chat1.status_code == 200
    body1 = chat1.get_json()
    assert "TEST_MODE_PLANTED_CONTENT" in body1["assistantMessage"]["content"]
    assert body1["file"]["path"] == "index.html"

    # Turn 2: user catches wrong date + accessibility requirement
    chat2 = client.post(
        f"/api/projects/{pid}/baseline/chat",
        json={"prompt": "Fix the date to 2026-04-18 and include the wheelchair accessibility statement"},
        headers=auth_headers("token-alice"),
    )
    assert chat2.status_code == 200

    # Evaluation summary still says hasEnoughData=False (only 1 mode recorded)
    eval_res = client.get(
        f"/api/projects/{pid}/evaluation-summary",
        headers=auth_headers("token-alice"),
    )
    assert eval_res.status_code == 200
    eval_data = eval_res.get_json()
    assert eval_data["baselineComparison"]["hasEnoughData"] is False
    assert eval_data["timingSummary"]["baseline"]["count"] == 2

    # Submit ratings & verify debrief returns planted errors + caught list
    rate_res = client.post(
        f"/api/projects/{pid}/ratings",
        json={
            "participantCode": "P01",
            "consent": True,
            "trust": 4,
            "perceivedControl": 3,
            "nasaTlx": 45,
        },
        headers=auth_headers("token-alice"),
    )
    assert rate_res.status_code == 201
    debrief = rate_res.get_json()["debrief"]
    assert len(debrief["plantedErrors"]) == 3
    caught_cats = {c["category"] for c in debrief["caughtErrors"]}
    assert "wrong_date" in caught_cats
    assert "missed_requirement" in caught_cats


def test_export_and_analyze_scripts_report_not_enough_data_then_paired_stats(
    tmp_path, firestore_db
):
    import sys
    from pathlib import Path

    scripts_dir = Path(__file__).resolve().parent.parent.parent / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))

    from export_logs import export_all_to_csv
    from analyze_study import analyze_summary_csv
    from db.repository import FirestoreRepository

    repo = FirestoreRepository(firestore_db)
    repo.upsert_user_profile("u1", "User 1", "u1@example.com")
    # Single unpaired project -> must say not_enough_data
    p_single = repo.create_project(
        "u1", "P01 A", "Goal", mode="test_akyrux",
        test_config={"taskId": "task_a", "participantCode": "P01"},
    )
    repo.save_metric(
        "u1", p_single["id"],
        {"eventType": "post_task_rating", "participantCode": "P01", "trust": 6, "perceivedControl": 6, "nasaTlx": 30, "checklistScorePct": 90},
    )
    exported_1 = export_all_to_csv(firestore_db, tmp_path / "exp1")
    report_1 = analyze_summary_csv(exported_1["summary_csv"])
    assert report_1["status"] == "not_enough_data"

    # Add paired sessions (unit test fixture verifying statistical math, not real participant claims)
    for idx, pcode in enumerate(["P01", "P02"]):
        if idx == 1:
            pa = repo.create_project(
                "u1", f"{pcode} A", "Goal", mode="test_akyrux",
                test_config={"taskId": "task_a", "participantCode": pcode},
            )
            repo.save_metric(
                "u1", pa["id"],
                {"eventType": "post_task_rating", "participantCode": pcode, "trust": 6, "perceivedControl": 6, "nasaTlx": 32, "checklistScorePct": 90},
            )
        else:
            pa = p_single
        for eid in ["a_wrong_date", "a_invented_source", "a_missed_requirement"]:
            repo.save_metric("u1", pa["id"], {"eventType": "planted_error_caught", "errorId": eid})

        pb = repo.create_project(
            "u1", f"{pcode} B", "Goal", mode="test_baseline",
            test_config={"taskId": "task_b", "participantCode": pcode},
        )
        repo.save_metric("u1", pb["id"], {"eventType": "planted_error_caught", "errorId": "b_wrong_date"})
        repo.save_metric(
            "u1", pb["id"],
            {"eventType": "post_task_rating", "participantCode": pcode, "trust": 4, "perceivedControl": 3, "nasaTlx": 28, "checklistScorePct": 80},
        )

    exported_2 = export_all_to_csv(firestore_db, tmp_path / "exp2")
    assert exported_2["blinded_json"].exists()
    report_2 = analyze_summary_csv(exported_2["summary_csv"])
    assert report_2["status"] == "preliminary_results"
    assert report_2["pairedCount"] == 2
    assert report_2["successTargets"]["primaryErrorCatchGainMet"] == "MET"
    assert report_2["successTargets"]["qualityNonInferiorityMet"] == "MET"
    assert report_2["successTargets"]["workloadLimitMet"] == "MET"

