"""add ignored parse status

Revision ID: b9de4879cd99
Revises: 93c1ad18f126
Create Date: 2026-12-17 13:26:00.510860

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'b9de4879cd99'
down_revision: str | Sequence[str] | None = '93c1ad18f126'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 'ignored' is for messages the parser skips on purpose (bot commands such as
    # /start). 'rejected' stays "the user said no to a parse". The CHECK was
    # declared inline, so Postgres named it raw_messages_parse_status_check.
    op.execute("""
        ALTER TABLE raw_messages
        DROP CONSTRAINT raw_messages_parse_status_check,
        ADD CONSTRAINT raw_messages_parse_status_check
            CHECK (parse_status IN
                ('pending', 'parsed', 'confirmed', 'rejected', 'failed', 'ignored'))
    """)


def downgrade() -> None:
    # Rows already marked 'ignored' would violate the old CHECK, so put them back
    # to 'pending' (their original state) before restoring it.
    op.execute("UPDATE raw_messages SET parse_status = 'pending' WHERE parse_status = 'ignored'")
    op.execute("""
        ALTER TABLE raw_messages
        DROP CONSTRAINT raw_messages_parse_status_check,
        ADD CONSTRAINT raw_messages_parse_status_check
            CHECK (parse_status IN
                ('pending', 'parsed', 'confirmed', 'rejected', 'failed'))
    """)
