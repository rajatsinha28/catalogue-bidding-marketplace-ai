import os
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://marketplace:marketplace@127.0.0.1/marketplace"
)
pool = AsyncConnectionPool(
    DATABASE_URL, kwargs={"row_factory": dict_row}, min_size=1, max_size=12, open=False
)


async def migrate(conn: AsyncConnection):
    await conn.execute("SELECT pg_advisory_xact_lock(672018)")
    await conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_versions (version text PRIMARY KEY)"
    )
    for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
        existing = await (
            await conn.execute("SELECT 1 FROM schema_versions WHERE version = %s", (path.name,))
        ).fetchone()
        if not existing:
            await conn.execute(path.read_text(encoding="utf-8"), prepare=False)
            await conn.execute("INSERT INTO schema_versions VALUES (%s)", (path.name,))


async def one(conn, statement, params=()):
    return await (await conn.execute(statement, params)).fetchone()


async def rows(conn, statement, params=()):
    return await (await conn.execute(statement, params)).fetchall()
