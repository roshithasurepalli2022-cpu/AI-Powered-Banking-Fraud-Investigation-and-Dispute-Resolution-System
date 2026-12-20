# GEN-AI Case Study – Executive Summary Report

## Details of Submission

- **Participant:** Roshitha Surepalli
- **Case Study:** AI-Powered Banking Fraud Investigation and Dispute Resolution (FinTrust Bank – Unified GenAI, Agentic AI and Devin AI Case Study)
- **Submission reviewed:** `banking_fraud_investigation/` — Python 3.12 project (FastAPI + Streamlit + LangGraph + Google ADK + ChromaDB RAG + pytest)
- **Date:** 2026-12-20
- **Overall Score:** 95 / 100
- **Grade:** Excellent
- **Status:** Pass

**Verification performed by evaluator:** the submitted test suite was executed in the project's own virtualenv — **45/45 tests passed** (117s). `scripts/compare_frameworks.py` was executed — **identical normalized reports on all 3 synthetic cases** across LangGraph and Google ADK. Real run evidence exists in `data/audit.jsonl` (35 events), `data/cases/*.json`, `data/checkpoints.db` and `uvicorn.log`. No automatic refund/freeze/fraud-verdict code path exists; `fraud_determination: "not_made"` is hard-coded in `agents/reporting_agent.py` and `agents/risk_agent.py`. `.env` is gitignored and not tracked — no committed secrets; all data is labeled fictional.

## Evaluation Summary Table

| Submission Complete (Yes/No) | Business Understanding | Architecture Quality | Agent Design Quality | Workflow & Orchestration | GenAI & Policy RAG | Explainability, Audit & Human Governance | API, Security & Testing | Devin Workflow | Implementation Readiness | Score (out of 100) | Key Remarks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Yes | 10/10 | 14/15 | 14/15 | 15/15 | 9/10 | 14/15 | 10/10 | 4/5 | 5/5 | **95** | Both runtimes verified end-to-end on the same cases; human gate enforced in code and RBAC; real RAG citations with abstention and latest-version filtering; comprehensive passing test suite; honest Devin evidence record. Minor gaps: ADK "agents" are deterministic BaseAgent stages (no LlmAgent), audit trail not tamper-evident, no PR/diff artifacts for Devin review. |

**Per-dimension rationale (evidence-based):**

- **Business Understanding (10/10):** Solution directly addresses fragmented evidence and manual review. Every objective is implemented: accelerated intake/evidence gathering, policy-grounded recommendations with citations and audit logs, LangGraph-vs-ADK comparison on the same cases, Devin in a controlled dev workflow, and human-governed operation (`README.md`, `agents/reporting_agent.py` lines 201–204).
- **Architecture & Layered Design (14/15):** All six layers present and cleanly separated — Streamlit UI (`app.py`) → FastAPI (`api/`) → shared agents (`agents/`) → tools/RAG (`tools/`, `rag/`) → file storage + append-only audit (`storage.py`, `audit.py`). The shared-function design makes the two runtimes genuinely interchangeable (same input dict, same `InvestigationReport` schema). Devin is outside the runtime. −1: paused-run registry `_ACTIVE_RUNS` is in-memory (mitigated by checkpoint/ADK-state rebuild) and file-based storage limits concurrency — acceptable for capstone scope.
- **Agent Design & Responsibilities (14/15):** All six agents implemented with exactly the specified outputs: intake yields allegation category, structured facts, summary, unknown fields, validation flags plus injection screening (`complaint_agent.py`); evidence agent returns transaction/device/auth with evidence IDs (`transaction_agent.py`); risk agent emits indicator codes with severities, contradictions, missing evidence and never a verdict (`risk_agent.py`); policy agent cites doc/version/section/chunk or abstains (`policy_agent.py`); reporting agent produces the normalized report with route, priority, rationale and `human_review_required: true` (`reporting_agent.py`); human review records analyst identity, rationale, timestamp, final routing and audit event (`human_review.py`). −1: ADK specialist "agents" are deterministic `BaseAgent` stages wrapping shared functions rather than LLM-driven agents — a documented, defensible choice that enables parity, but structurally thinner than the "specialized agents" ideal. MCP/FastMCP adapters not used (optional).
- **Workflow & Orchestration (15/15):** The full 8-step workflow is implemented and evidenced. LangGraph: explicit `InvestigationState`, `SqliteSaver` durable checkpoints in `data/checkpoints.db`, real `interrupt()`/`Command(resume=...)` gate, `load_paused_run` for post-restart resume (`langgraph_workflow.py`). ADK: `SequentialAgent` coordinators + specialized stage agents, application-level gate injecting the decision via `session_service.append_event` + `state_delta` (`google_adk_workflow.py`). Error handling per node (errors list), tool-outage degradation → `request_additional_information` route (verified by `test_outage_routes_to_request_info`), missing-policy abstention, and identical outputs across runtimes (verified live).
- **GenAI & Policy RAG Quality (9/10):** Constrained prompting with delimited untrusted data, pydantic schema validation, regex fallback when the LLM is unavailable (`complaint_agent.py`); real embeddings + vector search (ChromaDB, all-MiniLM-L6-v2 ONNX); citations carry document, version, effective date, section and chunk_id; relevance-threshold abstention verified (`test_scenario_4_missing_policy_abstains`); latest-version filtering prevents citing superseded policy (`keep_latest_versions`, `test_latest_policy_version_cited`); injection screened, sanitized and schema-bound. −1: heuristic pattern-list screening is bypassable and LLM use is limited to intake extraction (defensible for determinism, but a thin GenAI surface).
- **Explainability, Audit & Human Governance (14/15):** Recommendations cite evidence IDs and chunk-level policy citations with a plain-English rationale; `audit.py` is append-only JSONL with no update/delete path; the gate is enforced three ways — LangGraph `interrupt`/ADK pipeline split, `require_analyst` RBAC (viewer → 403, verified), and `apply_analyst_decision` validation (missing analyst/decision/rationale raises; decision recorded once and never overwritten). Analyst identity comes from the auth token, not the request body. Contradictions (Bengaluru-vs-Mumbai) and pending evidence (unconfirmed auth, unrecognized device) surface as labeled indicators, not verdicts. −1: JSONL is append-only by convention, not tamper-evident (no hashing/signing); the UI "Decision Report" derives "Suspected Fraud"/"Valid Transaction" labels — correctly captioned advisory and post-analyst, but could be misread.
- **API, Security & Testing (10/10):** FastAPI works (verified via `uvicorn.log` and TestClient suite); pydantic validation (ID patterns, length bounds, Literals); bearer auth + role-based authorization enforced; global exception handler returns clean 500s. 45 pytest tests cover validation, security, both workflows, parity and persistence — all scenario areas required (unauthorized, duplicate, missing policy, outage, prompt injection, access control) are tested, plus restart-resume for both runtimes. Test evidence documented in `docs/DEVIN_ASSIGNMENT.md` and re-verified by this evaluator.
- **Devin AI Workflow (4/5):** `docs/DEVIN_ASSIGNMENT.md` records the assignment prompt, 13 executed tasks with verification evidence, a real issues-found-and-fixed table (e.g., `tokenizers` pin, ADK `append_event` fix, `routing_rejectd` bug caught by pytest), an honest scope statement, and an iteration-2 simplification pass with evidence (45 tests, restart-resume both frameworks). −1: no PR/diff review artifacts — review was verified by execution rather than documented diffs.
- **Implementation Readiness (5/5):** Pinned requirements, runnable quick-start, working API + UI + comparison script, durable checkpoints, and a live-walkthrough-ready evidence trail (case JSON files, `audit.jsonl`, checkpoints.db). Stack maps cleanly to responsibilities: FastAPI/Streamlit, Gemini (`google-genai`), pydantic schemas, ChromaDB RAG, LangGraph + `langgraph-checkpoint-sqlite`, Google ADK 2.17.1, file case store, append-only audit, pytest.

## Final Recommendations for Participant

### Strengths to Highlight

- **Both orchestration runtimes genuinely implemented and proven at parity** — LangGraph (state, SQLite checkpoints, `interrupt`) and Google ADK (SequentialAgent coordinators, event-based gate) produce byte-identical normalized reports on all three cases; verified independently by the evaluator, not just claimed.
- **Human governance enforced, not aspirational** — triple enforcement (workflow interrupt, `analyst`-only RBAC, input validation + decision-once persistence); `fraud_determination: "not_made"` hard-coded; no refund/freeze/verdict path anywhere in the codebase.
- **Real RAG with honest abstention** — retrieved citations include document, version, effective date, section and chunk; a distance threshold abstains instead of guessing, and superseded policy versions are filtered out (FT-POL-UNAUTH v1.0 never cited).
- **Engineering rigor** — 45 passing tests across 6 files including restart-resume for both runtimes, outage fallback, injection screening and access control; append-only audit trail with real demo evidence (`data/audit.jsonl`, 35 events).
- **Exceptional documentation honesty** — `DEVIN_ASSIGNMENT.md` records verified executions, real bugs found and fixed, and explicitly scopes what is mocked vs real; module docstrings make the codebase walkthrough-ready.
- **Security touches beyond the brief** — prompt-injection screening and sanitization, delimited untrusted prompting, schema-constrained LLM output, analyst identity taken from the token rather than the request body, generic 500 handler.

### Areas for Improvement

- **ADK agents are deterministic stages, not LLM agents** — consider implementing at least one specialist as an `LlmAgent` (or document more prominently why deterministic stages were chosen) to better demonstrate ADK's agent model; also migrate off deprecated `SequentialAgent` when `Workflow` is usable.
- **Audit trail integrity** — `audit.jsonl` is append-only by code convention only; add hash-chaining or a write-once store to make the trail tamper-evident.
- **Decision Report labeling** — `_classify` in `app.py` auto-derives "Suspected Fraud"/"Valid Transaction" labels; rename to advisory phrasing (e.g., "Escalated for suspected fraud — pending outcome") to avoid any impression of an automated verdict.
- **Devin review artifacts** — attach actual diffs/PR links or review notes, not just an execution log, to evidence "reviewed changes."
- **Operational hardening (future scope)** — static dev tokens → OAuth/JWT; in-memory `_ACTIVE_RUNS` and file storage → shared store for multi-worker deployments; broaden injection defenses beyond a phrase list (e.g., classifier or structural isolation of retrieved content).
- **Repository hygiene** — stale `banking_fraud.db` (iteration-1 SQLite artifact) and `uvicorn.log` remain in the folder; remove or document them.

### Learning Outcomes Demonstrated

- Correct decomposition of a fraud-investigation problem into a six-agent pipeline with spec-faithful agent outputs.
- Hands-on competence with **two** agentic frameworks — LangGraph interrupts/checkpointing and ADK session-state/event mechanics — abstracted behind one interface enabling rigorous parity testing.
- Practical GenAI engineering: schema-constrained extraction, prompt-injection awareness, deterministic fallback, embeddings-based RAG with citations, versioning and abstention.
- Governance-first system design: enforced human decision gate, append-only audit, role-based access, and "advisory-only" AI that never decides fraud.
- Evidence-driven engineering workflow with Devin AI, including self-found defects and verified fixes across two documented iterations.

### Final Verdict on Solution Quality

This is an **excellent, enterprise-ready capstone submission** that satisfies every mandatory requirement of the case study and was independently verified: both frameworks run the same synthetic case end-to-end with identical normalized outputs, the human decision gate is technically enforced at multiple layers, policy citations are real retrieved chunks with explicit abstention, and the test suite (45 tests) passes in full. No critical failures were found — no automatic refunds, freezes or fraud verdicts exist in any code path. Remaining gaps are refinements (tamper-evident audit, LLM-driven ADK agents, Devin diff artifacts), not missing capabilities. **Recommended: Pass.**

---
*Evaluated per `case_study_evaluator_prompt.md`. All remarks are based on observable evidence in the submission: source files under `banking_fraud_investigation/`, executed test output, live comparison output, and stored run traces (`data/audit.jsonl`, `data/cases/`, `data/checkpoints.db`, `uvicorn.log`).*
