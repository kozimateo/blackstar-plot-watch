from contextlib import contextmanager

from sqlalchemy import JSON, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from core import config

JSONType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


_engines = {}


def get_engine(url=None):
    url = url or config.DATABASE_URL
    if url not in _engines:
        if url.startswith("sqlite"):
            config.ensure_dirs()
            eng = create_engine(url, connect_args={"check_same_thread": False})

            @event.listens_for(eng, "connect")
            def _fk(dbapi_conn, _):
                dbapi_conn.execute("PRAGMA foreign_keys=ON")
        else:
            eng = create_engine(url, pool_pre_ping=True)
        _engines[url] = eng
    return _engines[url]


def make_session(url=None):
    return sessionmaker(bind=get_engine(url), expire_on_commit=False)()


@contextmanager
def session_scope(url=None):
    s = make_session(url)
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def init_db(url=None):
    """Create all tables directly (tests / SQLite). Production uses Alembic migrations."""
    import core.models  # noqa: F401  (registers tables)
    Base.metadata.create_all(get_engine(url))
