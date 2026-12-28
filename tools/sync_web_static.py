"""Sync the Next.js static export (`web/out/`) into `src/ragforge/api/static/` for zero-Node `ragforge ui`."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_OUT = ROOT / "web" / "out"
DST_STATIC = ROOT / "src" / "ragforge" / "api" / "static"


def main() -> None:
    if not (SRC_OUT / "index.html").exists():
        raise SystemExit(
            f"Error: '{SRC_OUT / 'index.html'}' not found. Run `pnpm build` inside `web/` first."
        )
    if DST_STATIC.exists():
        shutil.rmtree(DST_STATIC)
    shutil.copytree(SRC_OUT, DST_STATIC)
    file_count = sum(1 for p in DST_STATIC.rglob("*") if p.is_file())
    print(f"Synced {file_count} static UI asset files from {SRC_OUT} -> {DST_STATIC}")


if __name__ == "__main__":
    main()
