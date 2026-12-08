"""Keep a restaurant-scoped, dated copy of imported report evidence."""
from alembic import op
import sqlalchemy as sa

revision = "j22_history_reports"
down_revision = "j21_receipt_values"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "historical_report_sources",
        sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("service_date", sa.Date(), primary_key=True),
        sa.Column("source", sa.String(40), primary_key=True),
        sa.Column("original_date", sa.Date(), nullable=False),
        sa.Column("imported_at", sa.DateTime(), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("records", sa.LargeBinary(), nullable=False),
    )


def downgrade():
    op.drop_table("historical_report_sources")
