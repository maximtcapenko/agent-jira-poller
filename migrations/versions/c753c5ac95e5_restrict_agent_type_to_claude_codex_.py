"""restrict agent_type to claude codex gemini

Revision ID: c753c5ac95e5
Revises: 28d5c2041371
Create Date: 2026-11-28 22:49:40.424061

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c753c5ac95e5'
down_revision: Union[str, Sequence[str], None] = '28d5c2041371'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE tickets SET agent_type = 'claude' WHERE agent_type NOT IN ('claude', 'codex', 'gemini')")
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('ck_agent_type', type_='check')
        batch_op.create_check_constraint('ck_agent_type', "agent_type IN ('claude', 'codex', 'gemini')")


def downgrade() -> None:
    with op.batch_alter_table('tickets') as batch_op:
        batch_op.drop_constraint('ck_agent_type', type_='check')
        batch_op.create_check_constraint(
            'ck_agent_type', "agent_type IN ('claude', 'codex', 'openai', 'gemini', 'other')"
        )
