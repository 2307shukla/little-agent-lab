"""Migrations must build exactly the schema the models describe, and adopt older databases."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app import migrations, models  # noqa: F401
from app.database import Base


def fresh_engine(tmp_path, name):
    return create_engine(f"sqlite:///{(tmp_path / name).as_posix()}")


def test_migrations_match_the_models(tmp_path):
    engine = fresh_engine(tmp_path, "new.db")
    migrations.migrate(engine)
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}), Base.metadata)
    assert diff == [], f"models and migrations differ; add a migration: {diff}"


def test_new_database_is_created_and_versioned(tmp_path):
    engine = fresh_engine(tmp_path, "new.db")
    message = migrations.migrate(engine)
    assert "0001" in message and "adopted" not in message
    assert {"documents", "datasets", "chat_sessions", "alembic_version"} <= set(inspect(engine).get_table_names())


def test_existing_database_is_adopted_without_losing_data(tmp_path):
    engine = fresh_engine(tmp_path, "old.db")
    Base.metadata.create_all(engine)  # how databases were created before migrations
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO documents (id, filename, object_key, status, created_at) "
                                "VALUES (1, 'kept.pdf', 'k.pdf', 'completed', '2026-01-01')"))
    message = migrations.migrate(engine)
    assert "adopted" in message
    with engine.connect() as connection:
        assert connection.execute(text("SELECT filename FROM documents")).scalar() == "kept.pdf"
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0001"
    # Running again (next startup) is a no-op.
    assert "adopted" not in migrations.migrate(engine)
