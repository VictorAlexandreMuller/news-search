"""Sondagem de fontes: verifica domínio, robots.txt, sitemaps, feeds RSS e WP REST API.

Uso: python tools/probe_sources.py domain1 [domain2 ...]  ->  imprime JSON por domínio.
Serve para validar novas fontes antes de cadastrá-las em config/sources.yaml.
"""
import asyncio
import json
import sys

import httpx

UA = "Mozilla/5.0 (compatible; NewsIntelPilot/0.1; research prototype)"
FEED_PATHS = ["/feed/", "/rss", "/rss.xml", "/feed", "/index.xml"]


async def get(c, url):
    try:
        r = await c.get(url)
        return r.status_code, r.headers.get("content-type", ""), r.text[:4000], str(r.url)
    except Exception as e:  # noqa: BLE001
        return None, "", repr(e)[:120], url


async def probe(c, domain):
    base = f"https://{domain}"
    out = {"domain": domain}
    st, ct, body, final = await get(c, base + "/")
    out["home"] = [st, final]
    st, ct, body, _ = await get(c, base + "/robots.txt")
    out["robots"] = st
    if st == 200:
        out["sitemaps"] = [l.split(":", 1)[1].strip() for l in body.splitlines() if l.lower().startswith("sitemap:")][:8]
        out["disallow_all"] = any(l.strip().lower() == "disallow: /" for l in body.splitlines())
    st, ct, body, _ = await get(c, base + "/wp-json/wp/v2/posts?per_page=1&_fields=date,link,title")
    out["wp_api"] = [st, body[:160] if st == 200 else ""]
    feeds = []
    for p in FEED_PATHS:
        st, ct, body, final = await get(c, base + p)
        if st == 200 and ("<rss" in body or "<feed" in body):
            feeds.append(final)
            break
    out["feeds"] = feeds
    return out


async def main(domains):
    async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=15, follow_redirects=True) as c:
        res = await asyncio.gather(*(probe(c, d) for d in domains))
    for r in res:
        print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
