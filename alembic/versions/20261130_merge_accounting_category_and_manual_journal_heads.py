"""Merge accounting category and manual journal migration heads.

Revision ID: 20261130mergeacctheads
Revises: 20261130acctcats, 20261130manualjournal
"""

from typing import Sequence, Union

from alembic import op


revision: str = "20261130mergeacctheads"
down_revision: Union[str, Sequence[str], None] = (
    "20261130acctcats",
    "20261130manualjournal",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
