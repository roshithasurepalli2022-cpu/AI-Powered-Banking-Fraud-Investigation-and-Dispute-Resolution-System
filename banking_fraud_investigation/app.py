"""app.py - Streamlit dashboard for FinTrust fraud investigations.

Run with:   streamlit run app.py      (needs the API: uvicorn main:app)

Seven screens (sidebar navigation):
    1. Home Dashboard      5. Analyst Review
    2. Submit Complaint    6. Audit History
    3. Investigation       7. Workflow Comparison
    4. AI Report

The UI is deliberately thin: it only calls the REST API - validation,
security, workflows and persistence all live server-side. All metrics
are computed from real stored case data (GET /cases); nothing is
hardcoded.
"""

import json

import requests
import streamlit as st

import config

API_URL = "http://localhost:8000"
TIMEOUT = 120  # seconds - investigations and comparisons take a few seconds

# Demo sign-in: pick a role -> use its dev token from .env (via config).
ROLE_TOKENS = {
    "Analyst (analyst-01)": list(config.API_TOKENS.keys())[0],
    "Viewer (viewer-01)": list(config.API_TOKENS.keys())[1],
}

SCREENS = ["Home Dashboard", "Submit Complaint", "Investigation Dashboard",
           "AI Investigation Report", "Analyst Review", "Decision Report",
           "Audit History", "Workflow Comparison"]

SEVERITY_ICON = {"high": "🔴", "medium": "🟠", "low": "🟡"}
STATUS_ICON = {"created": "🆕", "awaiting_analyst_review": "🟡",
               "routing_approved": "✅", "routing_rejected": "❌"}
IN_PROGRESS = ("created", "investigating")
COMPLETED = ("routing_approved", "routing_rejected")


def headers() -> dict:
    """Auth header built from the role chosen in the sidebar."""
    return {"Authorization": f"Bearer {st.session_state.token}"}


def call_api(method: str, path: str, **kwargs):
    """One place for API calls: returns (ok, payload_or_detail)."""
    try:
        resp = requests.request(method, f"{API_URL}{path}",
                                headers=headers(), timeout=TIMEOUT, **kwargs)
    except requests.ConnectionError:
        return False, "Cannot reach the API. Start it with: uvicorn main:app"
    if resp.status_code >= 400:
        return False, resp.json().get("detail", resp.text)
    return True, resp.json()


def case_select(key: str) -> str | None:
    """Case-ID dropdown populated with real cases from GET /cases.
    Remembers the last-selected case; returns None if none exist."""
    ok, payload = call_api("GET", "/cases")
    if not ok:
        st.error(payload)
        return None
    ids = [c["case_id"] for c in payload["cases"]]
    if not ids:
        st.info("No cases yet - submit one from 'Submit Complaint'.")
        return None
    last = st.session_state.get("case_id")
    index = ids.index(last) if last in ids else 0
    return st.selectbox("Case ID", ids, index=index, key=key)


def status_label(status: str) -> str:
    """Status with a colour-coded icon, e.g. '🟡 Awaiting Analyst Review'."""
    return f"{STATUS_ICON.get(status, '⚪')} {status.replace('_', ' ').title()}"


def _fmt(value) -> str:
    """Human-friendly rendering of a single field value."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, (int, float)):
        return f"{value:,}"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "—"
    return str(value)


def show_record(record: dict | None, skip: tuple = ()) -> None:
    """Render a record dict as readable '**Label:** value' lines."""
    if not record:
        st.warning("Record not available.")
        return
    for key, value in record.items():
        if key in skip:
            continue
        label = key.replace("_", " ").title()
        if isinstance(value, list) and value and isinstance(value[0], dict):
            st.markdown(f"**{label}:**")
            st.dataframe(value, use_container_width=True)
        else:
            st.markdown(f"**{label}:** {_fmt(value)}")


def evidence_card(title: str, record: dict | None) -> None:
    """One evidence record: title, evidence-ID caption, formatted fields."""
    st.markdown(f"##### {title}")
    if record:
        st.caption(f"Evidence ID: `{record.get('evidence_id', '—')}`")
    show_record(record, skip=("evidence_id",))


def recommendation_banner(report: dict) -> None:
    """The recommendation block reused by several screens."""
    rec = report["recommendation"]
    col1, col2, col3 = st.columns(3)
    col1.metric("Recommended route", rec["route"].replace("_", " ").title())
    col2.metric("Review priority", rec["review_priority"].upper())
    col3.metric("Human review", "REQUIRED")
    with st.container(border=True):
        st.markdown("**Why this route was recommended**")
        st.write(rec["rationale"])


def case_header(case: dict) -> None:
    """Compact case summary shown at the top of detail screens."""
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Case", case["case_id"])
    col2.metric("Status", case["status"].replace("_", " ").title())
    col3.metric("Allegation", case["allegation_type"].replace("_", " ").title())
    col4.metric("Amount", f"₹{_fmt(case.get('transaction_amount'))}")
    with st.expander("Case details", expanded=False):
        st.markdown(f"**Customer:** {case['customer_id']} · "
                    f"**Reported location:** {_fmt(case.get('reported_location'))} · "
                    f"**Opened by:** {case['created_by']} at "
                    f"{case['created_at'][:19].replace('T', ' ')}")
        st.info(case["complaint_text"])


def progress_bar(status: str) -> None:
    """Simple investigation-progress indicator from the case status."""
    stage = {"created": (0.2, "Case created - investigation not run yet"),
             "awaiting_analyst_review": (0.7, "Report generated - awaiting analyst review"),
             "routing_approved": (1.0, "Completed - routing approved"),
             "routing_rejected": (1.0, "Completed - routing rejected")}
    fraction, label = stage.get(status, (0.1, status))
    st.progress(fraction, text=label)


# ------------------------- 1. HOME DASHBOARD -------------------------
# Clickable home-card -> which stored cases it shows.
HOME_FILTERS = {
    "total": ("Total cases", lambda c: True),
    "pending": ("Pending analyst reviews",
                lambda c: c["status"] == "awaiting_analyst_review"),
    "progress": ("Investigations in progress",
                 lambda c: c["status"] in IN_PROGRESS),
    "completed": ("Completed reviews", lambda c: c["status"] in COMPLETED),
}


def screen_home():
    st.header("Home Dashboard")
    ok, payload = call_api("GET", "/cases")
    if not ok:
        st.error(payload)
        return
    cases = payload["cases"]
    counts = {key: sum(1 for c in cases if pred(c))
              for key, (_, pred) in HOME_FILTERS.items()}

    # Four clickable cards - clicking one filters the table below.
    cols = st.columns(4)
    icons = {"total": "📁", "pending": "🟡", "progress": "🔍", "completed": "✅"}
    for col, key in zip(cols, ("total", "pending", "progress", "completed")):
        if col.button(f"{icons[key]}  {counts[key]}\n{HOME_FILTERS[key][0]}",
                      key=f"home_{key}", use_container_width=True):
            st.session_state.home_filter = key
    active = st.session_state.get("home_filter", "total")
    st.caption(f"Showing: **{HOME_FILTERS[active][0]}** — click a card to switch.")

    st.subheader(HOME_FILTERS[active][0])
    shown = [c for c in cases if HOME_FILTERS[active][1](c)]
    if not shown:
        st.info("No cases in this category yet.")
        return
    rows = [{
        "Status": STATUS_ICON.get(c["status"], "⚪"),
        "Case ID": c["case_id"],
        "Allegation": c["allegation_type"].replace("_", " ").title(),
        "Customer": c["customer_id"],
        "Transaction": c["transaction_id"],
        "Amount (₹)": c.get("transaction_amount"),
        "Stage": c["status"].replace("_", " ").title(),
        "Opened by": c["created_by"],
        "Opened": c["created_at"][:19].replace("T", " "),
    } for c in reversed(shown)]  # newest first
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(f"{len(shown)} case(s) · metrics computed live from stored "
               "case files - no sample statistics.")


# ------------------------ 2. SUBMIT COMPLAINT ------------------------
def screen_submit_complaint():
    st.header("Submit Complaint")
    st.caption("Create a new dispute case. All data is fictional training data.")
    with st.form("complaint_form"):
        col1, col2 = st.columns(2)
        case_id = col1.text_input("Case ID", value="BFS-FRD-1001")
        customer_id = col2.text_input("Customer ID", value="CUST-1024")
        transaction_id = col1.text_input("Transaction ID", value="TXN-98765")
        amount = col2.number_input("Transaction amount (₹)", min_value=0.0,
                                   value=45000.0, step=100.0)
        allegation = col1.selectbox(
            "Allegation type",
            ["unauthorized_payment", "duplicate_payment", "suspicious_payment"])
        location = col2.text_input("Customer-reported location", value="Bengaluru")
        complaint = st.text_area(
            "Complaint description",
            value="I did not make a Rs.45,000 online card payment to QuickCart "
                  "Electronics on 10 December. I was in Bengaluru all day, but "
                  "the app shows this purchase happened from Mumbai on a device "
                  "I do not own. Please investigate.", height=140)
        submitted = st.form_submit_button("Submit complaint", type="primary")
    if submitted:
        ok, payload = call_api("POST", "/cases", json={
            "case_id": case_id, "customer_id": customer_id,
            "transaction_id": transaction_id, "allegation_type": allegation,
            "complaint_text": complaint, "reported_location": location,
            "transaction_amount": amount})
        if ok:
            st.session_state.case_id = case_id
            st.success(f"Case {case_id} created.")
            show_record(payload)
        else:
            st.error(payload)


# ----------------------- 3. INVESTIGATION ---------------------------
def screen_investigation():
    st.header("Investigation Dashboard")
    case_id = case_select("dash_case_id")
    if not case_id:
        return

    ok, case = call_api("GET", f"/cases/{case_id}")
    if not ok:
        st.error(case)
        return
    st.session_state.case_id = case_id
    case_header(case)
    progress_bar(case["status"])

    col_run, col_fw, col_llm = st.columns([1, 1, 1])
    framework = col_fw.radio("Framework", ["langgraph", "adk"], horizontal=True)
    use_llm = col_llm.checkbox("Use Gemini for intake", value=True)
    if col_run.button("Run investigation", type="primary"):
        with st.spinner("Agents collecting evidence and retrieving policies..."):
            ok, payload = call_api("POST", f"/cases/{case_id}/investigate",
                                   json={"framework": framework, "use_llm": use_llm})
        if ok:
            st.success(f"Report generated via {framework} — awaiting analyst review.")
            st.rerun()
        else:
            st.error(payload)

    ok, result = call_api("GET", f"/cases/{case_id}/investigation")
    if not ok:
        st.info("No investigation stored yet for this case.")
        return
    report, ev = result["report"], result["report"]["evidence"]

    st.subheader("AI recommendation")
    recommendation_banner(report)

    st.subheader("Evidence collected")
    with st.container(border=True):
        evidence_card("Transaction", ev.get("transaction"))
    col1, col2 = st.columns(2)
    with col1:
        with st.container(border=True):
            evidence_card("Device recognition", ev.get("device"))
    with col2:
        with st.container(border=True):
            evidence_card("Authentication", ev.get("authentication"))
    with st.container(border=True):
        evidence_card("Customer history", ev.get("customer_history"))

    st.subheader("Risk indicators")
    indicators = report["risk"]["indicators"]
    if not indicators:
        st.write("No risk indicators detected.")
    for i in indicators:
        icon = SEVERITY_ICON.get(i["severity"], "⚪")
        st.markdown(f"{icon} **{i['code'].replace('_', ' ').title()}** "
                    f"({i['severity']}) — {i['detail']}  ")
        st.caption(f"Evidence: {', '.join(i['evidence_ids'])}")
    if report["risk"]["contradictions"]:
        st.warning("**Contradictions:** " + "; ".join(report["risk"]["contradictions"]))
    gaps = report["risk"]["unavailable_evidence"] + report["risk"]["missing_evidence"]
    if gaps:
        st.warning("**Missing / unavailable evidence:** " + ", ".join(gaps))

    st.subheader("Policy citations")
    if report["policy"]["status"] == "ok":
        for p in report["policy"]["citations"]:
            c = p["citation"]
            with st.expander(f"{c['document_id']} v{c['version']} "
                             f"(effective {c['effective_date']}) — {c['section']}"):
                st.write(p["text"])
                st.caption(f"Chunk `{c['chunk_id']}` · relevance distance {p['distance']}")
    else:
        st.info(f"Policy retrieval: {report['policy']['status']} — "
                f"{report['policy']['abstention_reason']}")


# --------------------------- 4. AI REPORT ---------------------------
def screen_ai_report():
    st.header("AI Investigation Report")
    case_id = case_select("report_case_id")
    if not case_id:
        return
    ok, result = call_api("GET", f"/cases/{case_id}/investigation")
    if not ok:
        st.info("Run an investigation first (Investigation Dashboard).")
        return
    report, rec = result["report"], result["report"]["recommendation"]
    st.session_state.case_id = case_id

    recommendation_banner(report)

    st.subheader("Investigation summary")
    st.write(report["complaint"]["summary"])

    left, right = st.columns(2)
    with left:
        st.subheader("Supporting evidence")
        for eid in rec["evidence_ids"]:
            st.markdown(f"- `{eid}`")
        st.subheader("Policy citations used")
        for cid_ in rec["policy_citations_used"]:
            st.markdown(f"- `{cid_}`")
    with right:
        st.subheader("Missing / unavailable information")
        gaps = rec["missing_evidence"] + report["complaint"]["missing_information"]
        if gaps:
            for g in gaps:
                st.markdown(f"- {g}")
        else:
            st.write("None — file is complete.")
        st.subheader("Complaint screening")
        screening = report["complaint"]["injection_screening"]
        if screening["suspicious"]:
            st.warning(f"Possible prompt-injection text: {screening['patterns_matched']}")
        else:
            st.write("No injection patterns detected.")

    st.download_button(
        "Download report (JSON)",
        data=json.dumps(report, indent=2),
        file_name=f"{case_id}_investigation_report.json",
        mime="application/json")
    st.caption(f"Status: {report['status']} · fraud_determination: "
               f"{report['fraud_determination']} · schema v{report['schema_version']} · "
               f"generated {report['generated_at'][:19].replace('T', ' ')}")


# ------------------------- 5. ANALYST REVIEW ------------------------
def screen_analyst_review():
    st.header("Analyst Review")
    case_id = case_select("review_case_id")
    if not case_id:
        return
    ok, case = call_api("GET", f"/cases/{case_id}")
    if not ok:
        st.error(case)
        return
    st.session_state.case_id = case_id
    case_header(case)
    ok, result = call_api("GET", f"/cases/{case_id}/investigation")
    if not ok:
        st.info("Run an investigation first (Investigation Dashboard).")
        return
    recommendation_banner(result["report"])

    # If a decision already exists, show it read-only (never silently replaced).
    ok_d, decision = call_api("GET", f"/cases/{case_id}/decision")
    if ok_d:
        st.subheader("Recorded decision")
        icon = "✅" if decision["decision"] == "approve" else "❌"
        st.success(f"{icon} **{decision['decision'].upper()}D** by "
                   f"**{decision['analyst_id']}** at "
                   f"{decision['decided_at'][:19].replace('T', ' ')}")
        st.markdown(f"**Rationale:** {decision['rationale']}")
        st.markdown(f"**Final routing:** `{decision['final_routing']}`")
        return

    if st.session_state.role.startswith("Viewer"):
        st.error("You are signed in as Viewer. Only an Analyst may decide.")
        return
    with st.form("decision_form"):
        decision = st.radio("Decision", ["approve", "reject"], horizontal=True)
        rationale = st.text_area("Rationale (mandatory)", height=100)
        if st.form_submit_button("Submit review", type="primary"):
            ok, payload = call_api("POST", f"/cases/{case_id}/decision",
                                   json={"decision": decision, "rationale": rationale})
            if ok:
                d = payload["analyst_decision"]
                st.success(f"{d['decision'].upper()}D by {d['analyst_id']} → "
                           f"final routing: {d['final_routing']}")
            else:
                st.error(payload)


# ------------------------- 6. DECISION REPORT -----------------------
def _classify(case: dict) -> str:
    """Derive an advisory routing-outcome label from the AI-recommended
    route + the analyst's recorded decision. Labels describe where the
    case went, never a verdict - the system makes no fraud determination
    and the dispute outcome stays with the bank."""
    inv = case.get("investigation") or {}
    route = ((inv.get("report") or {}).get("recommendation") or {}).get("route")
    decision = case.get("analyst_decision")
    if not inv:
        return "⚪ Not investigated — no advisory issued"
    if not decision:
        return "🟡 Pending analyst decision"
    if decision["decision"] == "reject":
        return "🟢 Recommendation declined by analyst — no escalation"
    if route == "fraud_desk_escalation":
        return "🔴 Escalated for suspected fraud — pending outcome"
    if route == "priority_review_queue":
        return "🟠 Escalated for priority review — pending outcome"
    if route == "request_additional_information":
        return "🟠 More information requested — pending outcome"
    return "🟢 Routed to standard review — no escalation"


def screen_decision_report():
    st.header("Decision Report")
    st.caption("Per-case advisory label derived from the AI-recommended "
               "route and the analyst's recorded decision. Labels describe "
               "routing status only - the system never issues a fraud verdict "
               "and dispute outcomes remain with the bank.")
    ok, payload = call_api("GET", "/cases")
    if not ok:
        st.error(payload)
        return
    if not payload["cases"]:
        st.info("No cases yet - submit one from the 'Submit Complaint' screen.")
        return

    rows = []
    for summary in payload["cases"]:
        ok_c, case = call_api("GET", f"/cases/{summary['case_id']}")
        if not ok_c:
            continue
        inv = case.get("investigation") or {}
        rec = (inv.get("report") or {}).get("recommendation") or {}
        decision = case.get("analyst_decision") or {}
        rows.append({
            "Advisory outcome": _classify(case),
            "Case ID": case["case_id"],
            "Allegation": case["allegation_type"].replace("_", " ").title(),
            "Amount (₹)": case.get("transaction_amount"),
            "AI recommended route": (rec.get("route") or "—").replace("_", " "),
            "AI priority": rec.get("review_priority", "—"),
            "Framework": inv.get("framework", "—"),
            "Analyst decision": decision.get("decision", "—"),
            "Decided by": decision.get("analyst_id", "—"),
            "Final routing": (decision.get("final_routing") or "—").replace("_", " "),
            "Stage": case["status"].replace("_", " ").title(),
        })

    escalated = sum(1 for r in rows if "Escalated" in r["Advisory outcome"])
    no_esc = sum(1 for r in rows if "no escalation" in r["Advisory outcome"])
    info = sum(1 for r in rows if "information requested" in r["Advisory outcome"])
    pending = len(rows) - escalated - no_esc - info
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("🔴 Escalated — pending outcome", escalated)
    c2.metric("🟢 No escalation", no_esc)
    c3.metric("🟠 More information requested", info)
    c4.metric("🟡 Pending / not investigated", pending)

    st.dataframe(rows, use_container_width=True, hide_index=True)


# -------------------------- 7. AUDIT HISTORY ------------------------
def screen_audit_history():
    st.header("Audit History")
    case_id = case_select("audit_case_id")
    if not case_id:
        return
    ok, payload = call_api("GET", f"/cases/{case_id}/audit")
    if not ok:
        st.error(payload)
        return
    events = payload["events"]
    if not events:
        st.info("No events yet.")
        return

    rows = []
    for e in events:
        details = e.get("details") or {}
        rows.append({
            "#": e["id"],
            "Timestamp": e["created_at"][:19].replace("T", " "),
            "Case ID": e["case_id"],
            "Event": e["event_type"].replace("_", " ").title(),
            "Actor": e["actor"],
            "Action / details": "; ".join(f"{k}={v}" for k, v in details.items())
                                or "—",
            "Evidence / refs": ", ".join(str(v) for k, v in details.items()
                                         if isinstance(v, list)) or "—",
        })
    st.dataframe(rows, use_container_width=True, hide_index=True)
    st.caption(f"{len(events)} immutable events · append-only data/audit.jsonl")


# ----------------------- 8. WORKFLOW COMPARISON ---------------------
def screen_comparison():
    st.header("Workflow Comparison")
    st.caption("Runs the same case through LangGraph AND Google ADK "
               "(deterministic mode) and shows the normalized outputs "
               "side by side. Does not affect the real investigation.")
    case_id = case_select("compare_case_id")
    if not case_id:
        return
    if not st.button("Run comparison", type="primary"):
        return
    with st.spinner("Running both frameworks on the same input..."):
        ok, payload = call_api("POST", f"/cases/{case_id}/compare")
    if not ok:
        st.error(payload)
        return

    if payload["identical"]:
        st.success("✅ Normalized reports are IDENTICAL across frameworks "
                   "(ignoring the generated_at timestamp).")
    else:
        st.error("⚠️ Reports differ between frameworks.")

    col_lg, col_adk = st.columns(2)
    for col, name, report in ((col_lg, "LangGraph", payload["langgraph"]),
                              (col_adk, "Google ADK", payload["adk"])):
        with col:
            st.subheader(name)
            if not report:
                st.warning("No report produced.")
                continue
            rec = report["recommendation"]
            st.metric("Route", rec["route"].replace("_", " ").title())
            st.metric("Priority", rec["review_priority"].upper())
            st.markdown(f"**Indicators:** {len(report['risk']['indicators'])} · "
                        f"**Citations:** {len(report['policy']['citations'])} · "
                        f"**Evidence IDs:** {len(rec['evidence_ids'])}")
            st.markdown(f"**Policy status:** {report['policy']['status']}")
            with st.expander("Full normalized report"):
                st.json(report)


# ----------------------------- APP SHELL ----------------------------
def main():
    st.set_page_config(page_title="FinTrust Fraud Investigation", layout="wide")
    st.title("FinTrust Bank — AI Fraud Investigation Assistant")
    st.caption("Advisory AI only — an authorized analyst always makes the final "
               "routing decision. Fictional training data.")

    with st.sidebar:
        st.subheader("Sign in")
        st.session_state.role = st.selectbox("Role", list(ROLE_TOKENS))
        st.session_state.token = ROLE_TOKENS[st.session_state.role]
        st.divider()
        screen = st.radio("Screen", SCREENS)

    {
        "Home Dashboard": screen_home,
        "Submit Complaint": screen_submit_complaint,
        "Investigation Dashboard": screen_investigation,
        "AI Investigation Report": screen_ai_report,
        "Analyst Review": screen_analyst_review,
        "Decision Report": screen_decision_report,
        "Audit History": screen_audit_history,
        "Workflow Comparison": screen_comparison,
    }[screen]()


main()
