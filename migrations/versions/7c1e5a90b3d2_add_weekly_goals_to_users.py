"""add weekly goals to users

Revision ID: 7c1e5a90b3d2
Revises: 45ebdab341f6
Create Date: 2026-12-31 10:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "7c1e5a90b3d2"
down_revision: str | Sequence[str] | None = "45ebdab341f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The dashboard's weekly ring was measured against constants in the code (4 runs,
    # 3 lifts, 40 km). They become per-user settings; the defaults are those same
    # numbers, so nothing changes until someone edits them. A constant DEFAULT with
    # NOT NULL is a metadata-only change in Postgres 11+, so existing rows are not
    # rewritten and the table is not locked for long. The CHECKs keep a typo
    # (0, or 4000 km) out however the value arrives.
    op.execute("""
        ALTER TABLE users
            ADD COLUMN goal_runs        smallint NOT NULL DEFAULT 4
                CHECK (goal_runs BETWEEN 1 AND 14),
            ADD COLUMN goal_lifts       smallint NOT NULL DEFAULT 3
                CHECK (goal_lifts BETWEEN 1 AND 14),
            ADD COLUMN goal_distance_km integer  NOT NULL DEFAULT 40
                CHECK (goal_distance_km BETWEEN 1 AND 500)
    """)


def downgrade() -> None:
    # Drops whatever goals people set; the code before this change used constants.
    op.execute("""
        ALTER TABLE users
            DROP COLUMN goal_runs,
            DROP COLUMN goal_lifts,
            DROP COLUMN goal_distance_km
    """)
