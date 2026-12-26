"""add login tokens and set the default user timezone

Revision ID: 45ebdab341f6
Revises: 612b4789d5ea
Create Date: 2026-12-26 22:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '45ebdab341f6'
down_revision: str | Sequence[str] | None = '612b4789d5ea'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # users.timezone already exists (first migration) with a default of 'UTC', and
    # nothing has ever set it, so every row is 'UTC' by default and not by choice.
    # The dashboard buckets days and weeks by it, so move never-set rows and the
    # default to the home zone. A user in another zone sets their own later.
    op.execute("ALTER TABLE users ALTER COLUMN timezone SET DEFAULT 'America/Vancouver'")
    op.execute("UPDATE users SET timezone = 'America/Vancouver' WHERE timezone = 'UTC'")

    # One-time dashboard login links. Only the SHA-256 of the token is stored, so a
    # copy of this table cannot be used to log in. used_at is set by the single
    # UPDATE that consumes a token, which is what makes a token single-use.
    op.execute("""
        CREATE TABLE login_tokens (
            id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            user_id    bigint NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash text NOT NULL UNIQUE CHECK (length(token_hash) = 64),
            expires_at timestamptz NOT NULL,
            used_at    timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)

    # Postgres does not index foreign keys on its own; this serves "tokens of one
    # user" and the cleanup of a user's old tokens. token_hash is already indexed by
    # its UNIQUE constraint, which is the lookup that matters.
    op.execute("CREATE INDEX login_tokens_user_idx ON login_tokens (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE login_tokens")
    # Not exactly reversible: a row that was deliberately set to the home zone cannot
    # be told apart from one the upgrade moved, so both go back to the old default.
    op.execute("ALTER TABLE users ALTER COLUMN timezone SET DEFAULT 'UTC'")
    op.execute("UPDATE users SET timezone = 'UTC' WHERE timezone = 'America/Vancouver'")
