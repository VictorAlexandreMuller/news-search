"""Coletor RSS/Atom genérico (feedparser sobre bytes já baixados: nenhum acesso de rede próprio)."""
from __future__ import annotations

import asyncio
import calendar
from datetime import datetime, timezone

import feedparser

from ..net import K_CONTENT, FetchError, http_error
from ..textutil import clean_text, parse_dt, slug_text
from .base import Candidate, Ctx


def _dt(entry, key) -> datetime | None:
    st = entry.get(f"{key}_parsed")
    if st:
        try:
            return datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
        except (OverflowError, ValueError):
            pass
    return parse_dt(entry.get(key))


async def collect_rss(ctx: Ctx, params: dict) -> list[Candidate]:
    src = ctx.source
    out: list[Candidate] = []

    async def one(url: str):
        r = await ctx.fetcher.get(url, ttl=ctx.ttl_recent)
        if r.status != 200:
            raise http_error(r.status, f"RSS {url}")
        feed = feedparser.parse(r.body)
        if not feed.entries:
            raise FetchError(f"RSS sem itens: {url}", K_CONTENT)
        for e in feed.entries:
            link = (e.get("link") or "").strip()
            title = clean_text(e.get("title"), 300)
            if not link.startswith("http") or not title:
                continue
            dt, kind = _dt(e, "published"), "published"
            if dt is None:
                dt, kind = _dt(e, "updated"), "updated"
            out.append(Candidate(src.id, link, title, dt, kind if dt else "", "rss", slug=slug_text(link)))

    res = await asyncio.gather(*(one(u) for u in params.get("urls", [])), return_exceptions=True)
    for x in res:
        if isinstance(x, Exception):
            ctx.errors.append(str(x)[:200])
    return out
