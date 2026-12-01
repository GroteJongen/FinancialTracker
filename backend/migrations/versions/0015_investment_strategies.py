"""Persist portfolio allocation strategy preferences."""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "investment_strategies",
        sa.Column(
            "owner_id",
            sa.Uuid(),
            sa.ForeignKey("owners.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("stocks_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("etfs_pct", sa.Numeric(5, 2), nullable=False),
        sa.Column("bonds_pct", sa.Numeric(5, 2), nullable=False, server_default="20"),
        sa.Column("include_bond_interest", sa.Boolean(), nullable=False),
        sa.Column("rebalance_mode", sa.String(20), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "stocks_pct BETWEEN 0 AND 100 AND etfs_pct BETWEEN 0 AND 100 "
            "AND bonds_pct BETWEEN 0 AND 100 AND stocks_pct + etfs_pct + bonds_pct = 100",
            name="ck_investment_strategy_allocation",
        ),
        sa.CheckConstraint(
            "rebalance_mode IN ('SELL_TO_BUY', 'MONTHLY_BUY')",
            name="ck_investment_strategy_mode",
        ),
    )


def downgrade():
    op.drop_table("investment_strategies")
