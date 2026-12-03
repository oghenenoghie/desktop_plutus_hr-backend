"""Merge split bank allocations with desktop accounting migration heads.

Revision ID: 20261203mergebankheads
Revises: 20261203bankalloc, 20261201desktopacctmerge
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261203mergebankheads"
down_revision: Union[str, Sequence[str], None] = (
    "20261203bankalloc",
    "20261201desktopacctmerge",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
