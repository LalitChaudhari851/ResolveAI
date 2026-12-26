"""Private, scoped ticket evidence. No schema change to existing tickets."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "ticket_photos",
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("ticket_id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id", "ticket_id"],
            [
                "support_tickets.tenant_id",
                "support_tickets.customer_id",
                "support_tickets.ticket_id",
            ],
        ),
    )


def downgrade():
    op.drop_table("ticket_photos")
