"""usuarios ativos e autoria

Revision ID: b7c41e92a5d3
Revises: 8ea7f813a18e
Create Date: 2026-12-03 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7c41e92a5d3'
down_revision = '8ea7f813a18e'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.add_column(sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()))

    with op.batch_alter_table('sale', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_sale_user', 'user', ['user_id'], ['id'])

    with op.batch_alter_table('withdrawal', schema=None) as batch_op:
        batch_op.add_column(sa.Column('user_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key('fk_withdrawal_user', 'user', ['user_id'], ['id'])


def downgrade():
    with op.batch_alter_table('withdrawal', schema=None) as batch_op:
        batch_op.drop_constraint('fk_withdrawal_user', type_='foreignkey')
        batch_op.drop_column('user_id')

    with op.batch_alter_table('sale', schema=None) as batch_op:
        batch_op.drop_constraint('fk_sale_user', type_='foreignkey')
        batch_op.drop_column('user_id')

    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.drop_column('active')