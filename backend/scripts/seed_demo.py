"""Creates the demo data of `make dev` (idempotent). Same as `python -m app.demo_seed`."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.demo_seed import main

if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
