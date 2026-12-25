"""ResolveAI local application. All business access goes through authenticated HTTP."""

from types import SimpleNamespace
from urllib.parse import quote
from uuid import uuid4

import streamlit as st

from src.approval_dashboard import dashboard
from src.ui_client import UIError, api, clear


def login():
    _, column, _ = st.columns([1, 2, 1])
    with column:
        st.title("ResolveAI")
        st.caption("CUSTOMER SUPPORT   /   SYNTHETIC WORKSPACE")
        if st.session_state.pop("expired", False):
            st.warning("Your session ended. Sign in again.")
        holder = st.empty()
        with holder.form("sign-in", clear_on_submit=True, border=True):
            st.subheader("Welcome back")
            email = st.text_input("Email", max_chars=254, placeholder="Your workspace email")
            password = st.text_input("Password", type="password", max_chars=128)
            tenant = st.number_input("Workspace number", min_value=1, max_value=2147483647, value=1)
            if st.form_submit_button("Sign in", type="primary", use_container_width=True):
                tokens = api(
                    "/v1/auth/login",
                    "POST",
                    json={"email": email, "password": password, "tenant_id": tenant},
                )
                holder.empty()
                clear()
                st.session_state["_credentials"] = tokens
                st.rerun()
        st.caption("Use your assigned local account. All orders and payments are synthetic.")


def chat():
    st.subheader("Customer chat")
    sid = st.session_state.get("session_id")
    if st.sidebar.button("New conversation"):
        for k in ("session_id", "messages", "last_trace", "draft"):
            st.session_state.pop(k, None)
        st.rerun()
    recent = api("/v1/conversations")
    if recent:
        with st.sidebar.expander("Conversation history"):
            for session in recent:
                if st.button(session[:18], key="history" + session):
                    st.session_state.session_id = session
                    st.rerun()
    context = api("/v1/conversations/" + quote(sid, safe="")) if sid else {"messages": []}
    st.session_state.messages = context["messages"]
    if not context["messages"]:
        st.info("Ask about a delivery, payment or refund. Include your order number.")
    for m in context["messages"]:
        with st.chat_message(m["role"]):
            st.text(m["content"])
    active = context.get("active_workflow")
    resume = active and st.button("Resume interrupted workflow")
    prompt = st.chat_input("How can I help you today?", max_chars=4000, disabled=bool(active))
    if prompt or resume:
        with st.spinner("Checking support records…"):
            if resume:
                r = api(f"/v1/workflows/{active}/resume", "POST")
            else:
                draft = st.session_state.get("draft", {})
                if draft.get("message") != prompt or draft.get("session_id") != sid:
                    draft = dict(message=prompt, session_id=sid, request_id=uuid4().hex)
                    st.session_state.draft = draft
                r = api("/chat", "POST", json=draft)
            st.session_state.pop("draft", None)
            st.session_state.session_id = r["session_id"]
            st.session_state.last_trace = r
            st.session_state.total_tokens = st.session_state.get("total_tokens", 0) + (
                r["usage"]["total_tokens"] or 0
            )
            st.rerun()
    last = st.session_state.get("last_trace", {})
    if sid and last.get("session_id") == sid:
        if last.get("approval_id"):
            st.info("Open Refund requests to track progress and receipts.")
        with st.expander("Execution trace", expanded=True):
            st.text(
                f"{last['mode']} · {last['status']} · {last['latency_ms']} ms · {last['retries']} retries"
            )
            st.caption("Route · " + last.get("model", {}).get("route", "legacy"))
            for i, event in enumerate(last["events"], 1):
                st.text(
                    f"{i}. {event['agent']} → {event['tool']} · {event['status']} · {event.get('duration_ms', 0)} ms"
                )
                info = event.get("execution", {})
                st.caption(
                    " · ".join(
                        f"{k} {info[k]}"
                        for k in (
                            "backend",
                            "discovery",
                            "provider",
                            "validation",
                            "round_trip_ms",
                            "retrieval_ms",
                        )
                        if k in info
                    )
                )
                for citation in info.get("citations", []):
                    st.text(
                        f"{citation['title']} · {citation['id']} · {citation.get('section', '')}"
                    )
            st.json(
                {"workflow": last["workflow_id"], "usage": last["usage"], "model": last["model"]}
            )
    st.sidebar.metric(
        "Reported tokens this browser session", st.session_state.get("total_tokens", 0)
    )


def tickets():
    st.subheader("Support tickets")
    page = st.number_input("Ticket page", min_value=1)
    for row in api("/v1/operations/tickets", params={"offset": (page - 1) * 25, "limit": 25}):
        with st.container(border=True):
            st.text(
                f"#{row['ticket_id']}   ·   Order {row['order_id'] or 'unlinked'}   ·   {row['status']}"
            )
            st.text(row["subject"])
            if row["priority"] in {"high", "urgent"}:
                st.warning("Escalated case")
            if row["next_action"]:
                st.caption(row["next_action"])
            action = "closed" if row["status"] == "open" else "open"
            if st.button(
                "Close ticket" if action == "closed" else "Reopen ticket", key=str(row["ticket_id"])
            ):
                api(f"/v1/operations/tickets/{row['ticket_id']}", "PATCH", json={"status": action})
                st.rerun()


def users(me):
    st.subheader("People and access")
    with st.expander("Create account"):
        role = st.selectbox("Account type", ["customer", "support", "manager"])
        with st.form("create", clear_on_submit=True):
            email = st.text_input("Email")
            password = st.text_input(
                "Initial passphrase",
                type="password",
                help="At least 15 characters. Exclude the email name.",
            )
            customer = (
                st.number_input("Existing customer number", min_value=1)
                if role == "customer"
                else None
            )
            if st.form_submit_button("Create account"):
                api(
                    "/v1/admin/users",
                    "POST",
                    json=dict(email=email, password=password, role=role, customer_id=customer),
                )
                st.success("Account created.")
    page = st.number_input("Page", min_value=1)
    rows = api("/v1/admin/users", params={"offset": (page - 1) * 25})
    if not rows:
        st.info("No accounts on this page.")
        return
    st.dataframe(rows, hide_index=True, use_container_width=True)
    options = {
        row["id"]: row for row in rows if row["role"] != "administrator" and row["id"] != me["id"]
    }
    if not options:
        return
    uid = st.selectbox("Manage account", list(options), format_func=lambda x: options[x]["email"])
    user = options[uid]
    path = f"/v1/admin/users/{uid}"
    if user["role"] != "customer":
        role = st.selectbox(
            "Staff role",
            ["support", "manager"],
            index=int(user["role"] == "manager"),
            key="role" + uid,
        )
        if st.button("Save role", disabled=role == user["role"]):
            api(path, "PATCH", json={"role": role})
            st.rerun()
    a, b = st.columns(2)
    if a.button("Disable account" if user["active"] else "Enable account"):
        api(path + ("/disable" if user["active"] else "/enable"), "POST")
        st.rerun()
    if b.button("Suspend membership" if user["membership_active"] else "Restore membership"):
        api(path, "PATCH", json=dict(membership_active=not user["membership_active"]))
        st.rerun()
    sessions = api(path + "/sessions")
    st.caption(f"{len(sessions)} active sessions in this workspace")
    if st.button("Revoke sessions", disabled=not sessions):
        api(path + "/sessions", "DELETE")
        st.rerun()


def profile():
    st.subheader("Your sessions")
    for session in api("/v1/auth/sessions"):
        left, right = st.columns([3, 1])
        left.text(
            session["created_at"][:19] + (" · This session" if session["current"] else " UTC")
        )
        if right.button("Revoke", key=session["id"], disabled=session["current"]):
            api("/v1/auth/sessions/" + session["id"], "DELETE")
            st.rerun()
    if st.button("Sign out everywhere"):
        api("/v1/auth/logout-all", "POST")
        clear()
        st.rerun()
    with st.form("password", clear_on_submit=True):
        st.subheader("Change password")
        old = st.text_input("Current password", type="password")
        new = st.text_input(
            "New password",
            type="password",
            help="Use a unique passphrase of at least 15 characters.",
        )
        if st.form_submit_button("Change password and sign out"):
            api(
                "/v1/auth/change-password",
                "POST",
                json=dict(current_password=old, new_password=new),
            )
            clear()
            st.rerun()


def workspace():
    me = api("/v1/auth/me")
    role = me["role"]
    menu = st.sidebar.container()
    if st.sidebar.button("Sign out"):
        try:
            api("/v1/auth/logout", "POST")
        finally:
            clear()
        st.rerun()
    menu.title("ResolveAI")
    menu.text(me["email"])
    menu.caption(f"Workspace {me['tenant_id']} · {role.upper()}")
    menus = {
        "customer": ["Customer chat", "Orders", "Refund requests", "My tickets"],
        "support": ["Refund review", "Support tickets"],
        "manager": ["Refund review", "Support tickets", "Operations audit"],
        "administrator": ["User management", "Security events"],
    }
    view = menu.radio("Workspace", menus[role] + ["My account"])
    st.caption("RESOLVEAI    /    SYNTHETIC OPERATIONS")
    if view == "Customer chat":
        chat()
    elif view in {"Refund review", "Refund requests"}:
        dashboard(api, SimpleNamespace(role=role))
    elif view == "Support tickets":
        tickets()
    elif view == "User management":
        users(me)
    elif view == "My account":
        profile()
    else:
        path = {
            "Orders": "/v1/orders",
            "My tickets": "/v1/tickets",
            "Operations audit": "/v1/operations/audit",
            "Security events": "/v1/admin/security-events",
        }[view]
        st.subheader(view)
        page = st.number_input("Page", min_value=1)
        rows = api(path, params={"offset": (page - 1) * 25, "limit": 25})
        if rows:
            st.dataframe(rows, hide_index=True, use_container_width=True)
        else:
            st.info("No matching records.")


st.set_page_config(page_title="ResolveAI", page_icon="🛟", layout="wide")
try:
    if "_credentials" not in st.session_state:
        login()
    else:
        workspace()
except UIError as exc:
    st.error(str(exc))
except Exception:
    st.error("The workspace could not load. Check the API and refresh this page.")
