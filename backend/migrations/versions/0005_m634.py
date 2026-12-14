"""Employee authentication and durable handoff lifecycle; preserves previous records."""
from alembic import op
import sqlalchemy as sa
revision='0005_m634'
down_revision='0004_m53'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('employee_sessions',
        sa.Column('session_id',sa.Uuid(),primary_key=True),
        sa.Column('employee_id',sa.Uuid(),sa.ForeignKey('employees.employee_id',ondelete='CASCADE'),nullable=False),
        sa.Column('token_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('expires_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('revoked_at',sa.DateTime(timezone=True)),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    for column in ['employee_id','expires_at']:op.create_index('ix_employee_sessions_'+column,'employee_sessions',[column])
    op.create_table('employee_login_attempts',
        sa.Column('attempt_id',sa.Uuid(),primary_key=True),
        sa.Column('account_hash',sa.String(64),nullable=False),
        sa.Column('address_hash',sa.String(64),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    for column in ['account_hash','address_hash']:op.create_index('ix_employee_login_attempts_'+column,'employee_login_attempts',[column])
    op.add_column('handoff_requests',sa.Column('status',sa.String(16),nullable=False,server_default='pending'))
    op.add_column('handoff_requests',sa.Column('source_run_id',sa.Uuid()))
    op.add_column('handoff_requests',sa.Column('resolved_at',sa.DateTime(timezone=True)))
    op.create_foreign_key('fk_handoff_requests_source_run_id_rag_runs','handoff_requests','rag_runs',['source_run_id'],['run_id'],ondelete='SET NULL')
    # Legacy duplicates become historical records, without deleting their content.
    op.execute("""UPDATE handoff_requests h SET status=CASE WHEN c.status='RESOLVED' THEN 'resolved'
        WHEN c.status='HUMAN_HANDLING' AND h.accepted_at IS NOT NULL THEN 'accepted'
        WHEN c.status='WAITING_FOR_AGENT' THEN 'pending' ELSE 'cancelled' END
        FROM conversations c WHERE c.conversation_id=h.conversation_id""")
    op.execute("""WITH ranked AS (SELECT handoff_id,row_number() OVER
        (PARTITION BY conversation_id ORDER BY created_at DESC,handoff_id DESC) n
        FROM handoff_requests WHERE status IN ('pending','accepted'))
        UPDATE handoff_requests h SET status='cancelled' FROM ranked r WHERE h.handoff_id=r.handoff_id AND r.n>1""")
    op.create_check_constraint('status','handoff_requests',"status IN ('pending','accepted','resolved','cancelled')")
    op.create_index('ix_handoff_requests_status','handoff_requests',['status'])
    op.create_index('uq_handoff_requests_active_conversation','handoff_requests',['conversation_id'],unique=True,
                    postgresql_where=sa.text("status IN ('pending','accepted')"))

def downgrade():
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM employee_sessions')) or op.get_bind().scalar(sa.text('SELECT count(*) FROM handoff_requests')):
        raise RuntimeError('Preserve employee sessions and handoff records before downgrade.')
    op.drop_index('uq_handoff_requests_active_conversation',table_name='handoff_requests')
    op.drop_index('ix_handoff_requests_status',table_name='handoff_requests')
    op.drop_constraint('status','handoff_requests',type_='check')
    op.drop_constraint('fk_handoff_requests_source_run_id_rag_runs','handoff_requests',type_='foreignkey')
    for name in ['resolved_at','source_run_id','status']:op.drop_column('handoff_requests',name)
    op.drop_table('employee_login_attempts')
    op.drop_table('employee_sessions')
