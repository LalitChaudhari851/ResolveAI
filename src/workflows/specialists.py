"""Typed specialist handlers. No dispatcher accepts a model-selected callable."""

import json
from typing import Protocol

from sqlalchemy import select

from src.core.config import default_sla_due
from src.core.exceptions import BusinessError, DatabaseOperationError, ResourceNotFoundError
from src.database.engine import transaction
from src.database.models import ApprovalRequest, IdempotencyRecord, Order, SupportTicket, now
from src.database.repositories import Repository
from src.schemas.refund import RefundRequest, RefundResult
from src.services.approvals import create_approval_request, proposal
from src.services.commerce import Commerce
from src.services.refund_service import eligibility, simulate_refund
from src.tools import _FAQ


class PolicyReader(Protocol):
    def lookup(self, topic: str, principal) -> tuple[str, str] | None: ...


class LocalPolicy:
    def lookup(self, topic, principal):
        if topic in _FAQ:
            return ("faq.v1." + topic, _FAQ[topic])
        return None


def read_task(run, task, policies):
    principal = run.principal
    oid = task.order_id
    tool = task.tool
    if tool == "policy":
        match = policies.lookup(task.topic, principal)
        if not match:
            return {}, [], "insufficient"
        return {"text": match[1]}, [match[0]], "ok"
    if tool == "escalate":
        return {}, [], "insufficient"
    with transaction(run.engine) as db:
        repo = Repository(db, principal)
        if tool == "history":
            rows = db.scalars(
                select(Order)
                .filter_by(**run.owner)
                .order_by(Order.order_date.desc(), Order.order_id.desc())
                .limit(10)
            )
            return {"orders": [[o.order_id, o.status] for o in rows]}, ["orders.history"], "ok"
        order = repo.order(oid)
        data = {"order_id": oid, "status": order.status}
        refs = [f"order.{oid}"]
        if tool == "cancel":
            payment = repo.payment(oid)
            data["payment"] = payment.status
            refs.append(f"payment.{payment.payment_id}")
        if tool == "details":
            data.update(
                items=[item.name for item in repo.items(oid)],
                amount=str(order.amount),
                currency=order.currency,
                date=order.order_date.isoformat(),
            )
        if tool in {
            "payment",
            "reconcile",
            "transactions",
            "refund_status",
            "eligibility",
            "return",
        }:
            p = repo.payment(oid)
            refs.append(f"payment.{p.payment_id}")
            data.update(
                payment_id=p.payment_id,
                payment=p.status,
                currency=p.currency,
                amount=str(p.amount),
                refunded=str(p.refunded),
            )
            if tool in {"refund_status", "transactions"}:
                claims = repo.refunds(oid)
                data["reviews"] = [
                    a.status
                    for a in db.scalars(
                        select(ApprovalRequest)
                        .filter_by(**run.owner, order_id=oid)
                        .where(ApprovalRequest.status != "COMPLETED")
                        .order_by(ApprovalRequest.created_at.desc())
                        .limit(5)
                    )
                ]
                data["claims"] = [[r.refund_id, r.status, str(r.amount)] for r in claims]
                refs.extend(f"refund.{r.refund_id}" for r in claims)
    if tool in {"eligibility", "return"}:
        try:
            data.update(available=str(eligibility(run.engine, principal, oid)), eligible=True)
        except (DatabaseOperationError, ResourceNotFoundError):
            raise
        except BusinessError as e:
            data.update(eligible=False, reason=str(e))
        if tool == "return":
            match = policies.lookup("return", principal)
            if not match:
                return data, refs, "insufficient"
            data["policy"] = match[1]
            refs.append(match[0])
    return data, refs, "ok"


def key_for(run):
    return "workflow:" + run.w.id


def committed(run, task):
    if task.tool not in {"propose", "settle", "pay"}:
        return None
    operation = {"propose": "refund.request", "settle": "refund.mock", "pay": "payment.mock"}[
        task.tool
    ]
    with transaction(run.engine) as db:
        repo = Repository(db, run.principal)
        repo.order(task.order_id)
        repo.payment(task.order_id)
        if task.tool == "propose":
            existing = db.scalar(
                select(ApprovalRequest).filter_by(
                    **run.owner, workflow_id=run.w.id, order_id=task.order_id
                )
            )
            if existing:
                return proposal(existing)
        row = db.get(IdempotencyRecord, dict(**run.owner, key=key_for(run), operation=operation))
        if row and row.response:
            if task.tool == "pay":
                payment = json.loads(row.response)
                if payment.get("method") != task.method or payment.get("order_id") != task.order_id:
                    raise ResourceNotFoundError()
                return payment
            receipt = RefundResult.model_validate_json(row.response)
            if receipt.order_id != task.order_id:
                raise ResourceNotFoundError()
            return receipt.model_dump(mode="json")


def mutate(run, task):
    if task.tool == "pay":
        return Commerce(run.engine, run.principal).pay(
            task.order_id, task.method, workflow_key=key_for(run)
        )
    if task.tool == "settle":
        # Available only to a trusted, explicit sandbox command created by the server.
        cmd = RefundRequest.model_validate(run.w.settings["command"])
        result = simulate_refund(run.engine, run.principal, cmd, key_for(run))
    elif task.tool == "propose":
        cmd = RefundRequest(
            order_id=task.order_id,
            amount=task.amount,
            currency="USD" if task.amount else None,
            reason="Customer requested review",
        )
        if run.w.settings.get("intake"):
            cmd = RefundRequest.model_validate(run.w.settings["intake"])
        return create_approval_request(run, cmd)
    else:
        raise ValueError("Unregistered operation")
    return result.model_dump(mode="json")


def ticket(run, results, reason):
    with transaction(run.engine, write=True) as db:
        run.current(db)
        from src.services.security import check_owner

        check_owner(db, run.principal, "chat", True)
        existing = db.scalar(select(SupportTicket).filter_by(**run.owner, workflow_ref=run.w.id))
        if existing:
            return existing.ticket_id
        verified = [r for r in results if r.status == "ok" and r.task.order_id]
        order = verified[0].task.order_id if verified else None
        if order:
            Repository(db, run.principal).order(order)
        issues = list(
            dict.fromkeys(
                r.task.tool
                for r in results
                if r.status != "ok"
                or r.task.tool in {"investigate", "reconcile", "replacement", "cancel"}
            )
        )
        high = "reconcile" in issues
        priority = "high" if high else "normal"
        created = now()
        details = dict(
            reason=reason,
            summary="Review " + ", ".join(issues or ["support request"]),
            references=[ref for r in verified for ref in r.evidence],
            unresolved=issues,
            next_action="Compare charge references with customer"
            if high
            else "Contact customer and review evidence",
        )
        row = SupportTicket(
            **run.owner,
            order_id=order,
            workflow_ref=run.w.id,
            subject=details["summary"][:120],
            status="open",
            priority=priority,
            sla_due_at=default_sla_due(priority, created),
            created_at=created,
            updated_at=created,
            details=details,
        )
        db.add(row)
        db.flush()
        return row.ticket_id
