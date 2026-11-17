"""Apply database migrations (Alembic) at API startup.

- New database: run every migration from the baseline.
- Database created before migrations existed (tables present, no alembic_version): apply
  the old ad-hoc ALTER TABLEs so it matches the baseline exactly, then mark it as being at
  the baseline ("stamp") without recreating anything, so no data is touched.
- Up-to-date database: nothing to do.

Only the API runs this; the worker starts against whatever schema the API has prepared.
"""

import os

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

from .database import engine as default_engine

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = "0001"

# What add_missing_columns() used to do on every start, before migrations existed.
LEGACY_POSTGRES_FIXES = (
    "ALTER TABLE documents ADD COLUMN IF NOT EXISTS processing_started_at TIMESTAMPTZ",
    "ALTER TABLE chat_sessions ALTER COLUMN document_id DROP NOT NULL",
    "ALTER TABLE chat_sessions ADD COLUMN IF NOT EXISTS document_ids TEXT",
)


def alembic_config(connection: Connection) -> Config:
    config = Config(os.path.join(ROOT, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    config.attributes["connection"] = connection
    return config


def migrate(engine: Engine | None = None) -> str:
    """Bring the database to the latest migration. Returns what happened, for the log."""
    engine = engine or default_engine
    with engine.begin() as connection:
        tables = set(inspect(connection).get_table_names())
        config = alembic_config(connection)
        adopted = False
        if "alembic_version" not in tables and "documents" in tables:
            if connection.dialect.name == "postgresql":
                for statement in LEGACY_POSTGRES_FIXES:
                    connection.execute(text(statement))
            command.stamp(config, BASELINE)
            adopted = True
        command.upgrade(config, "head")
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
    message = f"Database schema at migration {version}" + (" (existing database adopted at baseline)" if adopted else "")
    print(message)
    return message
