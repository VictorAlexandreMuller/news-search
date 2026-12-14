"""Bateria de validação com pesquisas REAIS (nenhum dado simulado).

Para cada país: (a) janela recente de 7 dias e (b) janela histórica (3 dias, ~5 semanas atrás).
Mede: resultados por categoria, precisão temporal (toda data dentro do intervalo), status de links (TODOS os
links são verificados aqui), duplicatas residuais por URL e por acontecimento (embeddings, entre veículos),
país do acontecimento, consistência entre os contadores do motor (exibidos na interface) e as linhas, tradução,
estado de cada fonte e tempo. Inclui uma pesquisa com os 4 países juntos (volume da interface).

Uso: python -m tools.validate 2026-12-14 [--out ../docs/validacao.json] [--only BR,US]
"""
import asyncio
import json
import sys
import time
from collections import Counter, defaultdict
from datetime import date, timedelta

import numpy as np

from app.config import get_config
from app.engine.nlp import Embedder
from app.engine.search import SearchJob
from app.textutil import fold, url_key


def semantic_dups(rows):
    """Pares de notícias exibidas de veículos DIFERENTES com títulos quase idênticos (cosseno >= 0,93, mesmo entre
    idiomas) — deveriam ter sido fundidos — e estatística de acontecimentos com várias perspectivas."""
    if len(rows) < 2:
        return {"near_identical_pairs": 0, "examples": [], "multi_source_events": 0}
    E = Embedder.get().embed([r["title_original"] or r["title"] for r in rows])
    S = E @ E.T
    pairs = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if S[i, j] >= 0.93 and rows[i]["source_id"] != rows[j]["source_id"]:
                pairs.append((round(float(S[i, j]), 3), rows[i]["title"], rows[i]["source"], rows[j]["title"], rows[j]["source"]))
    clusters = Counter(r["cluster"] for r in rows if r.get("cluster"))
    ex = defaultdict(list)
    for r in rows:
        if r.get("cluster"):
            ex[r["cluster"]].append(f'{r["source"]}: {r["title"][:90]}')
    multi = [v for k, v in ex.items() if len(v) > 1]
    return {"near_identical_pairs": len(pairs), "examples": pairs[:5], "multi_source_events": len(multi),
            "multi_source_examples": multi[:4]}


def consistency(snap, rows):
    """Os contadores que a interface exibe (stats e status das fontes) batem com as linhas retornadas?"""
    st = snap["result"]["stats"]
    by_src = Counter(r["source_id"] for r in rows)
    errs = []
    if st["total"] != len(rows):
        errs.append(f"total {st['total']} != linhas {len(rows)}")
    for c in snap["result"]["categories"]:
        if st["by_category"].get(c["id"], 0) != len(c["items"]):
            errs.append(f"categoria {c['id']}")
    if dict(by_src) != {k: v for k, v in st["by_source"].items() if v}:
        errs.append("por fonte (stats)")
    for s in snap["sources"]:
        if s["results"] != by_src.get(s["id"], 0):
            errs.append(f"status da fonte {s['id']}: {s['results']} != {by_src.get(s['id'], 0)}")
    return {"ok": not errs, "errors": errs[:5]}


def check(snap, d0, d1):
    res = snap["result"]
    rows = [r | {"cat": c["id"]} for c in res["categories"] for r in c["items"]]
    out_of_range = [r for r in rows if not (d0.isoformat() <= (r["published"] or "")[:10] <= d1.isoformat())]
    urls = Counter(url_key(r["url"]) for r in rows)
    titles = Counter((r["source_id"], fold(r["title"])) for r in rows)
    return {
        "per_category": {c["id"]: len(c["items"]) for c in res["categories"]},
        "total": len(rows),
        "out_of_range": [(r["title"], r["published"]) for r in out_of_range],
        "dup_urls": sum(v - 1 for v in urls.values() if v > 1),
        "dup_titles_same_source": sum(v - 1 for v in titles.values() if v > 1),
        "link_status": dict(Counter(r["link_status"] or "—" for r in rows)),
        "date_kinds": dict(Counter(r["date_kind"] for r in rows)),
        "translated": sum(1 for r in rows if r["title_original"]),
        "translation_samples": [(r["title_original"], r["title"]) for r in rows if r["title_original"]][:6],
        "per_source": dict(Counter(r["source_id"] for r in rows)),
        "event_location": dict(Counter(r["event_label"] for r in rows)),
        "event_basis": dict(Counter(r["event_basis"] or "—" for r in rows)),
        "event_countries": dict(Counter(c for r in rows for c in (r["event_countries"] if r["event_label"] == "country" else [r["event_label"].upper()]))),
        "event_samples": [(r["title"][:90], r["source"], r["event_label"], r["event_countries"], r["event_basis"])
                          for r in rows if r["event_label"] != "nd"][:8],
        "dedup": semantic_dups(rows),
        "consistency": consistency(snap, rows),
        "sources": {s["id"]: {"state": s["state"], "label": s.get("label", ""), "candidates": s["candidates"],
                              "in_range": s["in_range"], "relevant": s["relevant"], "items": s["results"],
                              "collectors": {k: (v.get("items") if v.get("ok") else "ERRO: " + str(v.get("error"))[:90])
                                             for k, v in s.get("collectors", {}).items()},
                              **({"error": s["error"]} if s.get("error") else {})}
                    for s in snap["sources"]},
        "elapsed": res["stats"]["elapsed"],
        "timings": res["stats"]["timings"],
        "top": {c["id"]: [(r["title"], r["source"], r["published"][:10]) for r in c["items"][:5]] for c in res["categories"]},
    }


async def main():
    ref = date.fromisoformat(sys.argv[1])
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else "validacao.json"
    cfg = get_config()
    cfg.settings["engine"]["validate_links_scope"] = "all"   # mede a validade de todos os links exibidos
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else list(cfg.countries)
    windows = {"recente_7d": (ref - timedelta(days=6), ref),
               "historico_3d": (ref - timedelta(days=37), ref - timedelta(days=35))}
    report = {}
    runs = [(cc, w) for cc in only for w in windows] + ([("ALL", "recente_7d")] if "--only" not in sys.argv else [])
    for cc, wname in runs:
        srcs = [s.id for s in cfg.sources.values() if s.country == cc or cc == "ALL"]
        d0, d1 = windows[wname]
        if True:
            t = time.time()
            job = SearchJob({"date_from": d0, "date_to": d1, "sources": srcs, "categories": list(cfg.categories)})
            await job.run()
            r = check(job.snapshot(), d0, d1)
            r["window"] = [d0.isoformat(), d1.isoformat()]
            report[f"{cc}:{wname}"] = r
            print(f"{cc} {wname} {d0}..{d1}: total={r['total']} {r['per_category']} fora_do_intervalo={len(r['out_of_range'])} "
                  f"dup_url={r['dup_urls']} dup_sem={r['dedup']['near_identical_pairs']} consist={r['consistency']['ok']} "
                  f"local={r['event_location']} links={r['link_status']} {time.time() - t:.0f}s", flush=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    asyncio.run(main())
