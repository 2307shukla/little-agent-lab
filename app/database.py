import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+pg8000://lab:lab-local-only@localhost:5432/little_agent_lab")


def normalise_url(url: str) -> tuple[str, dict]:
    """Accept hosted Postgres URLs as given by Neon/Render (postgresql://...?sslmode=require):
    use the pg8000 driver and turn libpq-only options into pg8000's TLS setting."""
    parts = urlsplit(url)
    if not parts.scheme.startswith("postgres"):
        return url, {}  # e.g. SQLite in tests: leave untouched
    if parts.scheme in {"postgres", "postgresql"}:
        parts = parts._replace(scheme="postgresql+pg8000")
    query = dict(parse_qsl(parts.query))
    needs_tls = query.pop("sslmode", "") in {"require", "verify-ca", "verify-full"}
    query.pop("channel_binding", None)
    connect_args = {"ssl_context": True} if needs_tls else {}
    return urlunsplit(parts._replace(query=urlencode(query))), connect_args


_url, _connect_args = normalise_url(DATABASE_URL)
engine = create_engine(_url, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

class Base(DeclarativeBase):
    pass
