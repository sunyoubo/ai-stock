from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session

from app.config import get_settings

settings = get_settings()

engine_kwargs = {}

if settings.is_sqlite:
    # SQLite needs check_same_thread=False for FastAPI
    engine_kwargs = {
        "connect_args": {"check_same_thread": False},
        "echo": settings.APP_DEBUG,
    }

    engine = create_engine(settings.DATABASE_URL, **engine_kwargs)

    # Enable WAL mode and foreign keys for SQLite
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    engine = create_engine(
        settings.DATABASE_URL,
        pool_size=20,
        max_overflow=10,
        pool_recycle=3600,
        echo=settings.APP_DEBUG,
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
