from dataclasses import dataclass
from sqlalchemy import select,func
from app.db.models import KnowledgeIngestionState,KnowledgeIngestionRun
from app.ingestion.indexing import OWNER
from app.rag.retrieval import RagError


@dataclass
class Catalog:
    job_id: str
    branches: dict
    services: dict
    promotions: dict


def load_catalog(engine):
    with engine.connect() as connection:
        state=connection.execute(select(KnowledgeIngestionState.__table__).where(KnowledgeIngestionState.owner==OWNER)).mappings().first()
        updating=connection.scalar(select(func.count()).select_from(KnowledgeIngestionRun).where(
            KnowledgeIngestionRun.owner==OWNER,KnowledgeIngestionRun.phase!='completed'))
    if state is None or updating: raise RagError('knowledge_updating','Knowledge Base chưa sẵn sàng hoặc đang cập nhật.')
    tables={name:{} for name in ('branches','services','promotions')}
    for item in state['snapshot']['bundle']['structured_records']:
        if item['table'] in tables:
            row=item['row']
            if item['table']=='services' and not row['active']: continue
            tables[item['table']][item['record_id']]=row
    return Catalog(state['active_job_id'],**tables)
