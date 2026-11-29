"""History pack import — provenance rows, dated expenses, production log."""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "j18_platform_history_import"
down_revision = "j17_platform_import_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "running_costs",
        sa.Column("first_due_on", sa.Date(), nullable=True),
    )
    op.execute(
        """
        UPDATE running_costs
        SET first_due_on = COALESCE(next_due_on, date(approved_at))
        WHERE first_due_on IS NULL
          AND status = 'approved'
        """
    )
    op.add_column(
        "platform_import_jobs",
        sa.Column("import_kind", sa.String(), nullable=False, server_default="template"),
    )
    for table in (
        "kitchen_handovers",
        "delivery_receipts",
        "spoilage_records",
        "day_cash_closes",
        "day_closes",
    ):
        op.add_column(
            table,
            sa.Column("record_source", sa.String(), nullable=False, server_default="live"),
        )
    op.add_column("delivery_receipts", sa.Column("invoice_reference", sa.String(), nullable=True))
    op.add_column("delivery_receipts", sa.Column("invoice_due_on", sa.Date(), nullable=True))
    op.add_column("delivery_receipts", sa.Column("invoice_paid_at", sa.DateTime(), nullable=True))
    op.add_column("delivery_receipts", sa.Column("grn_reference", sa.String(), nullable=True))
    op.alter_column("kitchen_handovers", "chef_id", existing_type=sa.Integer(), nullable=True)
    op.alter_column("spoilage_records", "chef_id", existing_type=sa.Integer(), nullable=True)
    op.create_table(
        "restaurant_expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("business_date", sa.Date(), nullable=False, index=True),
        sa.Column("label", sa.String(), nullable=False, server_default=""),
        sa.Column("amount_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("category", sa.String(), nullable=False, server_default=""),
        sa.Column("record_source", sa.String(), nullable=False, server_default="import"),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "kitchen_production_batches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("restaurant_id", sa.Integer(), sa.ForeignKey("restaurants.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("business_date", sa.Date(), nullable=False, index=True),
        sa.Column("batch_name", sa.String(), nullable=False, server_default=""),
        sa.Column("dish_name", sa.String(), nullable=False, server_default=""),
        sa.Column("portions", sa.Float(), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("record_source", sa.String(), nullable=False, server_default="import"),
        sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("running_costs", "first_due_on")
    op.drop_table("kitchen_production_batches")
    op.drop_table("restaurant_expenses")
    op.alter_column("spoilage_records", "chef_id", existing_type=sa.Integer(), nullable=False)
    op.alter_column("kitchen_handovers", "chef_id", existing_type=sa.Integer(), nullable=False)
    op.drop_column("delivery_receipts", "grn_reference")
    op.drop_column("delivery_receipts", "invoice_paid_at")
    op.drop_column("delivery_receipts", "invoice_due_on")
    op.drop_column("delivery_receipts", "invoice_reference")
    for table in (
        "day_closes",
        "day_cash_closes",
        "spoilage_records",
        "delivery_receipts",
        "kitchen_handovers",
    ):
        op.drop_column(table, "record_source")
    op.drop_column("platform_import_jobs", "import_kind")