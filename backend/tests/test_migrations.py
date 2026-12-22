"""Every migration runs down and back up cleanly, and the models match the schema they build."""

import os

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from backroom.config import get_settings
from backroom.db import Base

HERE = os.path.dirname(os.path.dirname(__file__))


def test_migrations_round_trip():
    url = make_url(get_settings().database_url)
    scratch = url.set(database=f"{url.database}_migrations")
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'drop database if exists "{scratch.database}"'))
        conn.execute(text(f'create database "{scratch.database}"'))
    try:
        cfg = Config(os.path.join(HERE, "alembic.ini"))
        cfg.attributes["url"] = scratch.render_as_string(hide_password=False)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        engine = create_engine(scratch)
        with engine.connect() as conn:
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
        engine.dispose()
        assert diff == [], f"models and migrations disagree: {diff}"
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'drop database if exists "{scratch.database}" with (force)'))
        admin.dispose()
