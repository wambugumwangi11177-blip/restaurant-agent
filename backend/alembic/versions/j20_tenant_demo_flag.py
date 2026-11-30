"""Demo tenants may use align_sales_to_yesterday without env overrides."""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "j20_tenant_demo_flag"
down_revision = "j19_handover_import_names"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column("is_demo_tenant", sa.Boolean(), nullable=False, server_default="0"),
    )
    op.execute(
        """
        UPDATE tenants
        SET is_demo_tenant = TRUE
        WHERE lower(trim(name)) LIKE '%(demo)%'
           OR lower(trim(name)) IN ('demo restaurant')
        """
    )


def downgrade() -> None:
    op.drop_column("tenants", "is_demo_tenant")