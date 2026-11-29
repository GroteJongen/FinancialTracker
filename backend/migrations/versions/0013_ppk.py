"""Owner-private aggregate PPK account, salary periods and immutable dated balances."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def rates():
    return [
        sa.Column("salary", sa.Numeric(18, 2)),
        sa.Column("employee_rate", sa.Numeric(6, 2), nullable=False),
        sa.Column("employee_extra", sa.Numeric(6, 2), nullable=False),
        sa.Column("employer_rate", sa.Numeric(6, 2), nullable=False),
        sa.Column("other_income", sa.Numeric(18, 2), nullable=False),
        sa.Column("paused", sa.Boolean(), nullable=False),
    ]


def upgrade():
    op.drop_constraint("ck_accounts_kind", "accounts", type_="check")
    op.create_check_constraint(
        "ck_accounts_kind", "accounts", "kind IN ('IKE', 'IKZE', 'STANDARD', 'IKE_BONDS', 'PPK')"
    )
    op.create_table(
        "ppk_profiles",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("accounts.id"), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("owners.id"), nullable=False, unique=True),
        sa.Column("started_on", sa.Date(), nullable=False),
        sa.Column("first_payment_on", sa.Date(), nullable=False),
        *rates(),
        sa.Column("bonus_mode", sa.String(20), nullable=False),
        sa.Column("welcome_elsewhere", sa.Boolean(), nullable=False),
        sa.Column("welcome_on", sa.Date()),
        sa.Column("annual_bonuses", postgresql.JSONB(), nullable=False),
        sa.Column("retirement_started", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.CheckConstraint("salary >= 0 AND other_income >= 0", name="ck_ppk_salary"),
        sa.CheckConstraint(
            (
                "employee_rate BETWEEN 0.5 AND 2 AND employee_extra BETWEEN 0 AND 2 AND "
                "employer_rate BETWEEN 1.5 AND 4"
            ),
            name="ck_ppk_rates",
        ),
        sa.CheckConstraint(
            "first_payment_on >= started_on AND revision > 0", name="ck_ppk_dates_revision"
        ),
    )
    op.create_table(
        "ppk_periods",
        sa.Column(
            "account_id", sa.Uuid(), sa.ForeignKey("ppk_profiles.account_id"), primary_key=True
        ),
        sa.Column("effective_from", sa.Date(), primary_key=True),
        *rates(),
        sa.CheckConstraint("salary >= 0 AND other_income >= 0", name="ck_ppk_period_salary"),
        sa.CheckConstraint(
            (
                "employee_rate BETWEEN 0.5 AND 2 AND employee_extra BETWEEN 0 AND 2 AND "
                "employer_rate BETWEEN 1.5 AND 4"
            ),
            name="ck_ppk_period_rates",
        ),
    )
    op.create_table(
        "ppk_balances",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id", sa.Uuid(), sa.ForeignKey("ppk_profiles.account_id"), nullable=False
        ),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        *[
            sa.Column(key, sa.Numeric(18, 2), nullable=key != "value")
            for key in (
                "value",
                "employee_paid",
                "employer_paid",
                "state_paid",
                "employer_value",
                "state_value",
            )
        ],
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.UniqueConstraint("account_id", "request_id", name="uq_ppk_balance_request"),
        sa.CheckConstraint(
            (
                "value >= 0 AND employee_paid >= 0 AND employer_paid >= 0 AND state_paid >= "
                "0 AND employer_value >= 0 AND state_value >= 0"
            ),
            name="ck_ppk_balance_amounts",
        ),
        sa.CheckConstraint(
            (
                "(employee_paid IS NULL AND employer_paid IS NULL AND state_paid IS NULL) OR "
                "(employee_paid IS NOT NULL AND employer_paid IS NOT NULL AND state_paid IS "
                "NOT NULL)"
            ),
            name="ck_ppk_paid_complete",
        ),
        sa.CheckConstraint(
            (
                "(employer_value IS NULL AND state_value IS NULL) OR (employer_value IS NOT "
                "NULL AND state_value IS NOT NULL AND employer_value + state_value <= value)"
            ),
            name="ck_ppk_value_complete",
        ),
    )
    op.create_index("ix_ppk_balances_account_id", "ppk_balances", ["account_id"])
    op.create_table(
        "ppk_audits",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id", sa.Uuid(), sa.ForeignKey("ppk_profiles.account_id"), nullable=False
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("configuration", postgresql.JSONB(), nullable=False),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
    )
    op.create_index("ix_ppk_audits_account_id", "ppk_audits", ["account_id"])


def downgrade():
    for table in ("ppk_audits", "ppk_balances", "ppk_periods", "ppk_profiles"):
        op.drop_table(table)
    # Existing PPK accounts intentionally prevent downgrade rather than deleting user data.
    op.drop_constraint("ck_accounts_kind", "accounts", type_="check")
    op.create_check_constraint(
        "ck_accounts_kind", "accounts", "kind IN ('IKE', 'IKZE', 'STANDARD', 'IKE_BONDS')"
    )
