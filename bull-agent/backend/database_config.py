"""
Database connection and session management for Bull Agent
"""

import os
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker, Session as SQLSession
from sqlalchemy.pool import QueuePool, NullPool
from contextlib import contextmanager
import logging

logger = logging.getLogger(__name__)

# Get database URL from environment
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://bull:bull_password@localhost:5432/bull_agent"
)

# Connection pool settings
POOL_SIZE = int(os.getenv("DATABASE_POOL_SIZE", "20"))
MAX_OVERFLOW = int(os.getenv("DATABASE_MAX_OVERFLOW", "0"))
POOL_RECYCLE = int(os.getenv("DATABASE_POOL_RECYCLE", "3600"))  # Recycle connections every hour

# Create engine with connection pooling
engine = create_engine(
    DATABASE_URL,
    poolclass=QueuePool,
    pool_size=POOL_SIZE,
    max_overflow=MAX_OVERFLOW,
    pool_recycle=POOL_RECYCLE,
    pool_pre_ping=True,  # Verify connection before using
    echo=os.getenv("SQL_ECHO", "false").lower() == "true",
    connect_args={
        "connect_timeout": 10,
        "options": "-c statement_timeout=30000",  # 30 second timeout
    },
)

# Create session factory
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False,
)


# Event listeners for connection management
@event.listens_for(engine, "connect")
def receive_connect(dbapi_conn, connection_record):
    """Set connection options on connect"""
    if hasattr(dbapi_conn, "set_isolation_level"):
        dbapi_conn.set_isolation_level(0)  # autocommit off
    cursor = dbapi_conn.cursor()
    cursor.execute("SET SESSION search_path=public")
    cursor.close()


@event.listens_for(engine, "engine_disposed")
def receive_engine_disposed(engine):
    """Log when engine is disposed"""
    logger.info("Database engine disposed")


def get_db() -> SQLSession:
    """Get database session dependency for FastAPI"""
    db = SessionLocal()
    try:
        yield db
    except Exception as e:
        logger.error(f"Database session error: {e}")
        db.rollback()
        raise
    finally:
        db.close()


@contextmanager
def get_db_context():
    """Context manager for database sessions outside of FastAPI routes"""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception as e:
        logger.error(f"Database context error: {e}")
        db.rollback()
        raise
    finally:
        db.close()


def init_db():
    """Initialize database schema"""
    from models import Base
    logger.info("Initializing database schema...")
    Base.metadata.create_all(bind=engine)
    logger.info("Database initialized successfully")


def health_check():
    """Check database connection health"""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok", "database": "connected"}
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return {"status": "error", "database": "disconnected", "error": str(e)}


def close_db():
    """Close all database connections"""
    logger.info("Closing database connections...")
    engine.dispose()
    logger.info("Database connections closed")
