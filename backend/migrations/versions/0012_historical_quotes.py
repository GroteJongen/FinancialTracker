"""Public dated closes and bounded download reservations; no changes to investor operations."""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "historical_quotes",
        sa.Column(
            "listing_id",
            sa.Uuid(),
            sa.ForeignKey("listings.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("symbol", sa.String(30), primary_key=True),
        sa.Column("observed_on", sa.Date(), primary_key=True),
        sa.Column("price", sa.Numeric(18, 8), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.CheckConstraint("price > 0 AND price < 10000000000", name="ck_historical_quote_price"),
    )
    op.create_table(
        "history_downloads",
        sa.Column(
            "listing_id",
            sa.Uuid(),
            sa.ForeignKey("listings.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("symbol", sa.String(30), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("as_of", sa.Date()),
        sa.Column("lease", sa.Uuid()),
        sa.Column("error", sa.String(30)),
    )


def downgrade():
    op.drop_table("history_downloads")
    op.drop_table("historical_quotes")
