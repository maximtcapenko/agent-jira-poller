"""extract agent_sessions

Revision ID: 69dfdabc65c7
Revises: c66a4e4d1904
Create Date: 2026-11-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '69dfdabc65c7'
down_revision: Union[str, Sequence[str], None] = 'c66a4e4d1904'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'agent_sessions',
        sa.Column('session_id', sa.String(), nullable=False),
        sa.Column('agent_type', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('session_id'),
        sa.CheckConstraint("agent_type IN ('claude', 'codex', 'gemini')", name='ck_session_agent_type'),
    )

    op.execute("""
        INSERT INTO agent_sessions (session_id, agent_type, created_at)
        SELECT session_id, agent_type, CURRENT_TIMESTAMP
        FROM (
            SELECT session_id, agent_type,
                   ROW_NUMBER() OVER (PARTITION BY session_id ORDER BY updated_at DESC) AS rn
            FROM tickets
        )
        WHERE rn = 1
    """)

    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('ck_agent_type', type_='check')
        batch_op.drop_column('agent_type')
        batch_op.create_foreign_key('fk_tickets_session_id_agent_sessions', 'agent_sessions', ['session_id'], ['session_id'])

    with op.batch_alter_table('changelog_reads') as batch_op:
        batch_op.drop_constraint('ck_changelog_read_agent_type', type_='check')
        batch_op.drop_column('agent_type')
        batch_op.create_foreign_key('fk_changelog_reads_session_id_agent_sessions', 'agent_sessions', ['session_id'], ['session_id'])


def downgrade() -> None:
    with op.batch_alter_table('changelog_reads') as batch_op:
        batch_op.drop_constraint('fk_changelog_reads_session_id_agent_sessions', type_='foreignkey')
        batch_op.add_column(sa.Column('agent_type', sa.String(), nullable=False, server_default='claude'))

    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('fk_tickets_session_id_agent_sessions', type_='foreignkey')
        batch_op.add_column(sa.Column('agent_type', sa.String(), nullable=False, server_default='claude'))

    op.execute("""
        UPDATE tickets
        SET agent_type = (SELECT agent_type FROM agent_sessions WHERE agent_sessions.session_id = tickets.session_id)
        WHERE EXISTS (SELECT 1 FROM agent_sessions WHERE agent_sessions.session_id = tickets.session_id)
    """)

    with op.batch_alter_table('tickets') as batch_op:
        batch_op.create_check_constraint('ck_agent_type', "agent_type IN ('claude', 'codex', 'gemini')")

    with op.batch_alter_table('changelog_reads') as batch_op:
        batch_op.create_check_constraint('ck_changelog_read_agent_type', "agent_type IN ('claude', 'codex', 'gemini')")

    op.drop_table('agent_sessions')
