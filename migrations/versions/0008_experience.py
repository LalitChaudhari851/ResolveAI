"""Thread visibility, titles and per-membership notification reads."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "thread_preferences",
        sa.Column("conversation_id", sa.String(32), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(90)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id", "conversation_id"],
            ["conversations.tenant_id", "conversations.customer_id", "conversations.id"],
        ),
    )
    op.create_table(
        "notification_reads",
        sa.Column("tenant_id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.String(32), primary_key=True),
        sa.Column("event_key", sa.String(40), primary_key=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "tenant_id"], ["tenant_memberships.user_id", "tenant_memberships.tenant_id"]
        ),
    )


def downgrade():
    op.drop_table("notification_reads")
    op.drop_table("thread_preferences")
