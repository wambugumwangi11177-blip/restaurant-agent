"""Platform import background jobs."""
import sqlalchemy as sa
from alembic import op

revision = "j17_platform_import_jobs"
down_revision = "j16_founder_flag"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "platform_import_jobs" in sa.inspect(bind).get_table_names():
        return
    op.create_table(
        "platform_import_jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("uploaded_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("filename", sa.String(), nullable=False, server_default=""),
        sa.Column("file_path", sa.String(), nullable=False),
        sa.Column("sheet", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("result_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text(), nullable=False, server_default=""),
        sa.Column("align_sales_to_yesterday", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_platform_import_jobs_restaurant", "platform_import_jobs", ["restaurant_id", "status"])


def downgrade() -> None:
    op.drop_table("platform_import_jobs")