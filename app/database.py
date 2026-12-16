"""
Sets up the database connection.

On AWS the app connects to PostgreSQL on RDS, using the DATABASE_URL that user_data.tpl
sets on the server. If DATABASE_URL isn't set, it falls back to a local SQLite file,
which is what the tests and GitHub Actions use, so they don't need a real database.

The engine and session factory are only created once, the first time this file is
imported, and every request shares them. That's the Singleton pattern.
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./pundit.db")

# SQLite needs this flag because FastAPI may use a connection from more than one thread
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    # One session per request, injected into routes with Depends(get_db)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
