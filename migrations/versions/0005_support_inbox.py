"""Add ticket priority, assignment, SLA fields and append-only ticket_messages."""

import json
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

from src.core.config import SLA_HOURS, default_sla_due

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def _parse_dt(value):
    if value is None:
        return datetime.now(UTC)
    if isinstance(value, str):
        dt = datetime.fromisoformat(value)
    else:
        dt = value
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _parse_details(raw):
    if raw is None:
        return None
    if isinstance(raw, dict):
        return dict(raw)
    return json.loads(raw)


def upgrade():
    with op.batch_alter_table("support_tickets", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "priority",
                sa.String(length=16),
                nullable=False,
                server_default="normal",
            )
        )
        batch_op.add_column(sa.Column("assignee_id", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column(
                "sla_manual",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column("first_response_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_unique_constraint(
            "uq_ticket_scope", ["tenant_id", "customer_id", "ticket_id"]
        )
        batch_op.create_foreign_key(
            "fk_ticket_assignee",
            "tenant_memberships",
            ["assignee_id", "tenant_id"],
            ["user_id", "tenant_id"],
        )
        batch_op.create_check_constraint(
            "ck_ticket_priority",
            "priority IN ('normal','high','urgent')",
        )
        batch_op.create_index(
            "ix_tickets_sla", ["tenant_id", "status", "sla_due_at"], unique=False
        )
        batch_op.create_index(
            "ix_tickets_assignee", ["tenant_id", "assignee_id"], unique=False
        )

    # Backfill priority from details JSON, strip details.priority so column is the
    # sole source of truth, and backfill sla_due_at on open tickets using SLA_HOURS.
    conn = op.get_bind()
    tickets = sa.table(
        "support_tickets",
        sa.column("ticket_id", sa.Integer),
        sa.column("status", sa.String),
        sa.column("priority", sa.String),
        sa.column("sla_due_at", sa.DateTime(timezone=True)),
        sa.column("details", sa.JSON),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    rows = conn.execute(
        sa.select(
            tickets.c.ticket_id,
            tickets.c.status,
            tickets.c.details,
            tickets.c.created_at,
        )
    ).all()
    for row in rows:
        details = _parse_details(row.details)
        raw_priority = details.get("priority") if details else None
        priority = raw_priority if raw_priority in SLA_HOURS else "normal"
        updated_details = details
        if details is not None and "priority" in details:
            updated_details = {k: v for k, v in details.items() if k != "priority"}
        sla_due = default_sla_due(priority, _parse_dt(row.created_at)) if row.status == "open" else None
        values = {"priority": priority, "sla_due_at": sla_due}
        if updated_details is not details:
            values["details"] = updated_details
        conn.execute(
            tickets.update().where(tickets.c.ticket_id == row.ticket_id).values(**values)
        )

    op.create_table(
        "ticket_messages",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.String(length=32), nullable=False),
        sa.Column("author_role", sa.String(length=16), nullable=False),
        sa.Column("visibility", sa.String(length=16), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "author_role IN ('customer','support','manager')", name="ck_ticket_msg_role"
        ),
        sa.CheckConstraint(
            "visibility IN ('public','internal')", name="ck_ticket_msg_visibility"
        ),
        sa.CheckConstraint(
            "author_role <> 'customer' OR visibility = 'public'",
            name="ck_ticket_msg_customer_public",
        ),
        sa.CheckConstraint(
            "length(trim(body)) > 0 AND length(body) <= 4000", name="ck_ticket_msg_body"
        ),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id", "ticket_id"],
            [
                "support_tickets.tenant_id",
                "support_tickets.customer_id",
                "support_tickets.ticket_id",
            ],
            name="fk_ticket_message_ticket",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("ticket_messages", schema=None) as batch_op:
        batch_op.create_index(
            "ix_ticket_messages_ticket",
            ["tenant_id", "ticket_id", "visibility", "id"],
            unique=False,
        )


def downgrade():
    with op.batch_alter_table("ticket_messages", schema=None) as batch_op:
        batch_op.drop_index("ix_ticket_messages_ticket")
    op.drop_table("ticket_messages")

    # Restore details.priority before dropping the column so prior revisions stay consistent.
    conn = op.get_bind()
    tickets = sa.table(
        "support_tickets",
        sa.column("ticket_id", sa.Integer),
        sa.column("priority", sa.String),
        sa.column("details", sa.JSON),
    )
    for row in conn.execute(
        sa.select(tickets.c.ticket_id, tickets.c.priority, tickets.c.details)
    ).all():
        if row.priority in ("high", "urgent") or (row.details is not None):
            details = _parse_details(row.details) or {}
            details["priority"] = "high" if row.priority in ("high", "urgent") else "normal"
            conn.execute(
                tickets.update()
                .where(tickets.c.ticket_id == row.ticket_id)
                .values(details=details)
            )

    with op.batch_alter_table("support_tickets", schema=None) as batch_op:
        batch_op.drop_index("ix_tickets_assignee")
        batch_op.drop_index("ix_tickets_sla")
        batch_op.drop_constraint("ck_ticket_priority", type_="check")
        batch_op.drop_constraint("fk_ticket_assignee", type_="foreignkey")
        batch_op.drop_constraint("uq_ticket_scope", type_="unique")
        batch_op.drop_column("first_response_at")
        batch_op.drop_column("sla_manual")
        batch_op.drop_column("sla_due_at")
        batch_op.drop_column("assignee_id")
        batch_op.drop_column("priority")
