"""add agent_type to tickets

Revision ID: 28d5c2041371
Revises: e59de3d3b2ca
Create Date: 2026-11-28 22:47:31.922451

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '28d5c2041371'
down_revision: Union[str, Sequence[str], None] = 'e59de3d3b2ca'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.add_column(sa.Column('agent_type', sa.String(), nullable=False, server_default='other'))
        batch_op.create_check_constraint(
            'ck_agent_type', "agent_type IN ('claude', 'codex', 'openai', 'gemini', 'other')"
        )


def downgrade() -> None:
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('ck_agent_type', type_='check')
        batch_op.drop_column('agent_type')
