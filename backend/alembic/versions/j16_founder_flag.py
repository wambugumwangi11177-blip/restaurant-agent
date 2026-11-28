"""Founder platform flag + problem resolution."""
import sqlalchemy as sa
from alembic import op

revision = "j16_founder_flag"
down_revision = "j15_store_insights_register"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "users" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("users")}
        if "is_founder" not in cols:
            op.add_column(
                "users",
                sa.Column("is_founder", sa.Boolean(), nullable=False, server_default="0"),
            )
    if "client_errors" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("client_errors")}
        if "resolved_at" not in cols:
            op.add_column("client_errors", sa.Column("resolved_at", sa.DateTime(), nullable=True))
        if "resolved_by_user_id" not in cols:
            op.add_column(
                "client_errors",
                sa.Column("resolved_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            )


def downgrade() -> None:
    op.drop_column("client_errors", "resolved_by_user_id")
    op.drop_column("client_errors", "resolved_at")
    op.drop_column("users", "is_founder")