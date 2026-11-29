"""add ticket changelog and active flag

Revision ID: de99516ac45b
Revises: 380aaa45c811
Create Date: 2026-11-29 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'de99516ac45b'
down_revision: Union[str, Sequence[str], None] = '380aaa45c811'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.add_column(sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()))

    op.create_table(
        'ticket_changelog',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('ticket_id', sa.Integer(), nullable=False),
        sa.Column('field', sa.String(), nullable=False),
        sa.Column('change_type', sa.String(), nullable=False),
        sa.Column('external_id', sa.String(), nullable=True),
        sa.Column('old_value', sa.String(), nullable=True),
        sa.Column('new_value', sa.String(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['ticket_id'], ['tickets.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint("field IN ('title', 'description', 'status', 'comment')", name='ck_changelog_field'),
        sa.CheckConstraint("change_type IN ('created', 'updated', 'deleted')", name='ck_changelog_change_type'),
    )
    op.create_index(op.f('ix_ticket_changelog_ticket_id'), 'ticket_changelog', ['ticket_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_ticket_changelog_ticket_id'), table_name='ticket_changelog')
    op.drop_table('ticket_changelog')
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_column('active')
