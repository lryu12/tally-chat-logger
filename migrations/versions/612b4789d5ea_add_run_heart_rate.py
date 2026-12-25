"""add run heart rate

Revision ID: 612b4789d5ea
Revises: b9de4879cd99
Create Date: 2026-12-26 19:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '612b4789d5ea'
down_revision: str | Sequence[str] | None = 'b9de4879cd99'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Optional average heart rate for a run. Nullable: most runs won't have one, and
    # existing rows have none. Pace is deliberately not stored: it is duration divided
    # by distance, so a stored pace could disagree with its own inputs.
    op.execute("""
        ALTER TABLE runs
        ADD COLUMN avg_heart_rate smallint
            CHECK (avg_heart_rate BETWEEN 30 AND 250)
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE runs DROP COLUMN avg_heart_rate")
