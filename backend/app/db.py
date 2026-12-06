from __future__ import annotations

from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .config import settings

pool = AsyncConnectionPool(settings.database_url, min_size=1, max_size=10, open=False,
                           kwargs={"row_factory": dict_row, "autocommit": True})


async def fetch_all(sql: str, params: Any = None) -> list[dict]:
    async with pool.connection() as c:
        cur = await c.execute(sql, params)
        return await cur.fetchall()


async def fetch_one(sql: str, params: Any = None) -> dict | None:
    async with pool.connection() as c:
        cur = await c.execute(sql, params)
        return await cur.fetchone()


async def fetch_val(sql: str, params: Any = None) -> Any:
    row = await fetch_one(sql, params)
    return None if row is None else next(iter(row.values()))
