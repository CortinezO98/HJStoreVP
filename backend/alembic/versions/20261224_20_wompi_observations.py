"""Trazabilidad Wompi; no reconstruye pagos históricos."""
from alembic import op
import sqlalchemy as sa

revision = "20261224_20"
down_revision = "20261123_19"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wompi_payment_attempts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("transaction_id", sa.String(128), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("orders.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("reference", sa.String(255), nullable=False),
        sa.Column("amount_in_cents", sa.BigInteger(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("last_observed_status", sa.String(32), nullable=False),
        sa.Column("last_outcome", sa.String(32), nullable=False),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("environment", "transaction_id", name="uq_wompi_attempt_identity"),
    )
    op.create_index("ix_wompi_attempt_order", "wompi_payment_attempts", ["order_id"])
    op.create_index("ix_wompi_attempt_review", "wompi_payment_attempts", ["needs_review", "last_seen_at"])
    op.create_table(
        "wompi_payment_observations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("attempt_id", sa.Integer(),
                  sa.ForeignKey("wompi_payment_attempts.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("observed_reference", sa.String(255), nullable=False),
        sa.Column("observed_amount", sa.BigInteger(), nullable=True),
        sa.Column("observed_currency", sa.String(3), nullable=True),
        sa.Column("provider_status", sa.String(32), nullable=False),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=True),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("fingerprint", name="uq_wompi_observation_fingerprint"),
    )
    op.create_index("ix_wompi_observation_attempt", "wompi_payment_observations", ["attempt_id", "id"])


def downgrade():
    raise RuntimeError("No eliminar automáticamente evidencia de intentos de pago")
