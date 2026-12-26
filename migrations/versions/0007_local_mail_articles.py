"""Local signup, recovery and workspace article versions."""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "local_mail",
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("nonce", sa.String(32), nullable=False),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.tenant_id"), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("purpose", sa.String(16), nullable=False),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id")),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_mail_recipient", "local_mail", ["tenant_id", "email", "purpose"])
    op.create_table(
        "article_versions",
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.tenant_id"), primary_key=True),
        sa.Column("article_id", sa.String(32), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "version > 0 AND stage IN ('draft','published','archived','superseded')",
            name="ck_article_stage",
        ),
    )


def downgrade():
    op.drop_table("article_versions")
    op.drop_table("local_mail")
