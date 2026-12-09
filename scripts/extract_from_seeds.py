#!/usr/bin/env python3
"""Crop Figure 1 / graphical abstracts for DOIs listed in seed files.

Only OA papers with a usable PDF/PMCID are cropped into the public gallery path.
Non-OA seeds are reported and skipped.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT / "scripts"))
from extract_figures import crop_figure1, download_pdf  # noqa: E402

PRIORITY = ROOT / "data" / "priority_seeds.json"
SEEDS = ROOT / "data" / "seeds.txt"
OUT_JSONL = ROOT / "data" / "pool" / "priority_crops.jsonl"
STATE = ROOT / "data" / "pool" / "priority_extract_state.json"


def parse_seed_dois(path: Path) -> list[str]:
    dois = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        doi = line.split("#", 1)[0].strip()
        if doi.lower().startswith("10."):
            dois.append(doi)
    return dois


def epmc_lookup(doi: str) -> dict | None:
    r = requests.get(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        params={"query": f"DOI:{doi}", "format": "json", "pageSize": 1, "resultType": "core"},
        timeout=60,
    )
    r.raise_for_status()
    hits = ((r.json().get("resultList") or {}).get("result")) or []
    return hits[0] if hits else None


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--priority-only", action="store_true", help="Only data/priority_seeds.json")
    ap.add_argument("--oa-only", action="store_true", default=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    rows = []
    if PRIORITY.exists():
        for p in json.loads(PRIORITY.read_text(encoding="utf-8")):
            rows.append(p)
    if not args.priority_only and SEEDS.exists():
        known = {r["doi"] for r in rows}
        for doi in parse_seed_dois(SEEDS):
            if doi not in known:
                rows.append({"doi": doi, "oa": None, "title": "", "priority": 2})

    if args.limit:
        rows = rows[: args.limit]

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"done": {}, "skipped": {}, "failed": {}}
    OUT_JSONL.parent.mkdir(parents=True, exist_ok=True)

    with OUT_JSONL.open("a", encoding="utf-8") as fout:
        for i, row in enumerate(rows, 1):
            doi = row["doi"]
            if doi in state["done"] or doi in state["skipped"]:
                print(f"skip existing {doi}")
                continue
            print(f"[{i}/{len(rows)}] {doi}")
            try:
                hit = epmc_lookup(doi)
            except Exception as e:
                state["failed"][doi] = f"epmc:{e}"
                print("  FAIL epmc", e)
                continue
            if not hit:
                # fall back to explicit priority metadata
                if row.get("oa") is False:
                    state["skipped"][doi] = "non_oa_no_epmc"
                    print("  SKIP non-OA / no Europe PMC record")
                    continue
                state["failed"][doi] = "not_found"
                print("  FAIL not found")
                continue

            is_oa = hit.get("isOpenAccess") == "Y" or bool(row.get("oa"))
            pmcid = hit.get("pmcid") or row.get("pmcid")
            title = hit.get("title") or row.get("title") or ""
            year = int(hit.get("pubYear") or row.get("year") or 0) or None
            venue = hit.get("journalTitle") or row.get("journal")
            license_info = hit.get("license") or row.get("license")
            if args.oa_only and not is_oa and not pmcid:
                state["skipped"][doi] = "non_oa"
                print(f"  SKIP non-OA: {title[:80]}")
                continue

            paper = {
                "id": f"priority-{re.sub(r'[^a-zA-Z0-9]+', '_', doi)}",
                "doi": doi,
                "title": title,
                "year": year,
                "venue": venue,
                "venue_id": "priority",
                "authors": [],
                "pmcid": pmcid,
                "license": license_info,
                "is_open_access": bool(is_oa or pmcid),
                "paper_url": f"https://doi.org/{doi}",
                "pdf_url": f"https://europepmc.org/articles/{pmcid}?pdf=render" if pmcid else None,
                "group": row.get("group"),
                "priority": row.get("priority", 2),
            }
            if not paper["pdf_url"]:
                state["skipped"][doi] = "no_pmcid_pdf"
                print("  SKIP no PMC PDF")
                continue

            pdf_path = ROOT / ".pdfs" / "priority" / f"{paper['id']}.pdf"
            crop_path = ROOT / ".crops" / "priority" / f"{paper['id']}.png"
            pdf = download_pdf(paper, pdf_path)
            if not pdf:
                state["failed"][doi] = "pdf_download_failed"
                print("  FAIL pdf")
                continue
            meta = crop_figure1(pdf, crop_path)
            if not meta:
                state["failed"][doi] = "crop_failed"
                print("  FAIL crop")
                continue
            result = {**paper, **meta, "pdf_path": str(pdf_path.relative_to(ROOT))}
            fout.write(json.dumps(result, ensure_ascii=False) + "\n")
            state["done"][doi] = meta
            print(f"  OK page={meta['page']} method={meta['method']}")
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            time.sleep(0.3)

    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "done": len(state["done"]),
                "skipped": len(state["skipped"]),
                "failed": len(state["failed"]),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
