"""Streamlit adapter for the same scoped services used by FastAPI."""

from decimal import Decimal

import streamlit as st

from src.services.approval_queries import Detail, History, Page


def overview(api, actor):
    data = api("/v1/operations/metrics")
    duration = data["average_seconds"]
    rejection = data["rejection_rate"]
    values = " · ".join(f"{k} {Decimal(v):,.2f}" for k, v in sorted(data["values"].items()))
    stats = [
        ("Requests", data["total"]),
        ("Pending", data["pending"]),
        ("Approved", data["approved"]),
        ("Completed refunds", data["completed"]),
        ("Expired", data["expired"]),
        ("Rejection rate", f"{rejection:.1%}" if rejection is not None else "—"),
        ("Mean approval time", f"{duration:.1f} s" if duration is not None else "—"),
        ("Approved value", values or "—"),
    ]
    for start in (0, 4):
        for col, (label, value) in zip(st.columns(4), stats[start : start + 4], strict=True):
            with col.container(border=True):
                st.metric(label, value)
    st.caption(
        "Approved includes customer confirmations and later settlements. Rejection rate excludes cancellations and expirations."
    )


def act(api, actor, row, action, reason):
    with st.spinner("Recording the decision and checking the transaction…"):
        if action == "resume":
            api(f"/v1/approvals/{row.id}/resume", "POST")
        else:
            api(
                f"/v1/approvals/{row.id}/{action}",
                "POST",
                json=dict(version=row.version, reason=reason),
            )
    st.session_state.review_notice = (
        "Review updated. Check the current status before submitting another action."
    )
    st.rerun()


def controls(api, actor, row):
    customer = actor.role == "customer"
    if row.status != "PENDING" or not row.can_decide:
        if row.workflow_status in {"waiting", "interrupted", "running"}:
            if st.button("Reconcile workflow", key="resume" + row.id):
                act(api, actor, row, "resume", "")
        return
    if customer:
        if row.level == "customer":
            if st.button(
                f"Confirm refund of {row.amount:.2f} {row.currency}",
                type="primary",
                key="confirm" + row.id,
            ):
                act(
                    api,
                    actor,
                    row,
                    "confirm",
                    "Customer explicitly confirmed the displayed amount",
                )
        else:
            st.info("A reviewer must decide this request. No refund has been issued.")
        if st.button("Cancel request", key="cancel" + row.id):
            act(api, actor, row, "cancel", "Cancelled by customer")
        return
    if row.level == "customer":
        st.info("Waiting for the customer to confirm this amount.")
        return
    if row.level != "support" and actor.role != "manager":
        st.info("This request requires a manager.")
        return
    if row.level == "investigate":
        st.warning("Flagged for investigation. Automatic settlement is disabled.")
    holder = st.empty()
    with holder.form("review" + row.id):
        reason = st.text_area(
            "Decision reason",
            max_chars=300,
            placeholder="Summarize evidence without personal or payment details.",
        )
        left, right = st.columns(2)
        approve = left.form_submit_button(
            "Approve refund",
            type="primary",
            use_container_width=True,
            disabled=row.level == "investigate",
        )
        reject = right.form_submit_button("Reject request", use_container_width=True)
    if approve or reject:
        if not reason.strip():
            st.error("Enter a reason for your decision.")
        else:
            holder.empty()
            act(api, actor, row, "approve" if approve else "reject", reason)


def dashboard(api, actor):
    customer = actor.role == "customer"
    st.subheader("Your refund requests" if customer else "Refund review")
    if message := st.session_state.pop("review_notice", None):
        st.info(message)
    if st.button("Refresh reviews", key="refresh_reviews"):
        with st.spinner("Checking review deadlines…"):
            api("/v1/approvals/expire-due", "POST")
    if actor.role == "manager":
        overview(api, actor)
    a, b, c = st.columns([2, 3, 1])
    statuses = [
        "All",
        "PENDING",
        "APPROVED",
        "EXECUTING",
        "COMPLETED",
        "REJECTED",
        "EXPIRED",
        "CANCELLED",
        "REVALIDATION_FAILED",
        "FAILED",
    ]
    status = a.selectbox(
        "Status",
        statuses,
        index=0 if customer else 1,
        format_func=lambda x: x.replace("_", " ").title(),
    )
    search = b.text_input("Order number or approval ID", max_chars=32)
    page = c.number_input("Page", min_value=1, step=1, key=f"page-{status}-{search}")
    params = dict(offset=(page - 1) * 10, limit=10, search=search.strip())
    if status != "All":
        params["status"] = status
    rows = Page.model_validate(api("/v1/approvals", params=params))
    if not rows.items:
        st.info(
            "No matching requests on this page. Choose another status or refresh after a new request."
        )
        return
    st.caption(f"{rows.total} matching requests · newest first · all times UTC")
    options = {
        r.id: f"Order {r.order_id}   ·   {r.amount:.2f} {r.currency}   ·   {r.status}   ·   {r.id[:8]}"
        for r in rows.items
    }
    aid = st.selectbox("Select request", list(options), format_func=options.get)
    row = Detail.model_validate(api("/v1/approvals/" + aid))
    with st.container(border=True):
        st.markdown(f"#### Order {row.order_id}  ·  {row.amount:.2f} {row.currency}")
        st.caption(f"Request {row.id}  ·  Version {row.version}")
        left, right = st.columns([3, 2], gap="large")
        with left:
            st.write("**" + row.status.replace("_", " ").title() + "**")
            st.text(row.outcome)
            if row.refund_id:
                st.success(f"Synthetic receipt #{row.refund_id} · {row.amount:.2f} {row.currency}")
            if not customer:
                st.write("**Proposal reason**")
                st.text(row.reason)
                st.write(
                    f"Order {row.order_status} · Payment #{row.payment_id} {row.payment_status}"
                )
                st.write(
                    f"Balance at request {row.balance:.2f} · Current balance {row.current_balance:.2f} {row.currency}"
                )
                st.write(
                    "Amount currently eligible" if row.eligible else "Amount currently ineligible"
                )
            st.caption(
                f"Review level {row.level} · Risk {row.risk} · Expires {row.expires_at:%Y-%m-%d %H:%M:%S} UTC"
            )
            controls(api, actor, row)
        with right:
            st.markdown("**Decision history**")
            for data in api(f"/v1/approvals/{aid}/history"):
                event = History.model_validate(data)
                st.caption(f"{event.created_at:%d %b %H:%M:%S} · {event.role} · {event.status}")
                st.text(event.reason)
