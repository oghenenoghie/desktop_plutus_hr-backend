"""Merge desktop bill attachments and document-category migrations."""

from typing import Sequence, Union

from alembic import op


revision: str = "20261201desktopacctmerge"
down_revision: Union[str, Sequence[str], None] = (
    "20261201billattachdesk",
    "20261201desktopinvoicecat",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
