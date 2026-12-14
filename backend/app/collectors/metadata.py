"""Extração autorizada de metadados de artigos (respeita robots.txt): JSON-LD (Schema.org
NewsArticle/Article) e OpenGraph. Só lê campos estruturados — nenhum texto do corpo é usado."""
from __future__ import annotations

import json
import re

from ..net import FetchError, Fetcher
from ..store import get_store
from ..textutil import clean_text, parse_dt

LD = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
ARTICLE_TYPES = {"newsarticle", "article", "reportagenewsarticle", "blogposting", "analysisnewsarticle",
                 "opinionnewsarticle", "backgroundnewsarticle", "liveblogposting"}


def _meta(html: str, *names: str) -> str:
    for n in names:
        m = re.search(rf'<meta[^>]+(?:property|name|itemprop)=["\']{re.escape(n)}["\'][^>]*content=["\']([^"\']+)', html, re.I) \
            or re.search(rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name|itemprop)=["\']{re.escape(n)}["\']', html, re.I)
        if m:
            return m.group(1)
    return ""


def _walk(obj):
    if isinstance(obj, list):
        for x in obj:
            yield from _walk(x)
    elif isinstance(obj, dict):
        yield obj
        for k in ("@graph", "mainEntity"):
            if k in obj:
                yield from _walk(obj[k])


def extract(html: str) -> dict:
    out = {"title": "", "published": None, "modified": None, "type": ""}
    for block in LD.findall(html)[:8]:
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for o in _walk(data):
            t = o.get("@type")
            types = {str(x).lower() for x in (t if isinstance(t, list) else [t])}
            if types & ARTICLE_TYPES:
                out["title"] = out["title"] or clean_text(o.get("headline") or o.get("name"), 300)
                out["published"] = out["published"] or o.get("datePublished")
                out["modified"] = out["modified"] or o.get("dateModified")
                out["type"] = next(iter(types & ARTICLE_TYPES))
    if not out["title"]:
        out["title"] = clean_text(_meta(html, "og:title", "twitter:title"), 300)
    if not out["published"]:
        out["published"] = _meta(html, "article:published_time", "datePublished", "pubdate", "publishdate",
                                 "date", "DC.date.issued", "sailthru.date", "parsely-pub-date") or None
    if not out["modified"]:
        out["modified"] = _meta(html, "article:modified_time", "dateModified") or None
    return out


async def fetch_meta(fetcher: Fetcher, url: str, date_regex: str | None = None) -> dict | None:
    """date_regex (opcional, por fonte): padrão cujo grupo 1 é a data de publicação exibida na página,
    para sites sem JSON-LD/meta de publicação preenchidos."""
    store = get_store()
    hit = store.meta_get(url)
    if hit is not None and (hit.get("published") or not date_regex):
        return hit or None
    try:
        r = await fetcher.get(url, max_bytes=1_500_000, retries=1)
    except FetchError as e:
        return {"error": str(e)[:120]}
    if r.status != 200:
        return {"error": f"HTTP {r.status}", "status": r.status}
    m = extract(r.text)
    if not m["published"] and date_regex:
        mm = re.search(date_regex, r.text)
        if mm:
            m["published"] = mm.group(1).replace("\\u002D", "-").replace("\\u002d", "-")
    raw = str(m["published"] or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        raw += "T12:00:00"  # só data: meio-dia UTC preserva o dia civil nos fusos das Américas/Europa/África
    dt = parse_dt(raw)
    payload = {"title": m["title"], "published": dt.isoformat() if dt else None, "type": m["type"],
               "final_url": r.url, "status": r.status}
    store.meta_put(url, payload)
    return payload
