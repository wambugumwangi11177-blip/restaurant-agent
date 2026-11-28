"""Store insights + register checks."""
import sqlalchemy as sa
from alembic import op

revision = "j15_store_insights_register"
down_revision = "j14_client_errors"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()
    if "store_insights" not in tables:
        op.create_table(
            "store_insights",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("restaurants.id"), nullable=False),
            sa.Column("insight_type", sa.String(), nullable=False),
            sa.Column("touches_money", sa.Boolean(), nullable=False, server_default="0"),
            sa.Column("actor_staff_role", sa.String(), nullable=False, server_default="owner"),
            sa.Column("status", sa.String(), nullable=False, server_default="needs_approval"),
            sa.Column("noticed", sa.Text(), nullable=False),
            sa.Column("why_it_matters", sa.Text(), nullable=False, server_default=""),
            sa.Column("suggested_change", sa.Text(), nullable=False, server_default=""),
            sa.Column("action_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("decided_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("decided_at", sa.DateTime(), nullable=True),
            sa.Column("applied_at", sa.DateTime(), nullable=True),
            sa.Column("owner_note", sa.Text(), nullable=False, server_default=""),
        )
        op.create_index("ix_store_insights_restaurant_status", "store_insights", ["restaurant_id", "status"])
    if "register_checks" not in tables:
        op.create_table(
            "register_checks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("restaurants.id"), nullable=False),
            sa.Column("business_date", sa.Date(), nullable=False),
            sa.Column("phase", sa.String(), nullable=False),
            sa.Column("counted_cents", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        )
        op.create_index("ix_register_checks_restaurant_date_phase", "register_checks", ["restaurant_id", "business_date", "phase"], unique=True)
    if "restaurants" in tables:
        cols = {c["name"] for c in inspector.get_columns("restaurants")}
        if "register_open_reminder_time" not in cols:
            op.add_column("restaurants", sa.Column("register_open_reminder_time", sa.String(), nullable=False, server_default="08:00"))


def downgrade() -> None:
    op.drop_column("restaurants", "register_open_reminder_time")
    op.drop_table("register_checks")
    op.drop_table("store_insights")