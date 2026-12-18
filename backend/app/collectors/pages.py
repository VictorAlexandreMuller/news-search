"""html_links: páginas de listagem públicas do próprio veículo ("últimas", seções) -> links de artigos ->
metadados estruturados de cada artigo (JSON-LD/OpenGraph: título e datePublished).

Para veículos sem RSS/sitemap/API, mas com listagens permitidas pelo robots.txt (ex.: HBR "The Latest").
Nada do HTML é interpretado além de atributos href e dos campos estruturados dos artigos.
params: urls (modelos com {page}), pages (máx. de páginas), include (regex da URL de artigo), max_links."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urljoin

from ..net import FetchError, K_CONTENT, http_error
from ..textutil import parse_dt, slug_text, strip_source_suffix
from .base import Candidate, Ctx
from .metadata import fetch_meta

HREF = re.compile(r'href="([^"#]{2,400})"')
YM = re.compile(r"/(20\d\d)/(\d\d)/")


async def collect_html_links(ctx: Ctx, params: dict) -> list[Candidate]:
    src = ctx.source
    inc = re.compile(params["include"])
    pages = int(params.get("pages", 1))
    max_links = int(params.get("max_links", 120))
    first_ym = (ctx.date_from.year, ctx.date_from.month)
    last_ym = (ctx.date_to.year, ctx.date_to.month)
    seen: set[str] = set()
    out: list[Candidate] = []
    for tpl in params["urls"]:
        for page in range(1, pages + 1):
            url = tpl.replace("{page}", str(page))
            r = await ctx.fetcher.get(url, ttl=ctx.ttl_recent)
            if r.status != 200:
                if page == 1:
                    raise http_error(r.status, f"listagem {url}")
                break
            links = []
            for h in HREF.findall(r.text):
                u = urljoin(url, h.replace("&amp;", "&")).split("?")[0]
                if u in seen or not inc.search(u) or not src.owns_host(u.split("/")[2]):
                    continue
                seen.add(u)
                m = YM.search(u)
                if m and not (first_ym <= (int(m.group(1)), int(m.group(2))) <= last_ym):
                    continue  # mês na URL fora do período: não lê a página
                links.append(u)
            if not links and page > 1:
                break
            metas = await asyncio.gather(*(fetch_meta(ctx.fetcher, u, src.meta_date_regex, tz=ctx.cfg.source_tz(src)) for u in links))
            oldest = None
            for u, m in zip(links, metas):
                if not m or m.get("error"):
                    continue
                dt = parse_dt(m.get("published"))
                title = strip_source_suffix(m.get("title") or "", [src.name, src.site])
                if dt and title:
                    out.append(Candidate(src.id, u, title, dt, "published", "html_links", slug=slug_text(u)))
                    d = dt.astimezone(ctx.tz).date()
                    oldest = d if oldest is None or d < oldest else oldest
            if len(seen) >= max_links or (oldest and oldest < ctx.date_from):
                break  # listagem já passou do início do período
    if not seen:
        raise FetchError("listagem sem links de artigos", K_CONTENT)
    return out
