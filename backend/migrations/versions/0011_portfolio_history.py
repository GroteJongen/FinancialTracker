"""Explicit PLN contributions and daily observed account valuations."""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "account_contributions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("trade_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancellation_reason", sa.String(500)),
        sa.UniqueConstraint("account_id", "request_id", name="uq_account_contribution_request"),
        sa.CheckConstraint("amount > 0 AND amount < 10000000000", name="ck_contribution_amount"),
        sa.CheckConstraint(
            "(cancelled_at IS NULL AND cancellation_reason IS NULL) OR "
            "(cancelled_at IS NOT NULL AND cancellation_reason IS NOT NULL "
            "AND length(trim(cancellation_reason)) > 0)",
            name="ck_contribution_cancellation",
        ),
    )
    op.create_index("ix_account_contributions_account_id", "account_contributions", ["account_id"])
    op.create_table(
        "account_observations",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id"), primary_key=True),
        sa.Column("observed_on", sa.Date(), primary_key=True),
        sa.Column("cost", sa.Numeric(78, 24)),
        sa.Column("value", sa.Numeric(78, 24)),
        sa.Column("income", sa.Numeric(78, 24)),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "cost >= 0 AND value >= 0 AND income >= 0", name="ck_account_observation_amounts"
        ),
    )


def downgrade():
    op.drop_table("account_observations")
    op.drop_index("ix_account_contributions_account_id", table_name="account_contributions")
    op.drop_table("account_contributions")
