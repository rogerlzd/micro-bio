#!/usr/bin/env python3
"""Build an OA-only candidate paper pool from Europe PMC.

Usage:
  python scripts/build_pool.py
  python scripts/build_pool.py --venues natcommun,mbio --years 2023,2024,2025
  python scripts/build_pool.py --max-per-venue 800
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parents[1]
VENUES_PATH = ROOT / "data" / "venues.json"
OUT_DIR = ROOT / "data" / "pool"
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"


def load_venues() -> dict[str, Any]:
    return json.loads(VENUES_PATH.read_text(encoding="utf-8"))


def year_clause(years: list[int]) -> str:
    if not years:
        return ""
    if len(years) == 1:
        return f"PUB_YEAR:{years[0]}"
    return "(" + " OR ".join(f"PUB_YEAR:{y}" for y in years) + ")"


def build_query(venue: dict[str, Any], years: list[int]) -> str:
    parts = [
        "OPEN_ACCESS:y",
        f"({venue['europepmc_journal']})",
    ]
    yc = year_clause(years)
    if yc:
        parts.append(yc)
    topic = (venue.get("topic_filter") or "").strip()
    if topic:
        parts.append(f"({topic})")
    # Prefer research articles with full text available for figure cropping.
    parts.append("(HAS_FT:y OR HAS_PDF:y)")
    # Drop corrections / retractions / editorials that rarely have useful Figure 1s.
    parts.append(
        'NOT (TITLE:"Author Correction" OR TITLE:Correction OR TITLE:Retraction OR TITLE:Erratum OR TITLE:Editorial OR TITLE:Acknowledgment OR TITLE:Acknowledgements)'
    )
    return " AND ".join(parts)


def fetch_page(query: str, cursor: str, page_size: int = 100) -> dict[str, Any]:
    params = {
        "query": query,
        "format": "json",
        "pageSize": page_size,
        "cursorMark": cursor,
        "resultType": "core",
    }
    # Europe PMC prefers GET; encode manually for clarity.
    url = EPMC + "?" + "&".join(f"{k}={quote(str(v))}" for k, v in params.items())
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            return r.json()
        except Exception:
            if attempt == 3:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("unreachable")


def normalize(hit: dict[str, Any], venue_id: str, venue_name: str) -> dict[str, Any] | None:
    title = (hit.get("title") or "").strip()
    if not title:
        return None
    year = hit.get("pubYear")
    try:
        year_i = int(year)
    except Exception:
        return None
    doi = hit.get("doi")
    pmid = hit.get("pmid")
    pmcid = hit.get("pmcid")
    license_info = hit.get("license") or hit.get("licenseUrl") or ""
    authors = []
    for a in (hit.get("authorList") or {}).get("author") or []:
        name = a.get("fullName") or " ".join(
            x for x in [a.get("firstName"), a.get("lastName")] if x
        )
        if name:
            authors.append(name)
    pdf_url = None
    # Europe PMC full-text PDF when PMCID exists.
    if pmcid:
        pdf_url = f"https://europepmc.org/articles/{pmcid}?pdf=render"
    elif doi:
        pdf_url = f"https://doi.org/{doi}"
    paper_url = None
    if pmcid:
        paper_url = f"https://europepmc.org/article/PMC/{pmcid.replace('PMC', '')}"
    elif doi:
        paper_url = f"https://doi.org/{doi}"
    elif pmid:
        paper_url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    return {
        "id": f"{venue_id}-{pmid or pmcid or doi or title[:40]}",
        "venue_id": venue_id,
        "venue": venue_name,
        "title": title,
        "year": year_i,
        "authors": authors[:20],
        "doi": doi,
        "pmid": pmid,
        "pmcid": pmcid,
        "license": license_info,
        "is_open_access": True,
        "abstract": (hit.get("abstractText") or "")[:4000],
        "paper_url": paper_url,
        "pdf_url": pdf_url,
        "journal_title": hit.get("journalTitle"),
        "source": "europepmc",
    }


def harvest_year(
    venue: dict[str, Any],
    year: int,
    max_for_year: int,
    seen: set[str],
) -> list[dict[str, Any]]:
    query = build_query(venue, [year])
    out: list[dict[str, Any]] = []
    cursor = "*"
    while len(out) < max_for_year:
        data = fetch_page(query, cursor)
        hits = ((data.get("resultList") or {}).get("result")) or []
        if not hits:
            break
        for hit in hits:
            item = normalize(hit, venue["id"], venue["name"])
            if not item:
                continue
            title_l = item["title"].lower()
            if title_l.startswith((
                "author correction",
                "correction",
                "retraction",
                "erratum",
                "editorial",
                "acknowledgment",
                "acknowledgement",
            )) or "invited editor" in title_l:
                continue
            key = item.get("doi") or item.get("pmid") or item["title"]
            if key in seen:
                continue
            seen.add(key)
            out.append(item)
            if len(out) >= max_for_year:
                break
        next_cursor = data.get("nextCursorMark")
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
        time.sleep(0.2)
    return out


def harvest_venue(
    venue: dict[str, Any],
    years: list[int],
    max_per_venue: int,
) -> list[dict[str, Any]]:
    print(f"\n[{venue['id']}] journal={venue['europepmc_journal']}")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Balance across years so newest proceedings do not crowd out older design examples.
    per_year = max(20, max_per_venue // max(1, len(years)))
    for year in years:
        rows = harvest_year(venue, year, per_year, seen)
        out.extend(rows)
        print(f"  {year}: {len(rows)}")
        if len(out) >= max_per_venue:
            break
    out = out[:max_per_venue]
    print(f"[{venue['id']}] collected {len(out)}")
    return out


def main() -> None:
    cfg = load_venues()
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--venues", default="", help="comma-separated venue ids")
    ap.add_argument(
        "--years",
        default=",".join(str(y) for y in cfg["years"]),
        help="comma-separated years",
    )
    ap.add_argument("--max-per-venue", type=int, default=1200)
    args = ap.parse_args()

    years = [int(x) for x in args.years.split(",") if x.strip()]
    wanted = {x.strip() for x in args.venues.split(",") if x.strip()}
    venues = cfg["venues"]
    if wanted:
        venues = [v for v in venues if v["id"] in wanted]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_rows: list[dict[str, Any]] = []
    for venue in venues:
        rows = harvest_venue(venue, years, args.max_per_venue)
        path = OUT_DIR / f"{venue['id']}.json"
        path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        all_rows.extend(rows)

    # Dedup across venues by DOI/PMID.
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in all_rows:
        key = row.get("doi") or row.get("pmid") or row["id"]
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "oa_only": True,
        "years": years,
        "venue_count": len(venues),
        "paper_count": len(deduped),
        "by_venue": {},
    }
    for row in deduped:
        summary["by_venue"][row["venue_id"]] = summary["by_venue"].get(row["venue_id"], 0) + 1

    (OUT_DIR / "candidates.json").write_text(
        json.dumps(deduped, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n=== pool summary ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
