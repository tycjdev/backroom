from alembic import context
from sqlalchemy import create_engine, pool

import backroom.models  # noqa: F401  (registers every table)
from backroom.config import get_settings
from backroom.db import Base

config = context.config
target_metadata = Base.metadata


def run() -> None:
    url = config.attributes.get("url") or get_settings().database_url
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
