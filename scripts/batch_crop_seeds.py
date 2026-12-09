#!/usr/bin/env python3
"""Batch-crop OA seed DOIs; write successes and a manual-download list."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from extract_figures import crop_figure1, download_pdf, resolve_pdf_urls  # noqa: E402

SEEDS = ROOT / "data" / "seeds.txt"
PRIORITY = ROOT / "data" / "priority_seeds.json"
CAND = ROOT / "data" / "pool" / "candidates.json"
OUT_JSONL = ROOT / "data" / "pool" / "seed_crops.jsonl"
STATE = ROOT / "data" / "pool" / "seed_extract_state.json"
MANUAL = ROOT / "data" / "MANUAL_DOWNLOADS.md"
MAX_NEW = 80


def load_meta() -> dict[str, dict]:
    meta: dict[str, dict] = {}
    if CAND.exists():
        for row in json.loads(CAND.read_text(encoding="utf-8")):
            if row.get("doi"):
                meta[row["doi"].lower()] = row
    if PRIORITY.exists():
        for row in json.loads(PRIORITY.read_text(encoding="utf-8")):
            key = row["doi"].lower()
            meta[key] = {**meta.get(key, {}), **row}
    return meta


def parse_seed_dois() -> list[str]:
    dois: list[str] = []
    seen: set[str] = set()
    for line in SEEDS.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        doi = text.split("#", 1)[0].strip()
        key = doi.lower()
        if key.startswith("10.") and key not in seen:
            seen.add(key)
            dois.append(doi)
    return dois


def epmc_lookup(doi: str) -> dict | None:
    response = requests.get(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        params={
            "query": f"DOI:{doi}",
            "format": "json",
            "pageSize": 1,
            "resultType": "core",
        },
        timeout=60,
    )
    response.raise_for_status()
    hits = ((response.json().get("resultList") or {}).get("result")) or []
    return hits[0] if hits else None


def bootstrap_done(state: dict) -> None:
    for path in (ROOT / "data" / "pool" / "priority_crops.jsonl", OUT_JSONL):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            doi = row.get("doi")
            if doi:
                state["done"][doi] = {"crop_path": row.get("crop_path")}


def write_manual_list(state: dict, ok: int, skip: int) -> int:
    failed = state.get("failed") or {}
    pdf_fails = [
        (doi, info)
        for doi, info in failed.items()
        if isinstance(info, dict) and info.get("reason") == "pdf_download_failed"
    ]
    crop_fails = [
        (doi, info)
        for doi, info in failed.items()
        if isinstance(info, dict) and info.get("reason") == "crop_failed"
    ]
    lines = [
        "# 需要你本机下载的 PDF",
        "",
        "这些 DOI 是 OA / 候选，但当前环境直链下载失败（403 / HTML 墙）。",
        "请下载后保存到对应路径，然后告诉我“PDF 已放好”。",
        "",
        f"- 本波成功裁图：{ok}",
        f"- 跳过（多为非 OA）：{skip}",
        f"- 待你下载：{len(pdf_fails)}",
        "",
        f"## PDF 下载失败（{len(pdf_fails)}）",
        "",
    ]
    for doi, info in pdf_fails:
        lines.extend(
            [
                f"### {doi}",
                f"- 标题：{info.get('title')}",
                f"- 期刊/年份：{info.get('venue')} / {info.get('year')}",
                f"- PMCID：{info.get('pmcid')}",
                f"- 保存为：`{info.get('suggested_save_as')}`",
                f"- 打开：https://doi.org/{doi}",
            ]
        )
        urls = info.get("tried_urls") or []
        if urls:
            lines.append("- 已尝试但仍失败的链接：")
            lines.extend(f"  - {url}" for url in urls)
        lines.append("")
    if crop_fails:
        lines.append(f"## PDF 已下但裁图失败（{len(crop_fails)}）")
        lines.append("")
        for doi, info in crop_fails:
            lines.append(
                f"- {doi} — {info.get('title')} — pdf: `{info.get('pdf_path')}`"
            )
        lines.append("")
    MANUAL.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(pdf_fails)


def main() -> None:
    meta = load_meta()
    dois = parse_seed_dois()
    print(f"seed dois: {len(dois)}")
    state = (
        json.loads(STATE.read_text(encoding="utf-8"))
        if STATE.exists()
        else {"done": {}, "skipped": {}, "failed": {}}
    )
    bootstrap_done(state)

    ok = skip = fail = new_success = 0
    OUT_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with OUT_JSONL.open("a", encoding="utf-8") as fout:
        for index, doi in enumerate(dois, 1):
            if doi in state["done"]:
                continue
            if state.get("skipped", {}).get(doi) in {"non_oa", "non_oa_confirmed"}:
                continue
            if new_success >= MAX_NEW:
                print(f"reached MAX_NEW={MAX_NEW}, stop this wave")
                break

            print(f"[{index}/{len(dois)}] {doi}", flush=True)
            base = dict(meta.get(doi.lower(), {}))
            if base.get("oa") is False:
                state.setdefault("skipped", {})[doi] = "non_oa_confirmed"
                skip += 1
                print("  SKIP non-OA")
                continue

            try:
                hit = epmc_lookup(doi)
            except Exception as exc:  # noqa: BLE001
                state.setdefault("failed", {})[doi] = f"epmc:{exc}"
                fail += 1
                print("  FAIL epmc", exc)
                continue

            if hit:
                is_oa = hit.get("isOpenAccess") == "Y" or bool(base.get("oa"))
                pmcid = hit.get("pmcid") or base.get("pmcid")
                if not is_oa and not pmcid and not base.get("oa"):
                    state.setdefault("skipped", {})[doi] = "non_oa"
                    skip += 1
                    print("  SKIP non-OA epmc")
                    continue
                paper = {
                    "id": f"seed-{re.sub(r'[^a-zA-Z0-9]+', '_', doi)[:100]}",
                    "doi": doi,
                    "title": hit.get("title") or base.get("title") or "",
                    "year": int(hit.get("pubYear") or base.get("year") or 0) or None,
                    "venue": hit.get("journalTitle")
                    or base.get("journal")
                    or base.get("venue"),
                    "venue_id": base.get("venue_id") or "seed",
                    "authors": [],
                    "pmcid": pmcid,
                    "license": hit.get("license") or base.get("license"),
                    "is_open_access": True,
                    "paper_url": f"https://doi.org/{doi}",
                    "pdf_url": None,
                    "group": base.get("group") or "auto-seed",
                    "priority": base.get("priority", 2),
                }
            else:
                if not base.get("oa"):
                    state.setdefault("skipped", {})[doi] = "not_found_or_non_oa"
                    skip += 1
                    print("  SKIP no epmc")
                    continue
                paper = {
                    "id": f"seed-{re.sub(r'[^a-zA-Z0-9]+', '_', doi)[:100]}",
                    "doi": doi,
                    "title": base.get("title") or "",
                    "year": base.get("year"),
                    "venue": base.get("journal") or base.get("venue"),
                    "venue_id": "seed",
                    "authors": [],
                    "pmcid": base.get("pmcid"),
                    "license": base.get("license"),
                    "is_open_access": True,
                    "paper_url": f"https://doi.org/{doi}",
                    "pdf_url": None,
                    "group": base.get("group") or "priority",
                    "priority": 1,
                }

            pdf_path = ROOT / ".pdfs" / "seeds" / f"{paper['id']}.pdf"
            crop_path = ROOT / ".crops" / "seeds" / f"{paper['id']}.png"
            pdf = download_pdf(paper, pdf_path)
            if not pdf:
                state.setdefault("failed", {})[doi] = {
                    "reason": "pdf_download_failed",
                    "title": paper.get("title"),
                    "year": paper.get("year"),
                    "venue": paper.get("venue"),
                    "pmcid": paper.get("pmcid"),
                    "tried_urls": resolve_pdf_urls(paper)[:6],
                    "suggested_save_as": str(pdf_path.relative_to(ROOT)),
                }
                fail += 1
                print("  FAIL pdf")
                STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
                continue

            crop_meta = crop_figure1(pdf, crop_path)
            if not crop_meta:
                state.setdefault("failed", {})[doi] = {
                    "reason": "crop_failed",
                    "title": paper.get("title"),
                    "year": paper.get("year"),
                    "venue": paper.get("venue"),
                    "pdf_path": str(pdf_path.relative_to(ROOT)),
                }
                fail += 1
                print("  FAIL crop")
                STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
                continue

            result = {
                **paper,
                **crop_meta,
                "pdf_path": str(pdf_path.relative_to(ROOT)),
                "pattern": paper.get("pattern") or "unlabeled",
            }
            fout.write(json.dumps(result, ensure_ascii=False) + "\n")
            state["done"][doi] = crop_meta
            # clear previous failure if any
            state.get("failed", {}).pop(doi, None)
            ok += 1
            new_success += 1
            print(f"  OK page={crop_meta['page']} {crop_meta['method']}")
            if new_success % 5 == 0:
                STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            time.sleep(0.15)

    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    manual = write_manual_list(state, ok, skip)
    print(
        json.dumps(
            {
                "ok": ok,
                "skip": skip,
                "fail": fail,
                "done_total": len(state["done"]),
                "manual_pdfs": manual,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
