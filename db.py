# db.py
import re
from contextlib import contextmanager
from psycopg_pool import ConnectionPool
from config import settings

def _redact(dsn: str) -> str:
    return re.sub(r':([^@/?#]+)@', ':********@', dsn)

pool = None
try:
    # Fast fail if DSN is missing
    if not settings.DB_DSN:
        raise ValueError("DB_DSN is empty")

    # Optional: quick direct probe to surface true errors on startup
    import psycopg
    with psycopg.connect(settings.DB_DSN) as conn:
        with conn.cursor() as cur:
            cur.execute("select 1")

    # Create the pool
    pool = ConnectionPool(conninfo=settings.DB_DSN, min_size=1, max_size=5)
    print(f"DB pool ready for {_redact(settings.DB_DSN)}")
except Exception as e:
    import traceback; traceback.print_exc()
    print(f"FATAL: Could not connect. DSN={_redact(settings.DB_DSN)} | err={e}")
    pool = None

@contextmanager
def get_db_connection():
    if pool is None:
        raise ConnectionError("Database connection pool is not available.")
    with pool.connection() as conn:
        yield conn

def check_db_connection():
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
        return True, "Database connection successful."
    except Exception as e:
        return False, str(e)
