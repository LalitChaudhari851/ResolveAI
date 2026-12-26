"""Tenant and owner are part of each business reference, including foreign keys."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    Numeric,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
    event,
    false,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("UTC timestamp required")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Money(TypeDecorator):
    """Postgres NUMERIC, SQLite integer cents. Refuse implicit rounding."""

    impl = Numeric(14, 2)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(BigInteger() if dialect.name == "sqlite" else Numeric(14, 2))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if (
            not isinstance(value, Decimal)
            or not value.is_finite()
            or value != value.quantize(Decimal("0.01"))
        ):
            raise ValueError("Expected exact decimal money")
        if abs(value) >= Decimal("1000000000000"):
            raise ValueError("Amount out of range")
        return int(value * 100) if dialect.name == "sqlite" else value

    def process_result_value(self, value, dialect):
        return (
            Decimal(value).scaleb(-2) if dialect.name == "sqlite" and value is not None else value
        )


def now():
    return datetime.now(UTC)


class Times:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now, onupdate=now)


class Owner:
    tenant_id: Mapped[int]
    customer_id: Mapped[int]


class Tenant(Times, Base):
    __tablename__ = "tenants"
    tenant_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Customer(Times, Base):
    __tablename__ = "customers"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.tenant_id"), primary_key=True)
    customer_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))


def owner_fk():
    return ForeignKeyConstraint(
        ["tenant_id", "customer_id"], ["customers.tenant_id", "customers.customer_id"]
    )


def order_fk():
    return ForeignKeyConstraint(
        ["tenant_id", "customer_id", "order_id"],
        ["orders.tenant_id", "orders.customer_id", "orders.order_id"],
    )


class Order(Times, Base):
    __tablename__ = "orders"
    tenant_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int]
    recipient: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))
    order_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money())
    currency: Mapped[str] = mapped_column(String(3))
    __table_args__ = (
        owner_fk(),
        UniqueConstraint("tenant_id", "customer_id", "order_id"),
        UniqueConstraint("tenant_id", "customer_id", "order_id", "currency", "amount"),
        CheckConstraint("amount >= 0 AND currency IN ('USD','EUR','INR')", name="order_money"),
        CheckConstraint(
            "status IN ('placed','shipped','delivered','cancelled')", name="order_state"
        ),
    )


class OrderItem(Owner, Times, Base):
    __tablename__ = "order_items"
    item_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int]
    name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Money())
    __table_args__ = (
        order_fk(),
        CheckConstraint("quantity > 0 AND unit_price >= 0"),
        Index("ix_items_order", "tenant_id", "customer_id", "order_id"),
    )


class Payment(Owner, Times, Base):
    __tablename__ = "payments"
    payment_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int]
    reference: Mapped[str] = mapped_column(String(80))
    method: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(24))
    amount: Mapped[Decimal] = mapped_column(Money())
    refunded: Mapped[Decimal] = mapped_column(Money(), default=Decimal("0.00"))
    currency: Mapped[str] = mapped_column(String(3))
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id", "order_id", "currency", "amount"],
            [
                "orders.tenant_id",
                "orders.customer_id",
                "orders.order_id",
                "orders.currency",
                "orders.amount",
            ],
        ),
        UniqueConstraint("tenant_id", "order_id"),
        UniqueConstraint("tenant_id", "reference"),
        UniqueConstraint(
            "tenant_id", "customer_id", "order_id", "payment_id", "currency", "amount"
        ),
        CheckConstraint("amount > 0 AND refunded BETWEEN 0 AND amount", name="payment_balance"),
        CheckConstraint("method IN ('card','paypal')", name="payment_method"),
        CheckConstraint(
            """(status IN ('pending','paid','failed') AND refunded = 0)
        OR (status = 'partially_refunded' AND refunded > 0 AND refunded < amount)
        OR (status = 'refunded' AND refunded = amount)""",
            name="payment_state",
        ),
    )


class Refund(Owner, Times, Base):
    __tablename__ = "refunds"
    refund_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int]
    payment_id: Mapped[int]
    reference: Mapped[str] = mapped_column(String(80))
    amount: Mapped[Decimal] = mapped_column(Money())
    payment_amount: Mapped[Decimal] = mapped_column(Money())
    currency: Mapped[str] = mapped_column(String(3))
    status: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(300))
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id", "order_id", "payment_id", "currency", "payment_amount"],
            [
                "payments.tenant_id",
                "payments.customer_id",
                "payments.order_id",
                "payments.payment_id",
                "payments.currency",
                "payments.amount",
            ],
        ),
        UniqueConstraint("tenant_id", "reference"),
        CheckConstraint("amount > 0 AND amount <= payment_amount", name="refund_amount"),
        CheckConstraint("status IN ('requested','completed','rejected')", name="refund_state"),
        Index("ix_refunds_owner", "tenant_id", "customer_id", "order_id"),
        Index(
            "uq_pending_refund",
            "payment_id",
            unique=True,
            postgresql_where=text("status = 'requested'"),
            sqlite_where=text("status = 'requested'"),
        ),
        Index(
            "uq_full_refund",
            "payment_id",
            unique=True,
            postgresql_where=text("status = 'completed' AND amount = payment_amount"),
            sqlite_where=text("status = 'completed' AND amount = payment_amount"),
        ),
    )


class SupportTicket(Owner, Times, Base):
    __tablename__ = "support_tickets"
    ticket_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int | None]
    workflow_ref: Mapped[str | None] = mapped_column(String(32))
    details: Mapped[dict | None] = mapped_column(JSON)
    subject: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16))
    priority: Mapped[str] = mapped_column(String(16), default="normal", server_default="normal")
    assignee_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sla_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    sla_manual: Mapped[bool] = mapped_column(default=False, server_default=false())
    first_response_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    __table_args__ = (
        order_fk(),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.customer_id"],
            name="fk_ticket_owner",
        ),
        ForeignKeyConstraint(
            ["assignee_id", "tenant_id"],
            ["tenant_memberships.user_id", "tenant_memberships.tenant_id"],
            name="fk_ticket_assignee",
        ),
        UniqueConstraint("tenant_id", "customer_id", "ticket_id", name="uq_ticket_scope"),
        UniqueConstraint("workflow_ref", name="uq_ticket_workflow"),
        CheckConstraint("status IN ('open','closed')"),
        CheckConstraint("priority IN ('normal','high','urgent')", name="ck_ticket_priority"),
        Index("ix_tickets_owner", "tenant_id", "customer_id", "status"),
        Index("ix_tickets_sla", "tenant_id", "status", "sla_due_at"),
        Index("ix_tickets_assignee", "tenant_id", "assignee_id"),
    )


class TicketMessage(Owner, Base):
    __tablename__ = "ticket_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    ticket_id: Mapped[int]
    author_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id"))
    author_role: Mapped[str] = mapped_column(String(16))
    visibility: Mapped[str] = mapped_column(String(16))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id", "ticket_id"],
            [
                "support_tickets.tenant_id",
                "support_tickets.customer_id",
                "support_tickets.ticket_id",
            ],
            name="fk_ticket_message_ticket",
        ),
        CheckConstraint(
            "author_role IN ('customer','support','manager')", name="ck_ticket_msg_role"
        ),
        CheckConstraint("visibility IN ('public','internal')", name="ck_ticket_msg_visibility"),
        CheckConstraint(
            "author_role <> 'customer' OR visibility = 'public'",
            name="ck_ticket_msg_customer_public",
        ),
        CheckConstraint(
            "length(trim(body)) > 0 AND length(body) <= 4000",
            name="ck_ticket_msg_body",
        ),
        Index("ix_ticket_messages_ticket", "tenant_id", "ticket_id", "visibility", "id"),
    )


class AuditEvent(Owner, Base):
    __tablename__ = "audit_events"
    event_id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int]
    operation: Mapped[str] = mapped_column(String(40))
    reference: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (order_fk(), UniqueConstraint("tenant_id", "operation", "reference"))


class IdempotencyRecord(Times, Base):
    __tablename__ = "idempotency_records"
    tenant_id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(primary_key=True)
    operation: Mapped[str] = mapped_column(String(40), primary_key=True)
    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    response: Mapped[str | None] = mapped_column(String(512))
    __table_args__ = (
        owner_fk(),
        CheckConstraint("length(key) BETWEEN 1 AND 128 AND length(fingerprint) = 64"),
    )


class Conversation(Owner, Times, Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(24), default="open")
    active: Mapped[str | None] = mapped_column(String(32))
    last_order: Mapped[int | None]
    last_payment: Mapped[int | None]
    pending: Mapped[list] = mapped_column(JSON, default=list)
    __table_args__ = (
        owner_fk(),
        UniqueConstraint("tenant_id", "customer_id", "session_id"),
        UniqueConstraint("tenant_id", "customer_id", "id"),
    )


def conversation_fk():
    return ForeignKeyConstraint(
        ["tenant_id", "customer_id", "conversation_id"],
        ["conversations.tenant_id", "conversations.customer_id", "conversations.id"],
    )


class Workflow(Owner, Times, Base):
    __tablename__ = "workflows"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(32))
    request_id: Mapped[str] = mapped_column(String(128))
    fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    generation: Mapped[int] = mapped_column(default=1)
    deadline: Mapped[datetime] = mapped_column(UTCDateTime())
    lease_until: Mapped[datetime] = mapped_column(UTCDateTime())
    settings: Mapped[dict] = mapped_column(JSON)
    counters: Mapped[dict] = mapped_column(JSON, default=dict)
    output: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(48))
    __table_args__ = (
        conversation_fk(),
        UniqueConstraint("tenant_id", "customer_id", "request_id"),
        UniqueConstraint("tenant_id", "customer_id", "id"),
        Index("ix_workflow_conversation", "conversation_id", "created_at"),
    )


def workflow_fk():
    return ForeignKeyConstraint(
        ["tenant_id", "customer_id", "workflow_id"],
        ["workflows.tenant_id", "workflows.customer_id", "workflows.id"],
    )


class Message(Owner, Base):
    __tablename__ = "conversation_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(32))
    workflow_id: Mapped[str] = mapped_column(String(32))
    role: Mapped[str] = mapped_column(String(12))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (
        conversation_fk(),
        workflow_fk(),
        UniqueConstraint("workflow_id", "role"),
        CheckConstraint("role IN ('user','assistant')"),
        Index("ix_history", "conversation_id", "id"),
    )


class Snapshot(Owner, Base):
    __tablename__ = "workflow_checkpoints"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(String(32))
    encoding: Mapped[str] = mapped_column(String(16))
    payload: Mapped[bytes] = mapped_column(LargeBinary)
    info: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (workflow_fk(), Index("ix_snapshot", "workflow_id", "id"))


class ApprovalRequest(Owner, Times, Base):
    __tablename__ = "approval_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(String(32), unique=True)
    conversation_id: Mapped[str] = mapped_column(String(32))
    checkpoint_id: Mapped[str | None] = mapped_column(String(64))
    operation: Mapped[str] = mapped_column(String(20))
    order_id: Mapped[int]
    payment_id: Mapped[int]
    payment_amount: Mapped[Decimal] = mapped_column(Money())
    balance: Mapped[Decimal] = mapped_column(Money())
    amount: Mapped[Decimal] = mapped_column(Money())
    currency: Mapped[str] = mapped_column(String(3))
    reason: Mapped[str] = mapped_column(String(300))
    risk: Mapped[str] = mapped_column(String(24))
    level: Mapped[str] = mapped_column(String(16))
    policy: Mapped[str] = mapped_column(String(64))
    requester: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    version: Mapped[int] = mapped_column()
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    executed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    key: Mapped[str] = mapped_column(String(128), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    refund_id: Mapped[int | None] = mapped_column(ForeignKey("refunds.refund_id"), unique=True)
    outcome: Mapped[str | None] = mapped_column(String(300))
    __mapper_args__ = {"version_id_col": version, "version_id_generator": False}
    __table_args__ = (
        workflow_fk(),
        conversation_fk(),
        UniqueConstraint("tenant_id", "customer_id", "id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id", "order_id", "payment_id", "currency", "payment_amount"],
            [
                "payments.tenant_id",
                "payments.customer_id",
                "payments.order_id",
                "payments.payment_id",
                "payments.currency",
                "payments.amount",
            ],
        ),
        CheckConstraint(
            "operation='refund' AND currency='USD' AND amount>0 AND amount<=balance AND balance<=payment_amount"
        ),
        CheckConstraint(
            "level IN ('customer','support','manager','investigate') AND version>=1 AND length(fingerprint)=64"
        ),
        CheckConstraint(
            "status IN ('PENDING','APPROVED','REJECTED','EXPIRED','CANCELLED','EXECUTING','COMPLETED','FAILED','REVALIDATION_FAILED')"
        ),
        CheckConstraint(
            "(status='COMPLETED' AND refund_id IS NOT NULL AND executed_at IS NOT NULL) OR (status<>'COMPLETED' AND refund_id IS NULL AND executed_at IS NULL)"
        ),
        Index("ix_approval_queue", "tenant_id", "status", "created_at"),
        Index("ix_customer_approvals", "tenant_id", "customer_id", "created_at"),
        Index(
            "uq_open_proposal",
            "payment_id",
            "amount",
            unique=True,
            postgresql_where=text("status IN ('PENDING','APPROVED','EXECUTING')"),
            sqlite_where=text("status IN ('PENDING','APPROVED','EXECUTING')"),
        ),
    )


def approval_fk():
    return ForeignKeyConstraint(
        ["tenant_id", "customer_id", "approval_id"],
        ["approval_requests.tenant_id", "approval_requests.customer_id", "approval_requests.id"],
    )


class ApprovalDecision(Owner, Base):
    __tablename__ = "approval_decisions"
    approval_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    reviewer: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(300))
    fingerprint: Mapped[str] = mapped_column(String(64))
    version: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (
        approval_fk(),
        CheckConstraint(
            "action IN ('approve','confirm','reject','cancel') AND length(reason)>0 AND version>0"
        ),
    )


class ApprovalEvent(Owner, Base):
    __tablename__ = "approval_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    approval_id: Mapped[str] = mapped_column(String(32))
    workflow_id: Mapped[str] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    previous: Mapped[str | None] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(24))
    reason: Mapped[str] = mapped_column(String(300))
    correlation_id: Mapped[str] = mapped_column(String(64))
    refund_id: Mapped[int | None] = mapped_column(ForeignKey("refunds.refund_id"))
    version: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (
        approval_fk(),
        workflow_fk(),
        UniqueConstraint("approval_id", "version"),
    )


@event.listens_for(ApprovalRequest, "before_update")
def protect_proposal(mapper, connection, row):
    mutable = {
        "status",
        "version",
        "checkpoint_id",
        "outcome",
        "executed_at",
        "refund_id",
        "updated_at",
    }
    if any(a.history.has_changes() for a in inspect(row).attrs if a.key not in mutable):
        raise ValueError("Immutable proposal")


@event.listens_for(ApprovalRequest, "before_delete")
@event.listens_for(ApprovalDecision, "before_update")
@event.listens_for(ApprovalDecision, "before_delete")
@event.listens_for(ApprovalEvent, "before_update")
@event.listens_for(ApprovalEvent, "before_delete")
def append_only(mapper, connection, row):
    raise ValueError("Append-only approval history")


class User(Times, Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    active: Mapped[bool] = mapped_column(default=True)
    failed: Mapped[int] = mapped_column(default=0)
    last_login: Mapped[datetime | None] = mapped_column(UTCDateTime())
    credentials_changed: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)


class Membership(Times, Base):
    __tablename__ = "tenant_memberships"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.tenant_id"), primary_key=True)
    role: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(default=True)
    customer_id: Mapped[int | None]
    __table_args__ = (
        owner_fk(),
        UniqueConstraint("tenant_id", "customer_id"),
        CheckConstraint(
            "(role='customer' AND customer_id IS NOT NULL) OR (role IN ('support','manager','administrator') AND customer_id IS NULL)"
        ),
        Index("ix_members_role", "tenant_id", "role", "active"),
    )


class UserSession(Times, Base):
    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32))
    tenant_id: Mapped[int]
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["tenant_memberships.user_id", "tenant_memberships.tenant_id"]
        ),
        Index("ix_session_user", "user_id", "tenant_id", "revoked_at"),
    )


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("user_sessions.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class LoginBucket(Base):
    __tablename__ = "login_buckets"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    started: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    attempts: Mapped[int] = mapped_column(default=0)


class SecurityEvent(Base):
    __tablename__ = "security_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int | None] = mapped_column(ForeignKey("tenants.tenant_id"))
    actor_id: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(48))
    resource: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[str | None] = mapped_column(String(64))
    correlation_id: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (Index("ix_security_events", "tenant_id", "created_at"),)


event.listen(SecurityEvent, "before_update", append_only)
event.listen(SecurityEvent, "before_delete", append_only)
event.listen(TicketMessage, "before_update", append_only)
event.listen(TicketMessage, "before_delete", append_only)


class TicketPhoto(Owner, Base):
    __tablename__ = "ticket_photos"
    ticket_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "customer_id", "ticket_id"],
            [
                "support_tickets.tenant_id",
                "support_tickets.customer_id",
                "support_tickets.ticket_id",
            ],
        ),
    )


class LocalMail(Base):
    __tablename__ = "local_mail"
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(32))
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.tenant_id"))
    email: Mapped[str] = mapped_column(String(254))
    purpose: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    issued_at: Mapped[datetime] = mapped_column(UTCDateTime())
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    __table_args__ = (Index("ix_mail_recipient", "tenant_id", "email", "purpose"),)


class ArticleVersion(Base):
    __tablename__ = "article_versions"
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.tenant_id"), primary_key=True)
    article_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (
        CheckConstraint(
            "version > 0 AND stage IN ('draft','published','archived','superseded')",
            name="ck_article_stage",
        ),
    )


class NotificationRead(Base):
    __tablename__ = "notification_reads"
    tenant_id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    event_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=now)
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["tenant_memberships.user_id", "tenant_memberships.tenant_id"]
        ),
    )


class ThreadPreference(Owner, Base):
    __tablename__ = "thread_preferences"
    conversation_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    title: Mapped[str | None] = mapped_column(String(90))
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    __table_args__ = (conversation_fk(),)
