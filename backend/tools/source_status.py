"""Executa cada coletor de cada fonte para um intervalo e mede: itens, itens no intervalo,
tipo de data, erros e tempo. Gera a tabela de status (operacional/parcial/indisponível).

Uso: python -m tools.source_status 2026-12-01 2026-12-07 [fonte1,fonte2] [--json saida.json]
"""
import asyncio
import json
import sys
import time
from datetime import date

from app.collectors import GLOBAL, PER_SOURCE, PUBLICATION_KINDS, Ctx
from app.config import get_config
from app.net import Fetcher


async def main():
    argv = sys.argv[1:]
    if "--json" in argv:
        i = argv.index("--json")
        argv = argv[:i] + argv[i + 2:]
    args = argv
    d0, d1 = date.fromisoformat(args[0]), date.fromisoformat(args[1])
    only = set(args[2].split(",")) if len(args) > 2 else None
    cfg = get_config()
    f = Fetcher()
    rows = []
    srcs = [s for s in cfg.sources.values() if not only or s.id in only]
    cats = list(cfg.categories)

    async def run(src, col):
        ctx = Ctx(cfg, f, src, d0, d1, cats)
        t = time.time()
        try:
            items = await asyncio.wait_for(PER_SOURCE[col["type"]](ctx, col), 120)
            err = None
        except Exception as e:  # noqa: BLE001
            items, err = [], f"{type(e).__name__}: {e}"[:160]
        inr = [c for c in items if c.published and c.date_kind in PUBLICATION_KINDS
               and ctx.start_utc <= c.published < ctx.end_utc]
        titled = sum(1 for c in inr if c.title)
        rows.append({"source": src.id, "country": src.country, "collector": col["type"], "items": len(items),
                     "in_range": len(inr), "titled": titled, "secs": round(time.time() - t, 1),
                     "error": err, "partial_errors": ctx.errors[:3], "notes": ctx.notes})

    await asyncio.gather(*(run(s, c) for s in srcs for c in s.collectors if c["type"] in PER_SOURCE))
    gsrcs = [s for s in srcs if any(c["type"] == "gdelt" for c in s.collectors)]
    if gsrcs:
        ctx = Ctx(cfg, f, None, d0, d1, cats)
        t = time.time()
        try:
            items = await GLOBAL["gdelt"](ctx, gsrcs)
            err = None
        except Exception as e:  # noqa: BLE001
            items, err = [], str(e)[:160]
        for s in gsrcs:
            n = sum(1 for c in items if c.source_id == s.id)
            rows.append({"source": s.id, "country": s.country, "collector": "gdelt", "items": n, "in_range": n,
                         "titled": n, "secs": round(time.time() - t, 1), "error": err, "partial_errors": [], "notes": ctx.notes})
    await f.aclose()
    rows.sort(key=lambda r: (r["country"], r["source"], r["collector"]))
    for r in rows:
        flag = "ERR " if r["error"] else ("PART" if r["partial_errors"] else "ok  ")
        print(f"{flag} {r['country']} {r['source']:<17} {r['collector']:<16} items={r['items']:<5} in_range={r['in_range']:<5} "
              f"titled={r['titled']:<5} {r['secs']:>5}s {r['error'] or ''} {'; '.join(r['partial_errors'])[:140]}")
    if "--json" in sys.argv:
        out = sys.argv[sys.argv.index("--json") + 1]
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    asyncio.run(main())
