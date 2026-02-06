"""
Database session management.
"""
from sqlalchemy.orm import sessionmaker
from sqlalchemy import create_engine
from pathlib import Path

DB_PATH = "backend/data/chat.db"
Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(f"sqlite:///{DB_PATH}", echo=False)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
