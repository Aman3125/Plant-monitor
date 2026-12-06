from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

BASE_DIR = Path(__file__).resolve().parent
# The readings are saved in a SQLite file called readings.db next to this file
DATABASE_PATH = (BASE_DIR / "readings.db").resolve().as_posix()
SQLALCHEMY_DATABASE_URL = f"sqlite+aiosqlite:///{DATABASE_PATH}"

# The async connection to the database (check_same_thread lets FastAPI use it from many requests)
engine = create_async_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
)

# Makes a new database session for each request.
# expire_on_commit=False keeps objects usable after commit without another query
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


# Every table in models.py is built from this class
class Base(DeclarativeBase):
    pass


# Gives a route a database session and closes it again when the request is done
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
