from alembic import context

from app.core.config import Settings
from app.db.session import Base, make_engine
import app.models  # register declarative metadata

config = context.config
settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
url = config.attributes.get("database_url", settings.database_url)

if context.is_offline_mode():
    context.configure(url=url, target_metadata=Base.metadata, literal_binds=True, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(url)
    try:
        with engine.connect() as connection:
            # sqlite3's legacy mode does not begin transactions for DDL. An
            # explicit BEGIN keeps schema/data/revision changes atomic.
            connection.exec_driver_sql("BEGIN")
            context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True, compare_type=True, transactional_ddl=True)
            with context.begin_transaction():
                context.run_migrations()
            connection.commit()
    finally:
        engine.dispose()
