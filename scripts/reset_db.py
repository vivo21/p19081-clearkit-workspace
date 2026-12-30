"""把本地沙箱数据库重置为空 schema，便于可重复跑迁移与 seed。"""
from __future__ import annotations

import asyncio
import os
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


async def reset() -> None:
    dsn = os.environ.get("CLEARKIT_DATABASE_URL", "").strip()
    if not dsn:
        raise SystemExit("CLEARKIT_DATABASE_URL is required")
    engine = create_async_engine(dsn)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(reset())
    print("public schema reset")
    sys.exit(0)
