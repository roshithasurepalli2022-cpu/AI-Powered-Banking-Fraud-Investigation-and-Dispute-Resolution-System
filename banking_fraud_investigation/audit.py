"""audit.py - Append-only audit trail as a JSONL file.

Every meaningful action (case created, evidence collected, AI
recommendation produced, analyst decision) becomes ONE LINE in
data/audit.jsonl:

    {"id": 1, "case_id": "BFS-FRD-1001", "event_type": "case_created",
     "actor": "viewer-01", "details": {...}, "created_at": "..."}

Why JSONL: appending a line is the only write operation - there is no
update or delete path here or in the file format, which is exactly what
makes an audit trail trustworthy. File order = event order; `id` is a
simple sequence number.

How it connects: called by api/routes.py at each lifecycle step.
"""

import json
import threading
from pathlib import Path

import config
from storage import utcnow

_LOCK = threading.Lock()


def _audit_file() -> Path:
    return Path(config.DATA_DIR) / "audit.jsonl"


def _read_all() -> list[dict]:
    path = _audit_file()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def record_audit_event(case_id: str, event_type: str, actor: str,
                       details: dict = None) -> int:
    """Append one audit event and return its sequence id.

    Inputs:
        case_id    - the case the event belongs to.
        event_type - e.g. 'case_created', 'evidence_collected',
                     'ai_recommendation_generated', 'analyst_decision'.
        actor      - who/what caused it (user_id or 'system').
        details    - optional JSON-serializable payload.
    """
    with _LOCK:
        path = _audit_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        event_id = len(_read_all()) + 1
        event = {"id": event_id, "case_id": case_id, "event_type": event_type,
                 "actor": actor, "details": details or None,
                 "created_at": utcnow()}
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
    return event_id


def get_audit_history(case_id: str) -> list[dict]:
    """Return every event for a case, oldest first."""
    return [e for e in _read_all() if e["case_id"] == case_id]
