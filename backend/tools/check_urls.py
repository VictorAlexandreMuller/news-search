"""Verifica URLs candidatas (feeds/sitemaps/APIs): status, robots.txt (grupo '*'), contagem e datas.

Uso: python tools/check_urls.py url1 url2 ...
"""
import asyncio
import gzip
import re
import sys
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, __file__.rsplit("tools", 1)[0])
from app.robots import Robots  # noqa: E402  mesmo analisador RFC 9309 do motor

UA = "Mozilla/5.0 (compatible; NewsIntelPilot/0.1; research prototype)"
ROBOTS: dict[str, Robots | None] = {}


async def robots_ok(c, url):
    p = urlsplit(url)
    key = f"{p.scheme}://{p.netloc}"
    if key not in ROBOTS:
        try:
            r = await c.get(key + "/robots.txt")
            ok = r.status_code < 500 and r.status_code != 429
            ROBOTS[key] = Robots(r.text if r.status_code < 300 else "", "NewsIntelPilot") if ok else None
        except Exception:  # noqa: BLE001  inacessível => proibição completa (RFC 9309)
            ROBOTS[key] = None
    rb = ROBOTS[key]
    if rb is None:
        return False
    m = rb.match(url)
    return m is None or m.allow


async def check(c, url):
    ok = await robots_ok(c, url)
    try:
        r = await c.get(url)
        body = r.content
        if body[:2] == b"\x1f\x8b":
            body = gzip.decompress(body)
        t = body.decode("utf-8", "replace")
        n_item = len(re.findall(r"<(item|entry)[\s>]", t))
        n_url = len(re.findall(r"<url>", t))
        n_sm = len(re.findall(r"<sitemap>", t))
        dates = re.findall(r"<(?:pubDate|news:publication_date|lastmod|published|updated)>([^<]{8,40})<", t)
        ds = sorted(d[:16] for d in dates if re.match(r"\d{4}", d))
        jdates = re.findall(r'"date(?:_gmt)?":"([^"]+)"', t)
        info = f"items={n_item} urls={n_url} sitemaps={n_sm} json_dates={len(jdates)}"
        rng = f"{ds[0]}..{ds[-1]}" if ds else (dates[0][:30] + ".." + dates[-1][:30] if dates else "")
        print(f"[{r.status_code}] robots={'Y' if ok else 'N'} {url}\n    {info} {rng} final={r.url if str(r.url)!=url else ''}")
        if n_sm and len(sys.argv) > 1 and "-v" in sys.argv:
            for loc in re.findall(r"<loc>([^<]+)</loc>", t)[:6]:
                print("      ", loc)
    except Exception as e:  # noqa: BLE001
        print(f"[ERR] robots={'Y' if ok else 'N'} {url} {e!r}"[:200])


async def main(urls):
    async with httpx.AsyncClient(headers={"User-Agent": UA}, timeout=20, follow_redirects=True) as c:
        await asyncio.gather(*(check(c, u) for u in urls))


if __name__ == "__main__":
    asyncio.run(main([a for a in sys.argv[1:] if a != "-v"]))
