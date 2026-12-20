"""api/routes.py - REST endpoints for the investigation lifecycle.

    POST /cases                         create a dispute case
    GET  /cases                         list all cases (dashboard metrics)
    GET  /cases/{id}                    case details
    POST /cases/{id}/investigate        run AI investigation -> pauses at review
    GET  /cases/{id}/investigation      stored investigation report
    POST /cases/{id}/compare            run BOTH frameworks, side-by-side output
    POST /cases/{id}/decision           analyst approve/reject (enforced gate)
    GET  /cases/{id}/decision           recorded analyst decision
    GET  /cases/{id}/audit              append-only audit history

Every write also appends an audit event. Paused workflow handles live in
_ACTIVE_RUNS (in-memory); if the server restarts they are rebuilt from
durable state - the LangGraph checkpoint file or the stored ADK session
snapshot in the case file.

How it connects: uses orchestration/* (either framework), storage.py
(JSON case files), audit.py (JSONL trail); mounted by main.py.
"""

from fastapi import APIRouter, Depends, HTTPException

import storage
from api.schemas import (AnalystDecisionRequest, ComplaintCreateRequest,
                         InvestigateRequest)
from api.security import get_current_user, require_analyst
from audit import get_audit_history, record_audit_event
from orchestration import google_adk_workflow as adk_wf
from orchestration import langgraph_workflow as lg_wf

router = APIRouter()

# case_id -> {"framework": str, "run": workflow handle (paused state)}
_ACTIVE_RUNS: dict[str, dict] = {}

# The case fields shown in lists/summaries (everything else lives nested
# inside the case file: investigation, evidence_records, analyst_decision).
CASE_SUMMARY_FIELDS = ("case_id", "customer_id", "transaction_id",
                       "allegation_type", "complaint_text", "reported_location",
                       "transaction_amount", "status", "created_by", "created_at")


def _case_or_404(case_id: str) -> dict:
    """Fetch a case or raise a clean 404."""
    case = storage.get_case(case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")
    return case


@router.post("/cases", status_code=201, tags=["Cases"],
             summary="Create a dispute case")
def create_case(body: ComplaintCreateRequest,
                user: dict = Depends(get_current_user)):
    """Register a customer complaint as a new case (audited)."""
    try:
        case = storage.create_case(body.model_dump(), created_by=user["user_id"])
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    record_audit_event(case["case_id"], "case_created", user["user_id"],
                       {"allegation_type": case["allegation_type"]})
    return {k: case.get(k) for k in CASE_SUMMARY_FIELDS}


@router.get("/cases", tags=["Cases"], summary="List all cases")
def list_cases(user: dict = Depends(get_current_user)):
    """Every case, oldest first - powers the home dashboard metrics."""
    return {"cases": [{k: c.get(k) for k in CASE_SUMMARY_FIELDS}
                      for c in storage.list_cases()]}


@router.get("/cases/{case_id}", tags=["Cases"], summary="Get case details")
def read_case(case_id: str, user: dict = Depends(get_current_user)):
    return _case_or_404(case_id)


@router.post("/cases/{case_id}/investigate", tags=["Investigation"],
             summary="Run the AI investigation (pauses at human review)")
def start_investigation(case_id: str, body: InvestigateRequest,
                        user: dict = Depends(get_current_user)):
    """Run the chosen runtime to the human-review gate, persist the report
    and its evidence records, then wait for an analyst decision."""
    case = _case_or_404(case_id)
    if storage.get_analyst_decision(case_id):
        raise HTTPException(status_code=409, detail="Case already decided.")

    complaint_input = {**case, "use_llm": body.use_llm}
    record_audit_event(case_id, "investigation_started", user["user_id"],
                       {"framework": body.framework})

    if body.framework == "langgraph":
        # Durable checkpoint file -> the pause survives server restarts.
        run = lg_wf.start_investigation(
            complaint_input, checkpoint_db=storage.checkpoint_db_path())
        adk_state = None
    else:
        run = adk_wf.start_investigation(complaint_input)
        # ADK sessions are in-memory -> snapshot the paused state into the
        # case file so the review can resume after a restart.
        adk_state = run["state"]
    _ACTIVE_RUNS[case_id] = {"framework": body.framework, "run": run}

    report = run["state"].get("report") or {}
    if not report:
        raise HTTPException(status_code=500,
                            detail=f"Investigation produced no report: {run['state'].get('errors')}")

    storage.save_investigation_result(case_id, body.framework, report,
                                      report["status"], adk_state=adk_state)
    n_ev = storage.save_evidence_records(case_id, report.get("evidence", {}))
    recommendation = report.get("recommendation", {})
    record_audit_event(case_id, "evidence_collected", "system",
                       {"evidence_ids": recommendation.get("evidence_ids"),
                        "records_stored": n_ev})
    record_audit_event(case_id, "policy_retrieved", "system",
                       {"status": report.get("policy", {}).get("status"),
                        "abstention_reason": report.get("policy", {}).get("abstention_reason")})
    record_audit_event(case_id, "ai_recommendation_generated", "system",
                       {"route": recommendation.get("route"),
                        "review_priority": recommendation.get("review_priority"),
                        "citations": recommendation.get("policy_citations_used")})
    storage.update_case_status(case_id, "awaiting_analyst_review")
    return {"case_id": case_id, "framework": body.framework,
            "status": "awaiting_analyst_review", "awaiting": run["awaiting"],
            "report": report}


@router.get("/cases/{case_id}/investigation", tags=["Investigation"],
            summary="Get the stored investigation report")
def read_investigation(case_id: str, user: dict = Depends(get_current_user)):
    result = storage.get_investigation_result(case_id)
    if not result:
        raise HTTPException(status_code=404,
                            detail=f"No investigation found for '{case_id}'.")
    return result


@router.post("/cases/{case_id}/compare", tags=["Investigation"],
             summary="Run BOTH frameworks and compare normalized outputs")
def compare_frameworks(case_id: str, user: dict = Depends(get_current_user)):
    """Side-by-side parity check: runs the same case through LangGraph and
    ADK (deterministic mode) and reports whether the normalized reports
    are identical. Comparison runs do NOT affect the real investigation."""
    case = _case_or_404(case_id)
    complaint_input = {**case, "use_llm": False}

    lg_report = (lg_wf.start_investigation(complaint_input)["state"].get("report") or {})
    adk_report = (adk_wf.start_investigation(complaint_input)["state"].get("report") or {})

    def comparable(report: dict) -> dict:
        # generated_at is the only legitimately-different field.
        return {k: v for k, v in report.items() if k != "generated_at"}

    identical = comparable(lg_report) == comparable(adk_report)
    record_audit_event(case_id, "framework_comparison", user["user_id"],
                       {"identical": identical})
    return {"case_id": case_id, "identical": identical,
            "langgraph": lg_report, "adk": adk_report}


@router.post("/cases/{case_id}/decision", tags=["Human Review"],
             summary="Approve or reject the recommended routing (analyst only)")
def submit_decision(case_id: str, body: AnalystDecisionRequest,
                    user: dict = Depends(require_analyst)):
    """The enforced human gate: resumes the paused workflow, records the
    decision (identity from the auth token) and audits it. If the server
    restarted, the paused workflow is rebuilt from durable state first."""
    _case_or_404(case_id)
    if storage.get_analyst_decision(case_id):
        raise HTTPException(status_code=409,
                            detail="A decision already exists for this case.")
    entry = _ACTIVE_RUNS.get(case_id)
    if not entry:
        # Rebuild the paused workflow from durable storage (post-restart).
        inv = storage.get_investigation_result(case_id)
        if not inv or inv.get("status") != "awaiting_analyst_review":
            raise HTTPException(status_code=409,
                                detail="No investigation is awaiting review for this case.")
        if inv["framework"] == "langgraph":
            run = lg_wf.load_paused_run(
                case_id, checkpoint_db=storage.checkpoint_db_path())
        else:
            run = adk_wf.rebuild_run(case_id, inv.get("adk_pending_state") or {})
        if not run:
            raise HTTPException(status_code=409,
                                detail="Paused workflow state not found; re-run the investigation.")
        entry = {"framework": inv["framework"], "run": run}
        _ACTIVE_RUNS[case_id] = entry

    try:
        if entry["framework"] == "langgraph":
            final = lg_wf.resume_with_decision(
                entry["run"]["graph"], entry["run"]["config"],
                user["user_id"], body.decision, body.rationale)
        else:
            final = adk_wf.resume_with_decision(
                entry["run"], user["user_id"], body.decision, body.rationale)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    record = final.get("analyst_decision")
    if not record:  # e.g. ADK gate caught an invalid decision
        raise HTTPException(status_code=422,
                            detail=f"Decision rejected: {final.get('errors')}")

    storage.save_analyst_decision(case_id, record)
    storage.update_case_status(case_id, final.get("final_status", "decided"))
    record_audit_event(case_id, "analyst_decision", user["user_id"],
                       {"decision": record["decision"],
                        "final_routing": record["final_routing"],
                        "framework": entry["framework"]})
    _ACTIVE_RUNS.pop(case_id, None)
    return {"case_id": case_id, "analyst_decision": record,
            "final_status": final.get("final_status")}


@router.get("/cases/{case_id}/decision", tags=["Human Review"],
            summary="Get the recorded analyst decision")
def read_decision(case_id: str, user: dict = Depends(get_current_user)):
    """Return the stored analyst decision (404 while undecided)."""
    _case_or_404(case_id)
    decision = storage.get_analyst_decision(case_id)
    if not decision:
        raise HTTPException(status_code=404,
                            detail=f"No decision recorded for '{case_id}'.")
    return decision


@router.get("/cases/{case_id}/audit", tags=["Audit"],
            summary="Get the append-only audit history")
def read_audit(case_id: str, user: dict = Depends(get_current_user)):
    _case_or_404(case_id)
    return {"case_id": case_id, "events": get_audit_history(case_id)}
