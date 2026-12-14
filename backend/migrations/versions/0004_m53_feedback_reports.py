"""M5.3 scoped feedback drafts, structured report and revision; preserves existing cases."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg
revision='0004_m53'
down_revision='0003_m41'
branch_labels=None
depends_on=None
def upgrade():
 op.add_column('feedback_cases',sa.Column('draft_id',sa.Uuid(),nullable=True))
 op.add_column('feedback_cases',sa.Column('categories',pg.JSONB(),nullable=False,server_default=sa.text("'[]'::jsonb")))
 op.add_column('feedback_cases',sa.Column('report',pg.JSONB(),nullable=False,server_default=sa.text("'{}'::jsonb")))
 op.add_column('feedback_cases',sa.Column('revision',sa.Integer(),nullable=False,server_default='1'))
 op.add_column('feedback_cases',sa.Column('report_sha256',sa.String(64),nullable=True))
 op.add_column('feedback_cases',sa.Column('last_run_id',sa.Uuid(),nullable=True))
 op.add_column('feedback_cases',sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
 op.create_foreign_key('fk_feedback_cases_last_run_id_rag_runs','feedback_cases','rag_runs',['last_run_id'],['run_id'],ondelete='SET NULL')
 op.create_unique_constraint('uq_feedback_cases_conversation_id_draft_id','feedback_cases',['conversation_id','draft_id'])
 op.create_check_constraint('revision','feedback_cases','revision >= 1')
 op.execute("UPDATE feedback_cases SET categories=jsonb_build_array(category) WHERE categories='[]'::jsonb")
def downgrade():
 if op.get_bind().scalar(sa.text('SELECT count(*) FROM feedback_cases WHERE draft_id IS NOT NULL')):raise RuntimeError('Export/preserve M5.3 cases before downgrading; do not discard reports.')
 op.drop_constraint('revision','feedback_cases',type_='check')
 op.drop_constraint('uq_feedback_cases_conversation_id_draft_id','feedback_cases',type_='unique')
 op.drop_constraint('fk_feedback_cases_last_run_id_rag_runs','feedback_cases',type_='foreignkey')
 for name in ['updated_at','last_run_id','report_sha256','revision','report','categories','draft_id']:op.drop_column('feedback_cases',name)
