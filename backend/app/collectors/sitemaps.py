"""Coletores de sitemaps XML:
- news_sitemap: Google News sitemaps (≈48 h, com news:title e news:publication_date); aceita sitemapindex.
- sitemap_archive: sitemaps de arquivo por dia/mês gerados a partir de um modelo de URL
  (cobertura histórica). Títulos ausentes são obtidos depois via metadados da página.
Parsing por expressões regulares sobre texto (sem resolução de entidades externas: imune a XXE)."""
from __future__ import annotations

import asyncio
import calendar
import gzip
import re
from datetime import date, datetime, time, timedelta

from ..net import FetchError, http_error
from ..textutil import clean_text, date_from_url, parse_dt, slug_text
from .base import Candidate, Ctx

URL_BLOCK = re.compile(r"<url>(.*?)</url>", re.S | re.I)
SM_BLOCK = re.compile(r"<sitemap>(.*?)</sitemap>", re.S | re.I)
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


def _tag(block: str, name: str) -> str:
    m = re.search(rf"<(?:\w+:)?{name}>\s*(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?\s*</(?:\w+:)?{name}>", block, re.S | re.I)
    return m.group(1).strip() if m else ""


def _decode(body: bytes, ctype: str = "") -> str:
    """Respeita a codificação declarada (XML prolog ou cabeçalho HTTP); padrão UTF-8 com fallback cp1252."""
    if body[:2] == b"\x1f\x8b":
        try:
            body = gzip.decompress(body)
        except OSError:
            return ""
    m = re.match(rb'^\s*<\?xml[^>]*encoding=["\']([A-Za-z0-9_-]+)', body[:200])
    enc = m.group(1).decode() if m else (ctype.split("charset=")[-1].split(";")[0].strip() if "charset=" in ctype else "utf-8")
    try:
        return body.decode(enc)
    except (LookupError, UnicodeDecodeError):
        try:
            return body.decode("utf-8")
        except UnicodeDecodeError:
            return body.decode("cp1252", "replace")


def parse_sitemap(text: str) -> tuple[list[dict], list[tuple[str, str]]]:
    """Retorna (urls, [(sitemap_filho, lastmod)])."""
    children = [(_tag(b, "loc").replace("&amp;", "&"), _tag(b, "lastmod")) for b in SM_BLOCK.findall(text)]
    urls = []
    for b in URL_BLOCK.findall(text):
        loc = _tag(b, "loc").replace("&amp;", "&")
        if not loc.startswith("http"):
            continue
        urls.append({"loc": loc, "lastmod": _tag(b, "lastmod"), "pub": _tag(b, "publication_date"),
                     "title": clean_text(_tag(b, "title"), 300)})
    return urls, [c for c in children if c[0].startswith("http")]


def _to_candidates(ctx: Ctx, urls: list[dict], via: str, bucket: date | None = None) -> list[Candidate]:
    src = ctx.source
    out = []
    noon = time(12, 0)
    for u in urls:
        loc = u["loc"]
        if not src.owns_host(re.sub(r"^https?://([^/]+).*", r"\1", loc)):
            continue
        dt, kind = parse_dt(u["pub"]), "published"
        if dt is None:
            ud = date_from_url(loc)
            if ud:
                dt, kind = datetime.combine(ud, noon, ctx.tz), "url"
            elif bucket:
                dt, kind = datetime.combine(bucket, noon, ctx.tz), "bucket"
            else:
                dt, kind = parse_dt(u["lastmod"]), "lastmod"
        out.append(Candidate(src.id, loc, u["title"], dt, kind if dt else "", via, slug=slug_text(loc)))
    return out


async def collect_news_sitemap(ctx: Ctx, params: dict) -> list[Candidate]:
    """Sitemaps simples ou índices. params: urls, include (regex de URL de artigo),
    child_include (regex de sitemaps-filhos). Filhos com lastmod anterior ao período são ignorados."""
    out: list[Candidate] = []
    inc = re.compile(params["include"]) if params.get("include") else None
    cinc = re.compile(params["child_include"]) if params.get("child_include") else None
    floor = ctx.start_utc - timedelta(days=2)

    child_ttl = float(params.get("child_ttl", ctx.ttl_recent))

    async def one(url: str, depth: int = 0):
        r = await ctx.fetcher.get(url, ttl=ctx.ttl_recent if depth == 0 else child_ttl)
        if r.status != 200:
            raise http_error(r.status, f"sitemap {url}")
        urls, children = parse_sitemap(_decode(r.body, r.ctype))
        if inc:
            urls = [u for u in urls if inc.search(u["loc"])]
        out.extend(_to_candidates(ctx, urls, "news_sitemap"))
        sel = []
        for loc, lm in children:
            dt = parse_dt(lm)
            if (cinc and not cinc.search(loc)) or (dt and dt < floor):
                continue
            sel.append(loc)
        if sel and depth == 0:
            res = await asyncio.gather(*(one(c, 1) for c in sel[:40]), return_exceptions=True)
            for x in res:
                if isinstance(x, Exception):
                    ctx.errors.append(str(x)[:200])

    res = await asyncio.gather(*(one(u) for u in params.get("urls", [])), return_exceptions=True)
    errs = [x for x in res if isinstance(x, Exception)]
    for x in errs:
        ctx.errors.append(str(x)[:200])
    if errs and len(errs) == len(res):
        raise FetchError(f"todos os sitemaps falharam: {errs[0]}", getattr(errs[0], "kind", "temporária"))
    return out


def _fill(template: str, d: date, part: int = 1) -> str:
    return (template.replace("{Y}", f"{d.year}").replace("{m}", f"{d.month:02d}").replace("{d}", f"{d.day:02d}")
            .replace("{mn}", f"{d.month}").replace("{monthname}", MONTHS[d.month - 1]).replace("{part}", str(part)))


async def collect_sitemap_archive(ctx: Ctx, params: dict) -> list[Candidate]:
    tpls = params["templates"] if "templates" in params else [params["template"]]
    res = await asyncio.gather(*(_archive(ctx, params, t) for t in tpls), return_exceptions=True)
    out = []
    for x in res:
        if isinstance(x, Exception):
            ctx.errors.append(str(x)[:200])
        else:
            out.extend(x)
    if res and all(isinstance(x, Exception) for x in res):
        raise FetchError(f"sitemaps de arquivo indisponíveis: {res[0]}", getattr(res[0], "kind", "temporária"))
    return out


async def _archive(ctx: Ctx, params: dict, tpl: str) -> list[Candidate]:
    gran = params.get("granularity", "day")
    max_parts = ctx.cfg.settings["collectors"]["sitemap"]["max_parts_per_day"] if "{part}" in tpl else 1
    cap = ctx.cfg.settings["collectors"]["sitemap"]["max_urls_per_source"]
    if gran == "day":
        periods = ctx.days()
    else:
        periods, d = [], ctx.date_from.replace(day=1)
        while d <= ctx.date_to:
            periods.append(d)
            d = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    out: list[Candidate] = []

    async def period(d: date):
        last = d if gran == "day" else d.replace(day=calendar.monthrange(d.year, d.month)[1])
        ttl = ctx.ttl_for_day(last)
        got = []
        for part in range(1, max_parts + 1):
            url = _fill(tpl, d, part)
            r = await ctx.fetcher.get(url, ttl=ttl)
            if r.status != 200:
                if part == 1:
                    raise http_error(r.status, f"sitemap arquivo {url}")
                break
            urls, _ = parse_sitemap(_decode(r.body, r.ctype))
            if not urls:
                break
            got.extend(_to_candidates(ctx, urls, "sitemap_archive", bucket=d if gran == "day" else None))
        return got

    res = await asyncio.gather(*(period(d) for d in periods), return_exceptions=True)
    for x in res:
        if isinstance(x, Exception):
            ctx.errors.append(str(x)[:200])
        else:
            out.extend(x)
    if res and all(isinstance(x, Exception) for x in res):
        raise FetchError(f"sitemaps de arquivo indisponíveis: {res[0]}", getattr(res[0], "kind", "temporária"))
    return out[:cap] if len(out) > cap else out
