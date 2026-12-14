"""Coletor WordPress REST API pública (/wp-json/wp/v2/posts): histórico completo por intervalo
de datas, com título e data de publicação (date_gmt)."""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from ..net import K_CONTENT, FetchError, http_error
from ..textutil import clean_text, parse_dt, slug_text
from .base import Candidate, Ctx


def _windows(ctx: Ctx, max_windows: int = 14):
    """Divide o intervalo em janelas (uma por dia até 14 dias) para amostrar todo o período."""
    days = (ctx.date_to - ctx.date_from).days + 1
    step = max(1, -(-days // max_windows))
    d = ctx.date_from - timedelta(days=1)  # margem: 'after/before' do WP usam o fuso do site
    end = ctx.date_to + timedelta(days=1)
    while d <= end:
        e = min(d + timedelta(days=step), end + timedelta(days=1))
        yield d, e
        d = e


async def collect_wp(ctx: Ctx, params: dict) -> list[Candidate]:
    src = ctx.source
    base = params["base"].rstrip("/")
    site_tz = ZoneInfo(ctx.cfg.countries[src.country].timezone)
    pages = 2 if src.volume == "high" else 1
    out: list[Candidate] = []

    async def fetch(after, before, page):
        q = urlencode({"after": f"{after.isoformat()}T00:00:00", "before": f"{before.isoformat()}T00:00:00",
                       "per_page": 100, "page": page, "orderby": "date", "order": "desc",
                       "_fields": "date,date_gmt,link,title"})
        url = f"{base}/wp-json/wp/v2/posts?{q}"
        r = await ctx.fetcher.get(url, ttl=ctx.ttl_for_day(before - timedelta(days=1)))
        if r.status == 400 and page > 1:
            return []
        if r.status != 200:
            raise http_error(r.status, "WP API")
        try:
            data = json.loads(r.body)
        except ValueError as e:
            raise FetchError("WP API resposta não-JSON", K_CONTENT) from e
        if not isinstance(data, list):
            raise FetchError("WP API formato inesperado", K_CONTENT)
        return data

    async def window(after, before):
        items = []
        for page in range(1, pages + 1):
            data = await fetch(after, before, page)
            items.extend(data)
            if len(data) < 100:
                break
        return items

    res = await asyncio.gather(*(window(a, b) for a, b in _windows(ctx)), return_exceptions=True)
    for chunk in res:
        if isinstance(chunk, Exception):
            ctx.errors.append(str(chunk)[:200])
            continue
        for p in chunk:
            if not isinstance(p, dict):
                continue
            link = str(p.get("link") or "")
            t = p.get("title")
            title = clean_text(t.get("rendered") if isinstance(t, dict) else t, 300)
            dt = parse_dt(p.get("date_gmt"), timezone.utc) if p.get("date_gmt") else parse_dt(p.get("date"), site_tz)
            if link.startswith("http") and title and dt:
                out.append(Candidate(src.id, link, title, dt, "published", "wp_api", slug=slug_text(link)))
    if res and all(isinstance(x, Exception) for x in res):
        raise FetchError(ctx.errors[-1] if ctx.errors else "WP API falhou", getattr(res[0], "kind", "temporária"))
    return out
