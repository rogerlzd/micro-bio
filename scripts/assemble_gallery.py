#!/usr/bin/env python3
"""Assemble a browsable gallery from curated crop records.

Phase-1 bootstrap: convert crops.jsonl (or a manual seed JSON) into
data/figures.json + assets/figures.js used by index.html.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CROPS = ROOT / "data" / "pool" / "crops.jsonl"
OUT_JSON = ROOT / "data" / "figures.json"
OUT_JS = ROOT / "assets" / "figures.js"
FINAL = ROOT / "images"


def load_crops(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=CROPS)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    rows = load_crops(args.input)
    if args.limit:
        rows = rows[: args.limit]

    figures = []
    for i, row in enumerate(rows):
        src = ROOT / row["crop_path"]
        if not src.exists():
            continue
        venue = row.get("venue_id", "unknown")
        dest_dir = FINAL / venue / "final"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{i:04d}.jpg"
        # Keep PNG if conversion tooling missing; browser can show PNG too.
        if src.suffix.lower() == ".png":
            dest = dest.with_suffix(".png")
        shutil.copy2(src, dest)
        figures.append(
            {
                "id": f"{venue}-{i:04d}",
                "venue_id": venue,
                "venue": row.get("venue"),
                "year": row.get("year"),
                "title": row.get("title"),
                "authors": row.get("authors", [])[:8],
                "doi": row.get("doi"),
                "paper_url": row.get("paper_url"),
                "license": row.get("license"),
                "pattern": row.get("pattern", "unlabeled"),
                "image": str(dest.relative_to(ROOT)).replace("\\", "/"),
                "domains": row.get("domains", []),
            }
        )

    OUT_JSON.write_text(json.dumps(figures, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_JS.write_text(
        "window.MICRO_BIO_FIGURES = " + json.dumps(figures, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )
    print(f"assembled {len(figures)} figures → {OUT_JSON.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
