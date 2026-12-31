from __future__ import annotations

import os
from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import ensure_dirs, get_settings


class Base(DeclarativeBase):
    pass


_engine = None
_SessionLocal = None


def _sqlite_pragmas(dbapi_conn, _connection_record):
    cursor = dbapi_conn.cursor()
    try:
        # WAL is the default; mounted/network filesystems (Docker Desktop bind mounts) can set
        # SQLITE_JOURNAL_MODE=DELETE to avoid WAL shared-memory mmap problems.
        mode = (os.environ.get("SQLITE_JOURNAL_MODE") or "WAL").strip().upper()
        if mode not in {"WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY", "OFF"}:
            mode = "WAL"
        cursor.execute(f"PRAGMA journal_mode={mode}")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        ensure_dirs(settings)
        url = f"sqlite:///{settings.db_path}"
        _engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
            future=True,
        )
        event.listen(_engine, "connect", _sqlite_pragmas)
        # Import models so metadata is populated before create_all.
        from app import models  # noqa: F401

        Base.metadata.create_all(_engine)
        _migrate_sqlite(_engine)
        try:
            from app.services import auth_service

            auth_service.migrate_account_schema(settings.db_path, settings)
        except Exception:
            # Account migration is retried by init_db(); never block engine startup here.
            pass
    return _engine


def _migrate_sqlite(engine) -> None:
    """Add columns introduced after the first release to existing local databases."""
    additions = {
        "video_words": {"en_def": "TEXT", "usage_pattern": "TEXT"},
        "wordbook_entries": {
            "en_def": "TEXT",
            "usage_pattern": "TEXT",
            "knowledge_type": "VARCHAR(20) NOT NULL DEFAULT 'word'",
            "classify_source": "VARCHAR(12) NOT NULL DEFAULT 'auto'",
        },
        "journey_sessions": {"levels": "JSON"},
        "users": {"prefs": "JSON"},
        "videos": {
            "is_shared": "BOOLEAN NOT NULL DEFAULT 0",
            "shared_approved": "BOOLEAN NOT NULL DEFAULT 0",
            "series_id": "VARCHAR(80)",
            "series_title": "VARCHAR(200)",
            "series_order": "INTEGER",
            "difficulty_score": "INTEGER",
            "difficulty_level": "VARCHAR(8)",
        },
    }
    knowledge_col_added = False
    with engine.begin() as conn:
        for table, columns in additions.items():
            try:
                existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            except Exception:
                continue
            for name, ddl in columns.items():
                if existing and name not in existing:
                    conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
                    if table == "wordbook_entries" and name == "knowledge_type":
                        knowledge_col_added = True
        # PROP-01 v2: 旧数据按形式回填（word→word / phrase→phrase，classify_source=legacy），
        # 仅在新列首次添加时执行；同时每次启动做幂等修复，防止回滚再升级后约束错位。
        try:
            cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(wordbook_entries)")}
        except Exception:
            cols = set()
        if {"knowledge_type", "classify_source", "item_type"}.issubset(cols):
            if knowledge_col_added:
                conn.exec_driver_sql(
                    "UPDATE wordbook_entries SET "
                    "knowledge_type=CASE WHEN item_type='phrase' THEN 'phrase' ELSE 'word' END, "
                    "classify_source='legacy'"
                )
            conn.exec_driver_sql(
                "UPDATE wordbook_entries SET knowledge_type='word', classify_source='legacy' "
                "WHERE item_type='word' AND knowledge_type!='word'"
            )
            conn.exec_driver_sql(
                "UPDATE wordbook_entries SET classify_source='legacy' "
                "WHERE classify_source NOT IN ('auto', 'user', 'legacy')"
            )
            conn.exec_driver_sql(
                "UPDATE wordbook_entries SET knowledge_type='phrase', classify_source='legacy' "
                "WHERE item_type='phrase' AND knowledge_type='word' AND classify_source!='user'"
            )


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False, class_=Session)
    return _SessionLocal


def reset_engine() -> None:
    """Dispose cached engine/session factory (used by tests after changing DATA_DIR)."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None


def get_db() -> Iterator[Session]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def init_db() -> None:
    get_engine()
    settings = get_settings()
    try:
        from app.services import auth_service

        auth_service.migrate_account_schema(settings.db_path, settings)
    except Exception:
        pass
