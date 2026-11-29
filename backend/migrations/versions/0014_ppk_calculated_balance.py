"""Persist the calculated PPK contribution balance separately from actual marks."""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("ppk_profiles", sa.Column("calculated_balance", sa.Numeric(18, 2)))
    op.add_column("ppk_profiles", sa.Column("calculated_on", sa.Date()))


def downgrade():
    op.drop_column("ppk_profiles", "calculated_on")
    op.drop_column("ppk_profiles", "calculated_balance")
