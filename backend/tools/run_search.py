"""Executa uma pesquisa real pela linha de comando (sem servidor) e imprime/salva o resultado.

Uso: python -m tools.run_search 2026-12-07 2026-12-10 --countries BR,US --categories economia,rh
                                [--sources g1,exame] [--sort date] [--json out.json] [--limit 8]
"""
import argparse
import asyncio
import json
import sys
import time
from datetime import date

from app.config import get_config
from app.engine.search import SearchJob


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("date_from")
    ap.add_argument("date_to")
    ap.add_argument("--countries", default="")
    ap.add_argument("--sources", default="")
    ap.add_argument("--categories", default="")
    ap.add_argument("--sort", default="relevance")
    ap.add_argument("--json", default="")
    ap.add_argument("--limit", type=int, default=8)
    a = ap.parse_args()
    cfg = get_config()
    countries = [c for c in a.countries.split(",") if c]
    srcs = [s for s in a.sources.split(",") if s] or [s.id for s in cfg.sources.values()
                                                        if not countries or s.country in countries]
    cats = [c for c in a.categories.split(",") if c] or list(cfg.categories)
    job = SearchJob({"date_from": date.fromisoformat(a.date_from), "date_to": date.fromisoformat(a.date_to),
                     "sources": srcs, "categories": cats, "sort": a.sort})
    t = time.time()
    asyncio.run(job.run())
    snap = job.snapshot()
    out = sys.stdout
    for s in snap["sources"]:
        cols = " ".join(f"{k}:{'ok' if v.get('ok') else 'X'}{v.get('items', '')}" for k, v in s.get("collectors", {}).items())
        print(f"[{s['state']:<13}] {s['id']:<17} cand={s['candidates']:<5} período={s['in_range']:<5} "
              f"relev={s['relevant']:<4} exib={s['results']:<4} {cols} {s.get('error', '')}"[:260], file=out)
    for c in snap["result"]["categories"]:
        print(f"\n== {c['name']} ({len(c['items'])})", file=out)
        for r in c["items"][: a.limit]:
            print(f"  {r['relevance']:.2f} [{r['source']}] {r['title'][:110]}  ({r['published'][:16]} {r['date_kind']}"
                  f"{' GN' if not r['direct_link'] else ''} {r['link_status']}) [{r['event_label']}:{','.join(r['event_countries'])}]", file=out)
    st = {k: v for k, v in snap["result"]["stats"].items() if k != "by_source"}
    print(f"\nTempo total: {time.time() - t:.1f}s  {st}", file=out)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
