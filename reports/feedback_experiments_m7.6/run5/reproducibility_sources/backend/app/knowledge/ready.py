from sqlalchemy import select
from app.db.models import KnowledgePublication
from app.rag.retrieval import RagError

def assert_ready(connection):
    if connection.scalar(select(KnowledgePublication.publication_id).where(KnowledgePublication.gate_active.is_(True)).limit(1)):
        raise RagError('knowledge_updating','Knowledge Base đang đồng bộ phiên bản mới; có thể yêu cầu nhân viên hỗ trợ.')
