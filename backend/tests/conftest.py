from uuid import uuid4

import psycopg
import pytest_asyncio
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.db import DATABASE_URL, migrate


@pytest_asyncio.fixture
async def db():
    schema = "test_" + uuid4().hex
    admin = await psycopg.AsyncConnection.connect(DATABASE_URL, autocommit=True)
    await admin.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
    await admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    test_pool = AsyncConnectionPool(
        DATABASE_URL, min_size=1, max_size=8, open=False,
        kwargs={"row_factory": dict_row, "options": f"-c search_path={schema},public"},
    )
    try:
        await test_pool.open()
        async with test_pool.connection() as conn:
            await migrate(conn)
            await conn.execute("INSERT INTO categories VALUES ('furniture','Furniture')")
            await conn.execute("""
                INSERT INTO users (name,email,password_hash) VALUES
                    ('Rohan Mehta','first@example.com','fixture'),
                    ('Anika Rao','second@example.com','fixture')
            """)
        yield test_pool
    finally:
        await test_pool.close()
        await admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        await admin.close()
