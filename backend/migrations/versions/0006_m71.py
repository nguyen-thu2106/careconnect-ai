"""M7.1 audited knowledge lifecycle and recoverable publication queue."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
revision='0006_m71'
down_revision='0005_m634'
branch_labels=None
depends_on=None

def upgrade():
    op.add_column('employees',sa.Column('role',sa.String(16),nullable=False,server_default='employee'))
    op.create_check_constraint('role','employees',"role IN ('employee','admin')")
    op.alter_column('knowledge_gaps','gap_type',existing_type=sa.String(40),nullable=True)
    op.add_column('knowledge_gaps',sa.Column('details',JSONB(),nullable=False,server_default=sa.text("'{}'::jsonb")))
    op.add_column('knowledge_gaps',sa.Column('revision',sa.Integer(),nullable=False,server_default='1'))
    for column in [sa.Column('revision',sa.Integer(),nullable=False,server_default='1'),sa.Column('details',JSONB(),nullable=False,server_default=sa.text("'{}'::jsonb")),sa.Column('submitted_by',sa.Uuid()),sa.Column('reviewed_by',sa.Uuid())]:op.add_column('knowledge_candidates',column)
    for name in ['submitted_by','reviewed_by']:op.create_foreign_key('fk_knowledge_candidates_'+name+'_employees','knowledge_candidates','employees',[name],['employee_id'],ondelete='SET NULL')
    op.create_table('verified_resolutions',sa.Column('resolution_id',sa.Uuid(),primary_key=True),
        sa.Column('conversation_id',sa.Uuid(),sa.ForeignKey('conversations.conversation_id',ondelete='CASCADE'),nullable=False,unique=True),
        sa.Column('employee_id',sa.Uuid(),sa.ForeignKey('employees.employee_id'),nullable=False),
        sa.Column('revision',sa.Integer(),nullable=False,server_default='1'),sa.Column('content',sa.Text(),nullable=False),sa.Column('evidence',sa.Text(),nullable=False),
        sa.Column('verified',sa.Boolean(),nullable=False,server_default=sa.text('false')),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_table('knowledge_audits',sa.Column('audit_id',sa.Uuid(),primary_key=True),sa.Column('actor_id',sa.Uuid(),sa.ForeignKey('employees.employee_id',ondelete='SET NULL')),
        sa.Column('entity_id',sa.Uuid(),nullable=False),sa.Column('action',sa.String(40),nullable=False),sa.Column('details',JSONB(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index('ix_knowledge_audits_entity_id','knowledge_audits',['entity_id'])
    op.create_table('knowledge_publications',sa.Column('publication_id',sa.Uuid(),primary_key=True),
        sa.Column('candidate_id',sa.Uuid(),sa.ForeignKey('knowledge_candidates.candidate_id'),nullable=False),sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('status',sa.String(16),nullable=False,server_default='queued'),sa.Column('gate_active',sa.Boolean(),nullable=False,server_default=sa.text('false')),
        sa.Column('payload',JSONB(),nullable=False),sa.Column('progress',JSONB(),nullable=False,server_default=sa.text("'{}'::jsonb")),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.UniqueConstraint('candidate_id','revision'),sa.CheckConstraint("status IN ('queued','running','failed','completed')",name='status'))
    op.create_index('ix_knowledge_publications_status','knowledge_publications',['status'])
    op.create_index('uq_knowledge_publication_gate','knowledge_publications',['gate_active'],unique=True,postgresql_where=sa.text('gate_active = true'))

def downgrade():
    if any(op.get_bind().scalar(sa.text('SELECT count(*) FROM '+table)) for table in ['knowledge_audits','knowledge_publications','verified_resolutions']):raise RuntimeError('Preserve M7.1 data before downgrade.')
    for table in ['knowledge_publications','knowledge_audits','verified_resolutions']:op.drop_table(table)
    for name in ['submitted_by','reviewed_by']:op.drop_constraint('fk_knowledge_candidates_'+name+'_employees','knowledge_candidates',type_='foreignkey')
    for name in ['revision','details','submitted_by','reviewed_by']:op.drop_column('knowledge_candidates',name)
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM knowledge_gaps WHERE gap_type IS NULL')):raise RuntimeError('Preserve unclassified gaps before downgrade.')
    op.alter_column('knowledge_gaps','gap_type',existing_type=sa.String(40),nullable=False)
    for name in ['details','revision']:op.drop_column('knowledge_gaps',name)
    op.drop_constraint('role','employees',type_='check');op.drop_column('employees','role')
