"""Apply the approved additive migration; compare every previous row using original columns."""
from pathlib import Path
import sys,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from sqlalchemy import inspect,text
from alembic import command
from alembic.config import Config
from app.db.session import database_engine

def rows_digest(db,table,columns):
    names=','.join('"'+name+'"' for name in columns)
    rows=[json.dumps(list(row),default=str,ensure_ascii=False,separators=(',',':')) for row in db.execute(text(f'SELECT {names} FROM "{table}"'))]
    return dict(rows=len(rows),sha256=hashlib.sha256('\n'.join(sorted(rows)).encode()).hexdigest())

def main():
    root=Path(__file__).resolve().parents[1];engine=database_engine();folder=root/'reports/knowledge_management_m7.1'
    if engine.url.database!='careconnect':raise RuntimeError('Expected native CareConnect database.')
    with engine.connect() as db:
        revision=db.scalar(text('SELECT version_num FROM alembic_version'))
        if revision!='0005_m634':raise RuntimeError('Expected pre-M6.3 migration; do not overwrite existing migration evidence.')
        inspector=inspect(db);columns={table:[c['name'] for c in inspector.get_columns(table)] for table in inspector.get_table_names() if table!='alembic_version'}
        before={table:rows_digest(db,table,names) for table,names in columns.items()};db.commit()
        config=Config(str(root/'backend/alembic.ini'));config.attributes['connection']=db
        command.upgrade(config,'head');db.commit();command.check(config);db.commit()
        after={table:rows_digest(db,table,names) for table,names in columns.items()}
        assert before==after,'Original data changed during migration; investigate before continuing.'
        report=dict(status='passed',before_revision=revision,revision=db.scalar(text('SELECT version_num FROM alembic_version')),
                    original_columns_preserved=True,business_tables=len(inspect(db).get_table_names())-1,before=before,after=after)
    (folder/'native_migration.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in {'before','after'}},indent=2))

if __name__=='__main__':main()
