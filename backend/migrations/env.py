from logging.config import fileConfig

from alembic import context

from app.db.models import Base
from app.db.session import database_engine

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)

connection = config.attributes.get('connection')
if context.is_offline_mode():
    context.configure(dialect_name='postgresql', target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
elif connection is not None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with database_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
