"""Export the orchestrator OpenAPI document (used by Orval in the front).

Usage: uv run python scripts/export_openapi.py [output.json]   (stdout if no path)
No database or network is needed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.main import create_app


def build_openapi() -> dict[str, Any]:
    app = create_app(Settings(env="dev", auth_mode="dev", database_url=None))
    return app.openapi()


def main(argv: list[str]) -> int:
    document = json.dumps(build_openapi(), indent=2, sort_keys=False) + "\n"
    if len(argv) > 1:
        out = Path(argv[1])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(document)
        print(f"OpenAPI written to {out}", file=sys.stderr)
    else:
        sys.stdout.write(document)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
