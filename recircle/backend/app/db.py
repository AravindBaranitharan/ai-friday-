"""Postgres access: a small connection pool and query helpers (psycopg 3)."""
import json
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import DATABASE_URL

pool = ConnectionPool(DATABASE_URL, min_size=2, max_size=12, kwargs={"autocommit": True, "row_factory": dict_row}, open=True)


def J(value):
    """Wrap a Python object for a jsonb column."""
    return Jsonb(value)


def vec(values) -> str:
    """Format a vector literal for pgvector (cast with ::vector)."""
    return "[" + ",".join(f"{v:.6f}" for v in values) + "]"


def q(sql: str, params=None) -> list[dict]:
    with pool.connection() as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def q1(sql: str, params=None) -> dict | None:
    rows = q(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params=None) -> None:
    with pool.connection() as conn:
        conn.execute(sql, params)


def executemany(sql: str, seq) -> None:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, seq)


@contextmanager
def transaction():
    with pool.connection() as conn:
        with conn.transaction():
            yield conn


def next_id(prefix: str, width: int = 6) -> str:
    n = q1("SELECT nextval('id_seq') AS n")["n"]
    return f"{prefix}-{n:0{width}d}"


def meta_get(key: str, default=None):
    row = q1("SELECT value FROM app_meta WHERE key=%s", (key,))
    return row["value"] if row else default


def meta_set(key: str, value) -> None:
    execute("INSERT INTO app_meta(key, value) VALUES (%s, %s) ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value", (key, J(value)))


def dumps(obj) -> str:
    return json.dumps(obj, default=_default)


def _default(o):
    if hasattr(o, "isoformat"):
        return o.isoformat()
    return str(o)
