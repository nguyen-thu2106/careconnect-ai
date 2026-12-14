import warnings
from contextlib import closing
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from qdrant_client import QdrantClient, models
from sqlalchemy import inspect, text

from app.config import ENV_FILE, environment_value
from app.db.models import Base
from app.db.session import database_engine


def qdrant_client():
    # These development services are bound to loopback. Do not send a key over non-local HTTP.
    from urllib.parse import urlsplit
    url = environment_value('QDRANT_URL', 'http://127.0.0.1:6333')
    parsed = urlsplit(url)
    if parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in {'127.0.0.1', 'localhost', '::1'}):
        raise ValueError('QDRANT_URL must use HTTPS outside loopback.')
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', message='Api key is used with an insecure connection.')
        return QdrantClient(url=url, api_key=environment_value('QDRANT_API_KEY') or None, timeout=3)


def check_databases(smoke=False):
    engine = database_engine()
    with engine.connect() as connection:
        connection.execute(text('SELECT 1'))
        missing = set(Base.metadata.tables)-set(inspect(connection).get_table_names())
        revision = connection.scalar(text('SELECT version_num FROM alembic_version'))
        config = Config(str(ENV_FILE.parent/'backend/alembic.ini'))
        expected = ScriptDirectory.from_config(config).get_current_head()
        if missing or revision != expected:
            raise RuntimeError('PostgreSQL schema is not at the expected migration head.')
    with closing(qdrant_client()) as client:
        collections = client.get_collections()
        if smoke:
            name = '__careconnect_probe_'+uuid4().hex
            created = False
            try:
                client.create_collection(name, vectors_config=models.VectorParams(size=3, distance=models.Distance.COSINE))
                created = True
                client.upsert(name, points=[models.PointStruct(id=1, vector=[1., 0., 0.], payload={'probe': True})], wait=True)
                result = client.query_points(name, query=[1., 0., 0.], limit=1)
                if not result.points or result.points[0].id != 1:
                    raise RuntimeError('Qdrant vector roundtrip failed.')
            finally:
                if created:
                    client.delete_collection(name)
    return {'status': 'ok', 'postgresql': {'status': 'ok', 'revision': revision, 'tables': len(Base.metadata.tables)},
            'qdrant': {'status': 'ok', 'collections': len(collections.collections), 'vector_smoke_test': smoke}}
