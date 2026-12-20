# AI-Powered Banking Fraud Investigation and Dispute Resolution

Capstone project for **FinTrust Bank** (fictional). An AI assistant that reads
a customer dispute, collects evidence, cites banking policy, flags risk
indicators, and recommends an investigation route — while a **human analyst
always makes the final routing decision**.

> All data is synthetic training data. The system never declares fraud,
> issues refunds, freezes accounts, or makes final decisions.

## Architecture at a glance

```
Streamlit UI (7 screens)  --requests-->  FastAPI (auth, RBAC, validation, audit)
                                              |
                       +----------------------+----------------------+
                       | LangGraph workflow   |  Google ADK workflow  |
                       | (checkpoint file +   |  (SequentialAgent +   |
                       |  interrupt gate)     |   BaseAgent stages)   |
                       +----------------------+----------------------+
                                  shared agent functions (agents/*)
                  intake -> evidence -> risk -> policy-RAG -> report
                                              |
                tools/* (read-only mock)  rag/* (ChromaDB + MiniLM)
                                              |
                     File storage (no database): one JSON file
                     per case + append-only audit.jsonl
```

The six agents: **intake → transaction/device evidence → risk/history →
policy retrieval → reporting → human review**. Agents 1–5 are plain Python
functions shared by both runtimes — that is what makes the parity test
(meaningful, deterministic) possible.

## Quick start

```bash
cd banking_fraud_investigation
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # paste your GEMINI_API_KEY

# 1. API (Swagger at http://localhost:8000/docs)
uvicorn main:app --reload

# 2. Dashboard (http://localhost:8501)
streamlit run app.py

# 3. Tests + framework comparison
pytest tests/ -v
python scripts/compare_frameworks.py
```

## Demo walkthrough (5 minutes)

1. **UI**: Home Dashboard → live metrics computed from stored cases.
2. **UI**: Submit Complaint → create `BFS-FRD-1001` (pre-filled reference case).
3. **UI**: Investigation Dashboard → pick `langgraph` → *Run investigation* →
   evidence cards, indicators, policy citations.
4. **UI**: AI Report → `priority_review_queue`, elevated, download JSON.
5. **UI**: Analyst Review → sign in as **Analyst** → approve with rationale.
6. **UI**: Audit History → append-only event table; Workflow Comparison →
   side-by-side LangGraph vs ADK output + parity verdict.
7. **Swagger**: try `POST /cases/{id}/decision` as viewer → `403` (gate enforced).

Auth tokens for the demo (from `.env`): analyst `dev-analyst-token-12345`,
viewer `dev-viewer-token-67890` — header: `Authorization: Bearer <token>`.

## Project layout

```
app.py main.py config.py storage.py audit.py requirements.txt .env.example
agents/          six agent modules (shared functions) + llm_client
orchestration/   langgraph_workflow.py | google_adk_workflow.py
tools/           read-only mock evidence tools (4) + common envelope
api/             routes.py, schemas.py, security.py
rag/             document_loader, embeddings, retriever, policies/*.md
data/            synthetic_cases.json (+ generated: cases/*.json,
                 audit.jsonl, checkpoints.db)
tests/           conftest + 6 test files (45 tests)
scripts/         compare_frameworks.py  docs/  DEVIN_ASSIGNMENT.md
```

## Persistence (file-based, no database)

The capstone asks for a *"case/checkpoint store"* and an *"append-only audit
trace"* — plain files satisfy both:

- **`data/cases/{case_id}.json`** — one file per case holding everything:
  case fields, the investigation report, evidence records and the analyst
  decision. Atomic writes (temp file + rename); a decision field that is
  already set can never be overwritten (`save_analyst_decision` raises).
- **`data/audit.jsonl`** — append-only audit trail, one JSON object per
  line. There is no update/delete operation — file order is event order.
- **`data/checkpoints.db`** — LangGraph's official `SqliteSaver` writes
  per-node workflow checkpoints here, so a paused investigation resumes
  even after the API restarts (`POST /decision` rebuilds the paused run).
- **ADK paused state** — ADK sessions are in-memory by design, so the
  session-state dict is snapshotted into the case file
  (`investigation.adk_pending_state`) and rebuilt on resume.

## Key guarantees

- `human_review_required: true` and `fraud_determination: "not_made"` are
  hard-coded into every report.
- Analyst decisions require role `analyst` + non-empty rationale; identity
  comes from the auth token; one decision per case (never overwritten).
- Policy citations are real retrieved chunks — abstained when nothing
  relevant, and only the **latest effective version** is cited.
- All inputs (complaint text, policy docs, tool responses) are treated as
  untrusted: sanitization, delimited prompting, schema-constrained output.
