from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.config import environment_value


@lru_cache(maxsize=4)
def database_engine(url: str | None = None):
    configured = url or environment_value('DATABASE_URL')
    if not configured or make_url(configured).drivername != 'postgresql+psycopg':
        raise ValueError('Configure DATABASE_URL using postgresql+psycopg in the root .env.')
    return create_engine(configured, pool_pre_ping=True, pool_size=5, max_overflow=5,
                         connect_args={'connect_timeout': 3}, hide_parameters=True)


def session_factory(url: str | None = None):
    return sessionmaker(database_engine(url), expire_on_commit=False)
