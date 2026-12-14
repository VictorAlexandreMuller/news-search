"""Cliente HTTP seguro: allowlist + bloqueio de IPs privados (anti-SSRF), robots.txt,
timeout, retry com backoff, limite de concorrência global/por host, limite de tamanho e cache."""
from __future__ import annotations

import asyncio
import ipaddress
import random
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from .config import get_config
from .robots import FRESH_SECONDS, STALE_MAX_SECONDS, Robots, Verdict, evaluate
from .store import get_store

ROBOTS_AGENT = "NewsIntelPilot"
TRANSIENT = {429, 500, 502, 503, 504}

# Natureza das falhas (usada para diferenciar o estado das fontes)
K_ROBOTS = "robots"          # restrição expressa no robots.txt
K_ACCESS = "acesso"          # bloqueio de acesso do veículo (401/403/451, WAF, captcha)
K_TEMP = "temporária"        # 429, 5xx, tempo esgotado, rede, robots.txt inacessível
K_POLICY = "política"        # allowlist / anti-SSRF do próprio sistema
K_NOTFOUND = "não encontrado"
K_CONTENT = "conteúdo"       # resposta sem o formato esperado


class FetchError(Exception):
    def __init__(self, msg: str = "", kind: str = K_TEMP):
        super().__init__(msg)
        self.kind = kind


class Blocked(FetchError):
    """Bloqueado por política (robots.txt, allowlist, IP privado)."""

    def __init__(self, msg: str = "", kind: str = K_POLICY):
        super().__init__(msg, kind)


def status_kind(status: int) -> str:
    if status in (401, 403, 451):
        return K_ACCESS
    if status in (404, 410):
        return K_NOTFOUND
    if status == 429 or status >= 500:
        return K_TEMP
    return K_CONTENT


def http_error(status: int, what: str) -> FetchError:
    return FetchError(f"{what} HTTP {status}", status_kind(status))


@dataclass
class Resp:
    url: str
    status: int
    ctype: str
    body: bytes
    cached: bool = False

    @property
    def text(self) -> str:
        enc = "utf-8"
        if "charset=" in self.ctype:
            enc = self.ctype.split("charset=")[-1].split(";")[0].strip() or "utf-8"
        try:
            return self.body.decode(enc, "replace")
        except LookupError:
            return self.body.decode("utf-8", "replace")


class Fetcher:
    def __init__(self):
        cfg = get_config()
        h = cfg.settings["http"]
        self.timeout = h["timeout_seconds"]
        self.retries = h["retries"]
        self.max_bytes = h["max_bytes"]
        self.per_host = h["per_host_concurrency"]
        self.allowed = cfg.allowed_hosts()
        self.store = get_store()
        self.client = httpx.AsyncClient(
            headers={"User-Agent": cfg.settings["user_agent"],
                     "Accept": "application/rss+xml, application/xml, text/xml, application/json, text/html;q=0.9, */*;q=0.5",
                     "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8,es;q=0.7"},
            timeout=httpx.Timeout(self.timeout, connect=10), follow_redirects=False,
            limits=httpx.Limits(max_connections=h["global_concurrency"] * 2, max_keepalive_connections=40),
        )
        self.global_sem = asyncio.Semaphore(h["global_concurrency"])
        self.host_sems: dict[str, asyncio.Semaphore] = {}
        self.host_limits = {"news.google.com": cfg.settings["collectors"]["google_news"]["concurrency"],
                            "api.gdeltproject.org": 1}
        for src in cfg.sources.values():
            if src.max_concurrency:
                for d in src.domains:
                    self.host_limits[d] = src.max_concurrency
        self._dns_ok: dict[str, tuple[bool, float]] = {}
        self._robots: dict[str, tuple] = {}
        self._robots_lock: dict[str, asyncio.Lock] = {}

    async def aclose(self):
        await self.client.aclose()

    # ---------------------------------------------------------------- segurança
    def host_allowed(self, host: str) -> bool:
        host = (host or "").lower().rstrip(".")
        return any(host == d or host.endswith("." + d) for d in self.allowed)

    async def _public_host(self, host: str) -> bool:
        hit = self._dns_ok.get(host)
        if hit and time.time() - hit[1] < 600:
            return hit[0]
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            ok = bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)
        except (OSError, ValueError):
            ok = False
        self._dns_ok[host] = (ok, time.time())
        return ok

    async def _check_url(self, url: str) -> None:
        p = urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
            raise Blocked(f"URL inválida: {url[:120]}")
        if p.port not in (None, 80, 443):
            raise Blocked(f"porta não permitida: {url[:120]}")
        if not self.host_allowed(p.hostname):
            raise Blocked(f"host fora da allowlist: {p.hostname}")
        if not await self._public_host(p.hostname):
            raise Blocked(f"host não público/irresolúvel: {p.hostname}")

    # ---------------------------------------------------------------- robots.txt (RFC 9309)
    async def _robots_for(self, origin: str) -> tuple[Robots | None, str, str]:
        if origin in self._robots:
            return self._robots[origin]
        lock = self._robots_lock.setdefault(origin, asyncio.Lock())
        async with lock:
            if origin in self._robots:
                return self._robots[origin]
            row = self.store.robots_get(origin)  # (status, body, fetched_at)
            if row and time.time() - row[2] < FRESH_SECONDS:
                res = self._robots_from(row[0], row[1], "")
            else:
                try:
                    r = await self.get(origin + "/robots.txt", robots=False, retries=1, max_bytes=512 * 1024)
                    status, body = r.status, r.text if 200 <= r.status < 300 else ""
                except Blocked as e:
                    status, body = -1, f"redirecionamento/host não permitido: {e}"
                except FetchError as e:
                    status, body = -2, str(e)
                if status >= 200 and status < 500 and status != 429:
                    self.store.robots_put(origin, status, body)
                    res = self._robots_from(status, body, "")
                elif row and time.time() - row[2] < STALE_MAX_SECONDS:
                    # inacessível agora: última cópia obtida (RFC 9309 §2.4)
                    rb, st, _ = self._robots_from(row[0], row[1], "")
                    res = (rb, "cópia anterior", f"robots.txt inacessível agora ({status}); usando cópia de "
                           f"{round((time.time() - row[2]) / 3600)} h")
                else:
                    det = f"HTTP {status}" if status > 0 else body[:100]
                    res = (None, "inacessível", f"robots.txt inacessível ({det}): proibição completa (RFC 9309)")
            self._robots[origin] = res
            return res

    def _robots_from(self, status: int, body: str, detail: str):
        if 200 <= status < 300:
            return Robots(body, ROBOTS_AGENT), "regras", detail
        return Robots("", ROBOTS_AGENT), "indisponível", f"robots.txt HTTP {status}: sem restrições (RFC 9309)"

    async def robots_verdict(self, url: str) -> Verdict:
        p = urlsplit(url)
        rb, state, detail = await self._robots_for(f"{p.scheme}://{p.netloc}")
        return evaluate(rb, state, url, detail)

    async def robots_allowed(self, url: str) -> bool:
        return (await self.robots_verdict(url)).allowed

    # ---------------------------------------------------------------- GET
    def _sem(self, host: str) -> asyncio.Semaphore:
        if host not in self.host_sems:
            limit = next((v for k, v in self.host_limits.items() if host == k or host.endswith("." + k)), self.per_host)
            self.host_sems[host] = asyncio.Semaphore(limit)
        return self.host_sems[host]

    async def get(self, url: str, *, ttl: float | None = None, robots: bool = True, retries: int | None = None,
                  max_bytes: int | None = None, headers: dict | None = None) -> Resp:
        await self._check_url(url)
        store = self.store
        if ttl:
            hit = store.http_get(url, ttl)
            if hit:
                return Resp(url, hit[0], hit[1] or "", hit[2] or b"", cached=True)
        if robots:
            v = await self.robots_verdict(url)
            if not v.allowed:
                if v.state == "inacessível":
                    raise Blocked(f"{v.detail}: {url[:120]}", K_TEMP)
                raise Blocked(f"robots.txt proíbe ({v.rule}): {url[:120]}", K_ROBOTS)
        retries = self.retries if retries is None else retries
        limit = max_bytes or self.max_bytes
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            try:
                resp = await self._get_follow(url, limit, headers)
                if resp.status in TRANSIENT and attempt < retries:
                    await asyncio.sleep(0.8 * (2 ** attempt) + random.random() * 0.4)
                    continue
                if ttl and resp.status == 200:
                    store.http_put(url, resp.status, resp.ctype, resp.body)
                return resp
            except Blocked:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last_exc = e
                if attempt < retries:
                    await asyncio.sleep(0.8 * (2 ** attempt) + random.random() * 0.4)
        raise FetchError(f"{'tempo esgotado' if isinstance(last_exc, httpx.TimeoutException) else type(last_exc).__name__}: {url[:120]}", K_TEMP)

    async def _get_follow(self, url: str, limit: int, headers: dict | None) -> Resp:
        for _ in range(6):
            host = urlsplit(url).hostname or ""
            async with self.global_sem, self._sem(host):
                async with self.client.stream("GET", url, headers=headers) as r:
                    if r.is_redirect:
                        nxt = urljoin(url, r.headers.get("location", ""))
                        await self._check_url(nxt)  # cada salto é validado (anti-SSRF)
                        url = nxt
                        continue
                    buf = bytearray()
                    async for chunk in r.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > limit:
                            break
                    return Resp(str(r.url), r.status_code, r.headers.get("content-type", ""), bytes(buf[:limit]))
        raise FetchError(f"redirecionamentos demais: {url[:120]}", K_CONTENT)
