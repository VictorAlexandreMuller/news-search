"""Coleta incremental OPCIONAL: consulta as fontes para os últimos dias e grava no arquivo local (SQLite, tabela
`article`) toda notícia com título e data de publicação — inclusive as que nenhuma pesquisa pediu. Com execuções
periódicas, o sistema passa a ter histórico próprio para fontes que só oferecem feeds/sitemaps recentes
(ex.: Espanha). Também aquece os caches de embeddings e tradução.

Uso (em backend/):  python -m tools.collect [--days 2] [--countries BR,ES] [--stats]
Agendamento (Windows, opcional, a cada 6 h):
  schtasks /Create /SC HOURLY /MO 6 /TN NewsIntelColeta /TR "powershell -File <raiz>\\collect.ps1"
"""
import argparse
import asyncio
import time
from datetime import datetime, timedelta

from app.config import get_config
from app.engine.search import SearchJob
from app.store import get_store


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--countries", default="")
    ap.add_argument("--stats", action="store_true", help="só mostra o conteúdo do arquivo local")
    a = ap.parse_args()
    cfg = get_config()
    store = get_store()
    if not a.stats:
        today = datetime.now(cfg.tz).date()
        cc = [c for c in a.countries.split(",") if c]
        srcs = [s.id for s in cfg.sources.values() if not cc or s.country in cc]
        cfg.settings["engine"]["validate_links"] = False
        before = sum(n for _, n, _, _ in store.archive_stats())
        t = time.time()
        job = SearchJob({"date_from": today - timedelta(days=a.days - 1), "date_to": today, "sources": srcs,
                         "categories": list(cfg.categories)})
        asyncio.run(job.run())
        after = sum(n for _, n, _, _ in store.archive_stats())
        print(f"coleta {today - timedelta(days=a.days - 1)}..{today}: {len(srcs)} fontes, "
              f"{after - before} notícias novas no arquivo ({after} no total), {time.time() - t:.0f}s")
    for sid, n, d0, d1 in store.archive_stats():
        print(f"  {sid:<18} {n:>6}  {d0} … {d1}")


if __name__ == "__main__":
    main()
