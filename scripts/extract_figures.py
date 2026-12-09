#!/usr/bin/env python3
"""Download OA PDFs and crop Figure 1 / graphical-abstract candidates.

This is the second stage of the Top-Conf-style pipeline. It is intentionally
conservative: only Europe PMC / known OA PDFs, resume-friendly, and writes
sidecar JSON for later scoring.

Usage:
  python scripts/extract_figures.py --limit 20
  python scripts/extract_figures.py --venues mbio,microbiome --workers 4
"""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT / "data" / "pool" / "candidates.json"
PDF_DIR = ROOT / ".pdfs"
CROP_DIR = ROOT / ".crops"
STATE = ROOT / "data" / "pool" / "extract_state.json"

FIG_CAPTION = re.compile(
    r"(?:Figure|Fig\.|GRAPHICAL ABSTRACT|Graphical abstract)\s*([1I]?\b|[A-Z]\b)?",
    re.IGNORECASE,
)


def load_candidates(venues: set[str] | None) -> list[dict[str, Any]]:
    rows = json.loads(POOL.read_text(encoding="utf-8"))
    if venues:
        rows = [r for r in rows if r.get("venue_id") in venues]
    return rows


def load_state() -> dict[str, Any]:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"done": {}, "failed": {}}


def save_state(state: dict[str, Any]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _browser_headers() -> dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/pdf,*/*;q=0.8",
    }


def resolve_pdf_urls(row: dict[str, Any]) -> list[str]:
    """Prefer publisher / Unpaywall PDFs; Europe PMC render links often 403."""
    urls: list[str] = []
    doi = row.get("doi")
    if doi and "nature.com" in (row.get("paper_url") or "") or (
        doi and str(doi).startswith("10.1038/")
    ):
        # Nature family OA PDF pattern when available.
        slug = str(doi).split("/", 1)[-1]
        urls.append(f"https://www.nature.com/articles/{slug}.pdf")
    if doi:
        try:
            r = requests.get(
                f"https://api.unpaywall.org/v2/{doi}",
                params={"email": "rogerlzd@sjtu.edu.cn"},
                timeout=40,
            )
            if r.status_code == 200:
                data = r.json()
                locs = []
                if data.get("best_oa_location"):
                    locs.append(data["best_oa_location"])
                locs.extend(data.get("oa_locations") or [])
                for loc in locs:
                    pdf = loc.get("url_for_pdf")
                    if pdf:
                        urls.append(pdf)
        except Exception:
            pass
    if row.get("pdf_url"):
        urls.append(row["pdf_url"])
    # de-dupe preserve order
    seen: set[str] = set()
    out = []
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def download_pdf(row: dict[str, Any], dest: Path) -> Path | None:
    if dest.exists() and dest.stat().st_size > 10_000:
        return dest
    headers = _browser_headers()
    for url in resolve_pdf_urls(row):
        try:
            with requests.get(url, headers=headers, timeout=90, stream=True, allow_redirects=True) as r:
                if r.status_code != 200:
                    continue
                first = next(r.iter_content(16), b"")
                if not first.startswith(b"%PDF"):
                    continue
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("wb") as f:
                    f.write(first)
                    for chunk in r.iter_content(1 << 15):
                        if chunk:
                            f.write(chunk)
                if dest.exists() and dest.stat().st_size > 10_000:
                    return dest
        except Exception:
            continue
    return None


def crop_figure1(pdf_path: Path, out_png: Path) -> dict[str, Any] | None:
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise SystemExit("PyMuPDF required: pip install pymupdf") from exc

    doc = fitz.open(pdf_path)
    best = None
    try:
        for page_index in range(min(5, len(doc))):
            page = doc[page_index]
            blocks = page.get_text("blocks")
            captions = []
            for b in blocks:
                x0, y0, x1, y1, text, *_ = b
                if FIG_CAPTION.search(text or ""):
                    captions.append((y0, x0, x1, y1, text))
            images = page.get_images(full=True)
            drawings = page.get_drawings()
            # Prefer caption-anchored region above Fig 1 / graphical abstract.
            for y0, x0, x1, y1, text in sorted(captions):
                # Region roughly above caption.
                clip = fitz.Rect(36, max(36, y0 - 420), page.rect.width - 36, y0 - 4)
                if clip.height < 80:
                    continue
                score = abs(x1 - x0) * 0.01 + len(images) + 0.2 * len(drawings)
                if "graphical" in text.lower():
                    score += 5
                if re.search(r"(Figure|Fig\.)\s*1\b", text, re.I):
                    score += 8
                pix = page.get_pixmap(clip=clip, dpi=180)
                if pix.width < 200 or pix.height < 120:
                    continue
                cand = {
                    "page": page_index + 1,
                    "caption": text.strip()[:240],
                    "score": score,
                    "width": pix.width,
                    "height": pix.height,
                    "pixmap": pix,
                }
                if best is None or cand["score"] > best["score"]:
                    best = cand
            # Fallback: largest embedded image on early pages.
            if best is None and images:
                for img in images[:3]:
                    xref = img[0]
                    try:
                        pix = fitz.Pixmap(doc, xref)
                        if pix.n >= 5:
                            pix = fitz.Pixmap(fitz.csRGB, pix)
                        score = pix.width * pix.height / 1e5
                        cand = {
                            "page": page_index + 1,
                            "caption": "largest-embedded-image",
                            "score": score,
                            "width": pix.width,
                            "height": pix.height,
                            "pixmap": pix,
                        }
                        if best is None or cand["score"] > best["score"]:
                            best = cand
                    except Exception:
                        continue
        if best is None:
            return None
        out_png.parent.mkdir(parents=True, exist_ok=True)
        best["pixmap"].save(out_png)
        return {
            "crop_path": str(out_png.relative_to(ROOT)),
            "page": best["page"],
            "caption": best["caption"],
            "width": best["width"],
            "height": best["height"],
            "method": "caption-anchor" if "Figure" in best["caption"] or "Fig" in best["caption"] or "graphical" in best["caption"].lower() else "largest-image",
        }
    finally:
        doc.close()


def process_one(row: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str | None]:
    key = row["id"]
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", key)[:120]
    pdf_path = PDF_DIR / row["venue_id"] / f"{safe}.pdf"
    crop_path = CROP_DIR / row["venue_id"] / f"{safe}.png"
    pdf = download_pdf(row, pdf_path)
    if not pdf:
        return key, None, "pdf_download_failed"
    meta = crop_figure1(pdf, crop_path)
    if not meta:
        return key, None, "crop_failed"
    result = {**row, **meta, "pdf_path": str(pdf_path.relative_to(ROOT))}
    return key, result, None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--venues", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    if not POOL.exists():
        raise SystemExit("Missing data/pool/candidates.json — run scripts/build_pool.py first")

    venues = {x.strip() for x in args.venues.split(",") if x.strip()} or None
    rows = load_candidates(venues)
    if args.limit:
        rows = rows[: args.limit]

    state = load_state()
    pending = [r for r in rows if r["id"] not in state["done"]]
    print(f"pending={len(pending)} already_done={len(state['done'])}")

    results_path = ROOT / "data" / "pool" / "crops.jsonl"
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex, results_path.open(
        "a", encoding="utf-8"
    ) as fout:
        futs = {ex.submit(process_one, row): row for row in pending}
        for i, fut in enumerate(as_completed(futs), 1):
            key, result, err = fut.result()
            if result:
                state["done"][key] = {
                    "crop_path": result["crop_path"],
                    "page": result["page"],
                    "method": result["method"],
                }
                fout.write(json.dumps(result, ensure_ascii=False) + "\n")
                print(f"OK {i}/{len(pending)} {key}")
            else:
                state["failed"][key] = err or "unknown"
                print(f"FAIL {i}/{len(pending)} {key}: {err}")
            if i % 10 == 0:
                save_state(state)
            time.sleep(0.05)
    save_state(state)
    print(f"done={len(state['done'])} failed={len(state['failed'])}")


if __name__ == "__main__":
    main()
