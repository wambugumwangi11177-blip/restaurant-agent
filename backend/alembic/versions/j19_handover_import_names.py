"""Import handover staff names when PIN users are missing."""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "j19_handover_import_names"
down_revision = "j18_platform_history_import"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("kitchen_handovers", sa.Column("import_issued_by", sa.String(), nullable=True))
    op.add_column("kitchen_handovers", sa.Column("import_accepted_by", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("kitchen_handovers", "import_accepted_by")
    op.drop_column("kitchen_handovers", "import_issued_by")