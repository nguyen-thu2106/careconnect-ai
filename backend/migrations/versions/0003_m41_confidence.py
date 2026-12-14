"""M4.1 auditable confidence, preserving unknown/not-applicable as NULL, not invented scores."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision='0003_m41'
down_revision='0002_m218'
branch_labels=None
depends_on=None
FIELDS=('relevance','coverage','grounding','reliability','freshness','overall')

def upgrade():
    for name in FIELDS:op.alter_column('confidence_scores',name,existing_type=sa.Float(),nullable=True)
    op.add_column('confidence_scores',sa.Column('status',sa.String(20),nullable=False,server_default='assessed'))
    op.add_column('confidence_scores',sa.Column('policy_version',sa.String(80),nullable=False,server_default='legacy-unversioned'))
    op.add_column('confidence_scores',sa.Column('details',postgresql.JSONB(),nullable=False,server_default=sa.text("'{}'::jsonb")))
    op.create_check_constraint('status','confidence_scores',"status IN ('assessed','unknown','not_applicable')")
    op.create_check_constraint('assessment_shape','confidence_scores',"(status = 'assessed' AND relevance IS NOT NULL AND coverage IS NOT NULL AND grounding IS NOT NULL AND reliability IS NOT NULL AND freshness IS NOT NULL AND overall IS NOT NULL) OR (status = 'unknown' AND overall IS NULL) OR (status = 'not_applicable' AND relevance IS NULL AND coverage IS NULL AND grounding IS NULL AND reliability IS NULL AND freshness IS NULL AND overall IS NULL)")

def downgrade():
    # Never erase honest unknown assessments or replace them with fictional scores on downgrade.
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM confidence_scores WHERE '+' OR '.join(n+' IS NULL' for n in FIELDS))):
        raise RuntimeError('Cannot downgrade while unknown/not-applicable assessments exist; preserve/export them first.')
    op.drop_constraint('assessment_shape','confidence_scores',type_='check')
    op.drop_constraint('status','confidence_scores',type_='check')
    for name in ('details','policy_version','status'):op.drop_column('confidence_scores',name)
    for name in FIELDS:op.alter_column('confidence_scores',name,existing_type=sa.Float(),nullable=False)
