from pathlib import Path
import sys,json
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import text,inspect
from sqlalchemy.schema import CreateSchema,DropSchema
from alembic import command
from alembic.config import Config
from app.db.session import database_engine
from app.config import environment_value
from app.db.models import Base

def main():
    root=Path(__file__).resolve().parents[1];engine=database_engine(environment_value('TEST_DATABASE_URL'))
    if engine.url.database!='careconnect_test':raise RuntimeError('Dedicated test database required.')
    schema='__cc_m71_'+uuid4().hex;checks=[]
    with engine.connect() as db:
        db.execute(CreateSchema(schema));db.commit();old=engine.dialect.default_schema_name
        try:
            db.exec_driver_sql(f'SET search_path TO "{schema}"');db.commit();engine.dialect.default_schema_name=schema
            config=Config(str(root/'backend/alembic.ini'));config.attributes['connection']=db
            command.upgrade(config,'0005_m634');db.commit()
            employee=uuid4();gap=uuid4();candidate=uuid4()
            db.execute(text("INSERT INTO employees (employee_id,full_name,email,password_hash) VALUES (:id,'Legacy staff','legacy@example.invalid','legacy-hash-preserved')"),dict(id=employee))
            db.execute(text("INSERT INTO knowledge_gaps (gap_id,question,gap_type) VALUES (:id,'Legacy question','MISSING_KNOWLEDGE')"),dict(id=gap))
            db.execute(text("INSERT INTO knowledge_candidates (candidate_id,gap_id,proposed_content) VALUES (:id,:gap,'Legacy proposed content')"),dict(id=candidate,gap=gap));db.commit()
            command.upgrade(config,'head');db.commit();command.check(config);db.commit()
            assert db.scalar(text('SELECT role FROM employees'))=='employee'
            assert db.scalar(text('SELECT password_hash FROM employees'))=='legacy-hash-preserved'
            assert db.scalar(text('SELECT proposed_content FROM knowledge_candidates'))=='Legacy proposed content'
            assert set(inspect(db).get_table_names())==set(Base.metadata.tables)|{'alembic_version'}
            checks+=['upgrade_preserves_existing_employees_and_legacy_gaps','metadata_matches_migration']
            db.execute(text("INSERT INTO knowledge_audits (audit_id,entity_id,action,details) VALUES (:id,:entity,'fixture','{}'::jsonb)"),dict(id=uuid4(),entity=gap));db.commit()
            try:command.downgrade(config,'0005_m634')
            except RuntimeError:db.rollback()
            else:raise AssertionError('Populated downgrade must be guarded')
            checks.append('populated_downgrade_guard')
            db.execute(text('DELETE FROM knowledge_audits'));db.commit();command.downgrade(config,'0005_m634');db.commit()
            command.upgrade(config,'head');db.commit();command.check(config);db.commit();checks.append('empty_feature_downgrade_and_reupgrade')
        finally:
            db.rollback();engine.dialect.default_schema_name=old;db.exec_driver_sql('SET search_path TO public');db.execute(DropSchema(schema,cascade=True));db.commit()
    report=dict(status='passed',checks=checks,test_schema_cleaned=True)
    (root/'reports/knowledge_management_m7.1/migrations.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(json.dumps(report))

if __name__=='__main__':main()
