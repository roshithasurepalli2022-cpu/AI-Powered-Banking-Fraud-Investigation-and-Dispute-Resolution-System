"""tests/test_persistence.py - File-based storage + restart-resume tests.

Proves the capstone persistence requirements WITHOUT a database:
    - cases live in per-case JSON files under DATA_DIR/cases/
    - audit events append to DATA_DIR/audit.jsonl (append-only JSONL)
    - a paused workflow can be resumed AFTER the in-memory run registry
      is wiped (simulated server restart): LangGraph rebuilds from its
      checkpoint file, ADK rebuilds from the session-state snapshot
      stored inside the case file.
"""

import json
from pathlib import Path

import pytest

import config
from api import routes


def _case_body(case_id: str) -> dict:
    return {"case_id": case_id, "customer_id": "CUST-1024",
            "transaction_id": "TXN-98765",
            "allegation_type": "unauthorized_payment",
            "complaint_text": "I did not make this card purchase at all. "
                              "Please investigate urgently.",
            "reported_location": "Bengaluru",
            "transaction_amount": 45000.0}


def _create_and_investigate(api_client, headers, case_id, framework):
    api_client.post("/cases", json=_case_body(case_id), headers=headers)
    resp = api_client.post(f"/cases/{case_id}/investigate",
                           json={"framework": framework, "use_llm": False},
                           headers=headers)
    assert resp.status_code == 200


def test_case_is_stored_as_json_file(api_client, analyst_headers):
    """POST /cases must produce a readable JSON file, not a DB row."""
    resp = api_client.post("/cases", json=_case_body("BFS-FRD-5001"),
                           headers=analyst_headers)
    assert resp.status_code == 201
    case_file = Path(config.DATA_DIR) / "cases" / "BFS-FRD-5001.json"
    assert case_file.exists()
    record = json.loads(case_file.read_text())
    assert record["status"] == "created"
    assert record["transaction_amount"] == 45000.0
    assert record["reported_location"] == "Bengaluru"


def test_audit_trail_is_append_only_jsonl(api_client, analyst_headers):
    """Audit events land as JSON lines; ids are sequential, file only grows."""
    _create_and_investigate(api_client, analyst_headers, "BFS-FRD-5002", "langgraph")
    audit_file = Path(config.DATA_DIR) / "audit.jsonl"
    assert audit_file.exists()
    lines = [json.loads(l) for l in audit_file.read_text().splitlines()]
    assert [e["id"] for e in lines] == list(range(1, len(lines) + 1))
    types = {e["event_type"] for e in lines}
    assert {"case_created", "investigation_started", "evidence_collected",
            "ai_recommendation_generated"} <= types


@pytest.mark.parametrize("framework", ["langgraph", "adk"])
def test_decision_survives_restart(api_client, analyst_headers, framework):
    """Wipe _ACTIVE_RUNS (simulated restart) -> the gate must still work."""
    _create_and_investigate(api_client, analyst_headers, "BFS-FRD-5003", framework)
    routes._ACTIVE_RUNS.clear()  # server "restarted" - in-memory handle gone

    resp = api_client.post("/cases/BFS-FRD-5003/decision",
                           json={"decision": "approve",
                                 "rationale": "Evidence supports the route."},
                           headers=analyst_headers)
    assert resp.status_code == 200, resp.json()
    assert resp.json()["final_status"] == "routing_approved"

    # The case file itself now holds the recorded decision.
    record = json.loads(
        (Path(config.DATA_DIR) / "cases" / "BFS-FRD-5003.json").read_text())
    assert record["analyst_decision"]["decision"] == "approve"
    assert record["status"] == "routing_approved"


def test_list_cases_endpoint(api_client, analyst_headers):
    """GET /cases powers the home dashboard - must list real stored cases."""
    api_client.post("/cases", json=_case_body("BFS-FRD-5004"), headers=analyst_headers)
    api_client.post("/cases", json=_case_body("BFS-FRD-5005"), headers=analyst_headers)
    resp = api_client.get("/cases", headers=analyst_headers)
    assert resp.status_code == 200
    ids = {c["case_id"] for c in resp.json()["cases"]}
    assert {"BFS-FRD-5004", "BFS-FRD-5005"} <= ids


def test_compare_endpoint_runs_both_frameworks(api_client, analyst_headers):
    """POST /cases/{id}/compare returns both normalized reports + parity."""
    api_client.post("/cases", json=_case_body("BFS-FRD-5006"), headers=analyst_headers)
    resp = api_client.post("/cases/BFS-FRD-5006/compare", headers=analyst_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["identical"] is True
    assert body["langgraph"]["recommendation"]["route"] == \
           body["adk"]["recommendation"]["route"]
    # Comparing must NOT mark the real case as investigated-decided.
    case = api_client.get("/cases/BFS-FRD-5006", headers=analyst_headers).json()
    assert case["status"] == "created"


def test_missing_policy_and_outage_still_work(api_client, analyst_headers):
    """Sanity: the abstention path still flows through file storage."""
    api_client.post("/cases", json=_case_body("BFS-FRD-5007"), headers=analyst_headers)
    resp = api_client.post("/cases/BFS-FRD-5007/investigate",
                           json={"framework": "adk", "use_llm": False},
                           headers=analyst_headers)
    assert resp.status_code == 200
    report = resp.json()["report"]
    assert report["human_review_required"] is True
    assert report["fraud_determination"] == "not_made"
