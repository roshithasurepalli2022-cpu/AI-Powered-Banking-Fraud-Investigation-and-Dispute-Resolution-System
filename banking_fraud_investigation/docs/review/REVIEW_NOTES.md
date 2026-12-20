# Devin Review Notes — code-review artifacts

> Reviewer record backing the "Code changes reviewed" claim in
> `docs/DEVIN_ASSIGNMENT.md` §3. The project is submitted as a repository
> folder rather than via pull request, so review evidence is attached here
> as **real diffs + per-change notes** instead of PR links.
>
> - `iteration-2.diff` — actual `git diff HEAD` of the iteration-2
>   simplification pass: every modified/deleted tracked file plus
>   `/dev/null` diffs for the new files (`storage.py`, `audit.py`,
>   `tests/test_persistence.py`).
> - `iteration-3.diff` — actual unified diff of the iteration-3
>   advisory-label change (`app.py`) and the §3/§8 doc update.
>
> Inspect either diff with `git apply --stat docs/review/<file>` or apply it
> onto a clean `HEAD` checkout to replay the change line-by-line.

## Iteration 3 — advisory labels + review artifacts (2026-12-20)

| File | What changed | Review notes | Verification |
|---|---|---|---|
| `app.py` (`_classify`, Decision Report screen) | Verdict-style labels ("Suspected Fraud" / "Valid Transaction") replaced with routing-status labels that keep the outcome open (e.g. `"Escalated for suspected fraud — pending outcome"`, `"Routed to standard review — no escalation"`, `"Recommendation declined by analyst — no escalation"`); table column renamed to "Advisory outcome"; caption and metric counters re-keyed | Checked every reachable branch: all four routes in `agents/reporting_agent.py` (`fraud_desk_escalation`, `priority_review_queue`, `request_additional_information`, `standard_review_queue`) map to a distinct label, plus the `reject`, pending-decision and not-investigated branches. Priority queue now gets its own label instead of being lumped under fraud. Metric substring keys ("Escalated" / "no escalation" / "information requested") match the new label text exactly — counts cannot silently zero out. No verdict nouns remain anywhere in the file | `python -m py_compile app.py` clean; labels exercised against the stored `data/cases/*.json`; `grep` confirms "Suspected Fraud"/"Valid Transaction" no longer occur in the codebase |
| `docs/DEVIN_ASSIGNMENT.md` | §3 now links these artifacts; §8 records the change | Doc-only; every artifact named in §3 exists under `docs/review/` | `git apply --check` passes on `iteration-3.diff` |
| `docs/review/` | New artifact folder (this file + two diffs) | — | — |

## Iteration 2 — SQLite removal + UI extension (diff: `iteration-2.diff`)

| File(s) | What changed | Review notes | Verification |
|---|---|---|---|
| `storage.py` (new; replaces `database/`) | Whole-case persistence in `data/cases/{id}.json` | Inspected: writes are atomic (`tempfile.mkstemp` + `os.replace` — no half-written files); a `threading.Lock` guards create/update; `save_analyst_decision` raises on a second decision instead of overwriting (decision-once preserved from the DB version); paths resolve `config.DATA_DIR` per call so tests can redirect storage | `tests/test_persistence.py` JSON-file tests; real artifacts in `data/cases/*.json` |
| `audit.py` (new; replaces `audit/` pkg) | Append-only `data/audit.jsonl` trail | Inspected: the only write path is `open(path, "a")` — there is no update or delete path in the module or the format; ids are sequential; read path tolerates blank lines | `tests/test_persistence.py` append-only test; `data/audit.jsonl` holds 35 sequential events |
| `orchestration/langgraph_workflow.py` | `load_paused_run` + durable `SqliteSaver` checkpoints | Reviewed the diff: a paused run can be rebuilt from `data/checkpoints.db` after `_ACTIVE_RUNS` is cleared — the human gate survives a restart | restart-resume test: clear registry → `POST /decision` → `routing_approved` |
| `orchestration/google_adk_workflow.py` | `rebuild_run` + paused `session.state` snapshot stored on the case file | Reviewed the diff: ADK gate decision is injected via `session_service.append_event` + `state_delta` (the fix for the lost-state bug found in iteration 1) | restart-resume test: clear registry → `POST /decision` → `routing_rejected` |
| `api/routes.py` | New `GET /cases`, `POST /cases/{id}/compare`, `GET /cases/{id}/decision` | Decision endpoint still gated by `require_analyst`; compare runs both frameworks without touching the real investigation | TestClient lifecycle + compare test (`identical: True`) |
| `api/schemas.py` | `transaction_amount` complaint field | Optional field, consistent with storage `case.get("transaction_amount")` | schema validation tests |
| `app.py` | Dashboard extended to 8 screens (Home, Submit, Investigation, AI Report, Analyst Review, Decision Report, Audit History, Workflow Comparison) | Metrics computed live from `GET /cases` — nothing hardcoded | both servers health-checked live |
| `tests/test_persistence.py` (new), `tests/conftest.py`, `tests/test_api.py` | Persistence, append-only, restart-resume (both runtimes), list/compare coverage | — | `pytest tests/ -> 45 passed` |
| `config.py`, `main.py`, `.env.example`, `.gitignore`, `README.md`, `agents/human_review.py` | Wiring + docs updates | No secrets added; `.env` stays gitignored | repo scan — no committed secrets |

## Standing issues carried (not fixed here, documented in the evaluation)

- `audit.jsonl` is append-only by code convention, not tamper-evident (no
  hash-chaining/signing).
- `_ACTIVE_RUNS` registries are in-memory (mitigated by checkpoint/state
  rebuild; would need a shared store for multi-worker deployment).
- ADK specialist stages are deterministic `BaseAgent`s, not `LlmAgent`s.
