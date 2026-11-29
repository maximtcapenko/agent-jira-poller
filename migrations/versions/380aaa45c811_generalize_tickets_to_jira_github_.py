"""generalize tickets to jira/github/gitlab

Revision ID: 380aaa45c811
Revises: 2e20a70cfe82
Create Date: 2026-11-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '380aaa45c811'
down_revision: Union[str, Sequence[str], None] = '2e20a70cfe82'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('uq_session_ticket', type_='unique')
        batch_op.drop_index('ix_tickets_jira_key')
        batch_op.add_column(sa.Column('type', sa.String(), nullable=False, server_default='jira'))
        batch_op.create_check_constraint('ck_ticket_type', "type IN ('jira', 'github', 'gitlab')")
        batch_op.alter_column('jira_url', new_column_name='ticket_url')
        batch_op.drop_column('jira_key')
        batch_op.drop_column('repository_url')

    with op.batch_alter_table('tickets') as batch_op:
        batch_op.create_unique_constraint('uq_session_ticket', ['session_id', 'ticket_url'])


def downgrade() -> None:
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('uq_session_ticket', type_='unique')
        batch_op.add_column(sa.Column('repository_url', sa.String(), nullable=True))
        batch_op.add_column(sa.Column('jira_key', sa.String(), nullable=False, server_default=''))
        batch_op.alter_column('ticket_url', new_column_name='jira_url')
        batch_op.drop_constraint('ck_ticket_type', type_='check')
        batch_op.drop_column('type')

    with op.batch_alter_table('tickets') as batch_op:
        batch_op.create_index('ix_tickets_jira_key', ['jira_key'])
        batch_op.create_unique_constraint('uq_session_ticket', ['session_id', 'jira_key'])
