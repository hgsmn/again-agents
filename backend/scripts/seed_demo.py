"""Seed the demo data into DATABASE_URL (idempotent). Used by `make dev`.

Usage: uv run python scripts/seed_demo.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.session import make_engine
from app.demo_seed import seed_demo


async def main() -> int:
    url = get_settings().database_url
    if url is None:
        print("DATABASE_URL is not set (see make db-env)", file=sys.stderr)
        return 1
    engine = make_engine(url.get_secret_value())
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            created = await seed_demo(session)
            await session.commit()
    finally:
        await engine.dispose()
    print("demo data created" if created else "demo data already present", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
