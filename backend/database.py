from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base as _declarative_base

from .config import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    pool_size=10,
    max_overflow=20,
)

@event.listens_for(engine, 'connect')
def _set_sqlite_pragmas(dbapi_con, _):
    cur = dbapi_con.cursor()
    cur.execute('PRAGMA journal_mode=WAL')       # concurrent reads while writing
    cur.execute('PRAGMA cache_size=-65536')       # 64 MB in-memory page cache
    cur.execute('PRAGMA synchronous=NORMAL')      # safe but faster than FULL
    cur.execute('PRAGMA temp_store=MEMORY')       # temp tables stay in RAM
    cur.execute('PRAGMA mmap_size=268435456')     # 256 MB memory-mapped I/O
    cur.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = _declarative_base()

def get_session():
    return SessionLocal()
