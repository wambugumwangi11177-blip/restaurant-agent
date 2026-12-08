"""Preserve source purchase units and invoice amounts for receipt reconciliation."""
from alembic import op
import sqlalchemy as sa

revision = "j21_receipt_values"
down_revision = "j20_tenant_demo_flag"
branch_labels = None
depends_on = None

columns = {
    "day_close_lines": {"stock_key": sa.String, "service_date": sa.Date, "issued_qty": sa.Float},
    "delivery_receipts": {"invoice_face_cents": sa.Integer, "invoice_paid_cents": sa.Integer, "invoice_open_cents": sa.Integer},
    "delivery_receipt_lines": {"source_line": sa.String, "buy_quantity": sa.Float, "buy_unit": sa.String,
                               "buy_price_cents": sa.Integer, "invoice_value_cents": sa.Integer}
}


def upgrade():
    for table, fields in columns.items():
        for name, kind in fields.items():
            op.add_column(table, sa.Column(name, kind(), nullable=True))


def downgrade():
    for table, fields in reversed(list(columns.items())):
        for name in reversed(fields):
            op.drop_column(table, name)
