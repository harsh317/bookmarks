# database.py

from sqlmodel import SQLModel, Session, create_engine
from typing import Generator

# SQLite file-based database — one file, zero setup
# In production swap this for PostgreSQL:
# "postgresql://user:password@host/dbname"
DATABASE_URL = "sqlite:///./bookmarks.db"

# check_same_thread=False is SQLite-specific — required because FastAPI
# may handle requests on different threads
engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    echo=False    # Set to True during development to see every SQL query in terminal
)


def create_db_and_tables():
    """
    Creates all tables defined in SQLModel models.
    Called once at app startup. Safe to call multiple times — 
    uses CREATE TABLE IF NOT EXISTS under the hood.
    """
    SQLModel.metadata.create_all(engine)


def get_session() -> Generator[Session, None, None]:
    """
    FastAPI dependency. Yields a database session for the duration
    of a single request, then closes it automatically.

    Usage in a route:
        def my_route(session: Session = Depends(get_session)):
            ...
    """
    with Session(engine) as session:
        yield session   # FastAPI pauses here while the route runs, then resumes to close