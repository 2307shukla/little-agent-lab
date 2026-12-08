"""Migrations must build exactly the schema the models describe, and adopt older databases."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app import migrations, models  # noqa: F401
from app.database import Base

HEAD = "0011"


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
    assert HEAD in message and "adopted" not in message
    assert {"documents", "datasets", "chat_sessions", "alembic_version"} <= set(inspect(engine).get_table_names())


def test_existing_database_is_adopted_without_losing_data(tmp_path):
    engine = fresh_engine(tmp_path, "old.db")
    Base.metadata.create_all(engine)  # how databases were created before migrations
    with engine.begin() as connection:
        # Columns added by later migrations did not exist back then.
        connection.execute(text("ALTER TABLE chat_sessions DROP COLUMN mode"))
        connection.execute(text("ALTER TABLE chat_sessions DROP COLUMN model"))
        connection.execute(text("ALTER TABLE chat_messages DROP COLUMN images_json"))
        connection.execute(text("ALTER TABLE chat_messages DROP COLUMN feedback"))
        connection.execute(text("DROP TABLE app_settings"))
        connection.execute(text("DROP TABLE memories"))
        connection.execute(text("DROP TABLE projects"))
        connection.execute(text("DROP TABLE prompts"))
        connection.execute(text("ALTER TABLE chat_sessions DROP COLUMN pinned"))
        connection.execute(text("ALTER TABLE chat_sessions DROP COLUMN code_mode"))
        connection.execute(text("DROP INDEX ix_chat_sessions_project_id"))
        connection.execute(text("ALTER TABLE chat_sessions DROP COLUMN project_id"))
        connection.execute(text("DROP INDEX ix_datasets_sha256"))
        connection.execute(text("ALTER TABLE datasets DROP COLUMN sha256"))
        connection.execute(text("DROP TABLE document_collection_members"))
        connection.execute(text("DROP TABLE document_tag_members"))
        connection.execute(text("DROP TABLE document_collections"))
        connection.execute(text("DROP TABLE document_tags"))
        for table in ("platform_items", "agent_schedules", "agent_versions", "agent_runs", "workflows", "api_keys", "agents"):
            connection.execute(text(f"DROP TABLE {table}"))
        connection.execute(text("INSERT INTO documents (id, filename, object_key, status, created_at) "
                                "VALUES (1, 'kept.pdf', 'k.pdf', 'completed', '2026-01-01')"))
    message = migrations.migrate(engine)
    assert "adopted" in message
    with engine.connect() as connection:
        assert connection.execute(text("SELECT filename FROM documents")).scalar() == "kept.pdf"
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == HEAD
        # Later migrations ran after adoption: existing chats are document chats.
        assert "mode" in {c["name"] for c in inspect(connection).get_columns("chat_sessions")}
    # Running again (next startup) is a no-op.
    assert "adopted" not in migrations.migrate(engine)
