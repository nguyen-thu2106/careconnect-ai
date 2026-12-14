"""Upgrade/backfill/guarded rollback acceptance in one UUID-owned test schema only."""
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
    schema='__cc_m634_'+uuid4().hex;checks=[]
    with engine.connect() as db:
        db.execute(CreateSchema(schema));db.commit()
        previous=engine.dialect.default_schema_name
        try:
            db.exec_driver_sql(f'SET search_path TO "{schema}"');db.commit()
            engine.dialect.default_schema_name=schema
            config=Config(str(root/'backend/alembic.ini'));config.attributes['connection']=db
            command.upgrade(config,'0004_m53');db.commit()
            key=uuid4();ids=[uuid4(),uuid4()]
            db.execute(text("INSERT INTO conversations (conversation_id,session_token_hash,session_expires_at,creation_key_hash,status) VALUES (:id,:hash,now()+interval '1 hour','migration','WAITING_FOR_AGENT')"),dict(id=key,hash='a'*64))
            for handoff in ids:db.execute(text("INSERT INTO handoff_requests (handoff_id,conversation_id,reason,summary) VALUES (:id,:conv,'legacy','Preserve this summary')"),dict(id=handoff,conv=key))
            db.commit();command.upgrade(config,'head');db.commit()
            rows=db.execute(text('SELECT handoff_id,status,summary FROM handoff_requests')).all()
            assert {r.handoff_id for r in rows}==set(ids) and all(r.summary=='Preserve this summary' for r in rows)
            assert sorted(r.status for r in rows)==['cancelled','pending'];checks.append('upgrade_preserves_legacy_records_and_deduplicates_active_only')
            assert set(inspect(db).get_table_names())==set(Base.metadata.tables)|{'alembic_version'}
            command.check(config);db.commit();checks.append('alembic_metadata_matches_models')
            try:command.downgrade(config,'0004_m53')
            except RuntimeError:db.rollback()
            else:raise AssertionError('Populated downgrade must be guarded')
            checks.append('populated_downgrade_guard')
            db.execute(text('DELETE FROM handoff_requests'));db.commit()
            command.downgrade(config,'0004_m53');db.commit()
            assert db.scalar(text('SELECT count(*) FROM conversations'))==1;db.commit()
            command.upgrade(config,'head');db.commit();command.check(config);db.commit()
            checks.append('empty_new_features_downgrade_and_reupgrade_preserve_conversation')
        finally:
            db.rollback();engine.dialect.default_schema_name=previous
            db.exec_driver_sql('SET search_path TO public');db.execute(DropSchema(schema,cascade=True));db.commit()
    report=dict(stage='M6.3-M6.4',status='passed',checks=checks,test_schema_cleaned=True)
    (root/'reports/employee_handoff_m6.3_m6.4/migrations.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
