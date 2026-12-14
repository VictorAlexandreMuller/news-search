"""Coletores de índices externos gratuitos:
- google_news: RSS de busca do Google News com operadores site:/after:/before: (histórico por intervalo).
  Os links são redirecionamentos do Google News; o motor tenta resolvê-los para a URL original
  cruzando títulos com sitemaps/GDELT/RSS da mesma fonte.
- gdelt: GDELT DOC 2.0 API (últimos ~3 meses). seendate é data de INDEXAÇÃO: nunca usada como publicação."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timedelta
from datetime import time as dtime
from urllib.parse import quote_plus, urlsplit

import feedparser

from ..config import Source
from ..net import K_CONTENT, K_TEMP, FetchError, http_error
from ..textutil import clean_text, date_from_url, parse_dt, slug_text, strip_source_suffix
from .base import Candidate, Ctx

GN_RSS = "https://news.google.com/rss/search?q={q}&{edition}"


def _gn_queries(ctx: Ctx, src: Source) -> list[str]:
    budget = ctx.cfg.settings["collectors"]["google_news"]["max_queries_per_source"]
    days = (ctx.date_to - ctx.date_from).days + 1
    windows = [(ctx.date_from, ctx.date_to)]
    if src.volume == "high" and days > 3:
        mid = ctx.date_from + timedelta(days=days // 2)
        windows = [(ctx.date_from, mid - timedelta(days=1)), (mid, ctx.date_to)]
    qs = []

    def q(extra: str, a, b):
        after, before = a - timedelta(days=1), b + timedelta(days=1)
        return f"site:{src.site} {extra} after:{after.isoformat()} before:{before.isoformat()}".replace("  ", " ")

    for a, b in windows:
        qs.append(q("", a, b))
    if src.volume in ("high", "medium"):
        for cid in ctx.categories:
            cat = ctx.cfg.categories.get(cid)
            terms = (cat.google_news_terms.get(src.lang) if cat else None) or []
            if terms:
                ors = " OR ".join(f'"{t}"' if " " in t else t for t in terms)
                qs.append(q(f"({ors})", ctx.date_from, ctx.date_to))
    return qs[:budget]


async def collect_google_news(ctx: Ctx, params: dict) -> list[Candidate]:
    if not ctx.cfg.settings["collectors"]["google_news"]["enabled"]:
        return []
    src = ctx.source
    out: list[Candidate] = []

    async def one(query: str):
        url = GN_RSS.format(q=quote_plus(query), edition=src.gn_edition)
        r = await ctx.fetcher.get(url, ttl=ctx.ttl_range)  # robots.txt sempre verificado
        if r.status != 200:
            raise http_error(r.status, "Google News")
        feed = feedparser.parse(r.body)
        for e in feed.entries:
            s = e.get("source") or {}
            host = urlsplit(s.get("href", "")).hostname or ""
            if not src.owns_host(host):
                continue
            title = strip_source_suffix(clean_text(e.get("title"), 300), [s.get("title", ""), src.name, src.site])
            dt = parse_dt(e.get("published"))
            link = e.get("link") or ""
            if title and dt and link.startswith("https://news.google.com/"):
                out.append(Candidate(src.id, link, title, dt, "gn", "google_news", original=False))
        return len(feed.entries)

    res = await asyncio.gather(*(one(q) for q in _gn_queries(ctx, src)), return_exceptions=True)
    errs = [x for x in res if isinstance(x, Exception)]
    for x in errs:
        ctx.errors.append(str(x)[:200])
    if errs and len(errs) == len(res):
        raise FetchError("Google News indisponível")
    if any(n == 100 for n in res if isinstance(n, int)):
        ctx.notes.append("Google News saturado (100 itens) em alguma consulta")
    return out


_gdelt_lock = asyncio.Lock()
_gdelt_last = 0.0
_gdelt_pause_until = 0.0
GDELT_API = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_MAX = 250  # máximo de registros por consulta (documentação da DOC 2.0 API)


async def _gdelt_query(ctx: Ctx, query: str, start: datetime, end: datetime) -> list[dict]:
    """Uma consulta ArtList. Respeita o intervalo mínimo entre requisições (a GDELT pede no máximo 1 a cada 5 s
    por IP) com um bloqueio global. Em 429 ou conexão derrubada, espera e tenta mais uma vez; se persistir, a
    GDELT entra em pausa (cooldown) e as consultas seguintes falham de imediato, sem insistir."""
    global _gdelt_last, _gdelt_pause_until
    gcfg = ctx.cfg.settings["collectors"]["gdelt"]
    if time.time() < _gdelt_pause_until:
        raise FetchError(f"GDELT em pausa por limite de taxa (retoma em {int(_gdelt_pause_until - time.time())} s)",
                         K_TEMP)
    url = (f"{GDELT_API}?query={quote_plus(query)}&mode=artlist&format=json&maxrecords={GDELT_MAX}&sort=hybridrel"
           f"&startdatetime={start:%Y%m%d%H%M%S}&enddatetime={end:%Y%m%d%H%M%S}")
    r, err = None, None
    for attempt in range(gcfg.get("attempts", 1)):
        async with _gdelt_lock:
            wait = gcfg["min_interval_seconds"] * (1 + 1.5 * attempt) - (time.time() - _gdelt_last)
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                r, err = await ctx.fetcher.get(url, ttl=ctx.ttl_range, retries=0), None
            except FetchError as e:
                if getattr(e, "kind", "") != K_TEMP:
                    raise
                r, err = None, e
            finally:
                _gdelt_last = time.time()
        if r is not None and r.status != 429:
            break
    if r is None or r.status == 429:
        _gdelt_pause_until = time.time() + gcfg.get("pause_after_limit_seconds", 600)
        if r is None:
            raise err
    if r.status != 200:
        raise http_error(r.status, "GDELT" + (" (limite de taxa)" if r.status == 429 else ""))
    try:
        data = json.loads(r.body)
    except ValueError as e:  # a API responde mensagens de erro em texto (ex.: consulta inválida)
        raise FetchError(f"GDELT: {r.text[:100]}", K_CONTENT) from e
    return data.get("articles", []) or []


async def collect_gdelt(ctx: Ctx, sources: list[Source], budget: list[int] | None = None) -> list[Candidate]:
    """Consulta GDELT DOC 2.0 (últimos ~3 meses) para as fontes de um país, numa única expressão de domínios.
    Se a consulta satura (250 registros), o período é dividido ao meio e consultado de novo, enquanto houver
    orçamento de consultas (compartilhado pela pesquisa) — cada consulta custa >= 5 s por causa do limite."""
    gcfg = ctx.cfg.settings["collectors"]["gdelt"]
    if not gcfg["enabled"] or not sources:
        return []
    if (datetime.now(ctx.tz).date() - ctx.date_from).days > 88:
        ctx.notes.append("GDELT DOC API cobre apenas ~3 meses")
        return []
    budget = budget if budget is not None else [gcfg.get("max_queries_per_search", 8)]
    doms = " OR ".join(f"domain:{s.site}" for s in sources)
    query = f"({doms})" if len(sources) > 1 else doms
    windows = [(ctx.start_utc, min(ctx.end_utc, datetime.now(ctx.start_utc.tzinfo)))]
    arts, first_err = {}, None
    while windows and budget[0] > 0:
        a, b = windows.pop(0)
        budget[0] -= 1
        try:
            got = await _gdelt_query(ctx, query, a, b)
        except FetchError as e:
            first_err = first_err or e
            if time.time() < _gdelt_pause_until:
                break  # limite de taxa persistente: não insiste
            continue
        for x in got:
            arts.setdefault(str(x.get("url") or ""), x)
        if len(got) >= GDELT_MAX and (b - a) > timedelta(hours=12):
            mid = a + (b - a) / 2
            windows += [(a, mid), (mid, b)]
    if windows:
        ctx.notes.append(f"GDELT: orçamento de consultas esgotado ({len(windows)} janelas não consultadas)")
    if not arts and first_err:
        raise first_err
    out = []
    for u, a in arts.items():
        host = urlsplit(u).hostname or ""
        src = next((s for s in sources if s.owns_host(host)), None)
        title = clean_text(a.get("title"), 300)
        if src and title and u.startswith("http"):
            ud = date_from_url(u)
            if ud:  # data de publicação contida na URL (precisão de dia)
                dt, kind = datetime.combine(ud, dtime(12, 0), ctx.tz), "url"
            else:   # seendate = indexação: exige verificação posterior (metadados da página)
                dt, kind = parse_dt(a.get("seendate")), "indexed"
            out.append(Candidate(src.id, u, title, dt, kind, "gdelt", slug=slug_text(u)))
    return out
