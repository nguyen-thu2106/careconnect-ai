"""Persistent corpus state and recoverable update journal, M2.1.08."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002_m218'
down_revision = '0001_m12'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('knowledge_ingestion_state',
        sa.Column('owner', sa.String(100), nullable=False),
        sa.Column('active_job_id', sa.String(64), nullable=False),
        sa.Column('snapshot', postgresql.JSONB(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('owner', name='pk_knowledge_ingestion_state'))
    op.create_table('knowledge_ingestion_runs',
        sa.Column('run_id', sa.String(64), nullable=False),
        sa.Column('owner', sa.String(100), nullable=False),
        sa.Column('target_job_id', sa.String(64), nullable=False),
        sa.Column('phase', sa.String(20), nullable=False),
        sa.Column('plan', postgresql.JSONB(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("phase IN ('prepared','sql_committed','completed')", name='ck_knowledge_ingestion_runs_phase'),
        sa.PrimaryKeyConstraint('run_id', name='pk_knowledge_ingestion_runs'))
    op.create_index('ix_knowledge_ingestion_runs_owner', 'knowledge_ingestion_runs', ['owner'])


def downgrade():
    op.drop_index('ix_knowledge_ingestion_runs_owner', table_name='knowledge_ingestion_runs')
    op.drop_table('knowledge_ingestion_runs')
    op.drop_table('knowledge_ingestion_state')
