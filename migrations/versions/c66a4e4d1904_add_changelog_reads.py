"""add changelog reads

Revision ID: c66a4e4d1904
Revises: de99516ac45b
Create Date: 2026-11-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c66a4e4d1904'
down_revision: Union[str, Sequence[str], None] = 'de99516ac45b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'changelog_reads',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('changelog_id', sa.Integer(), nullable=False),
        sa.Column('session_id', sa.String(), nullable=False),
        sa.Column('agent_type', sa.String(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['changelog_id'], ['ticket_changelog.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('changelog_id', 'session_id', name='uq_changelog_read'),
        sa.CheckConstraint("agent_type IN ('claude', 'codex', 'gemini')", name='ck_changelog_read_agent_type'),
    )
    op.create_index(op.f('ix_changelog_reads_changelog_id'), 'changelog_reads', ['changelog_id'], unique=False)
    op.create_index(op.f('ix_changelog_reads_session_id'), 'changelog_reads', ['session_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_changelog_reads_session_id'), table_name='changelog_reads')
    op.drop_index(op.f('ix_changelog_reads_changelog_id'), table_name='changelog_reads')
    op.drop_table('changelog_reads')
