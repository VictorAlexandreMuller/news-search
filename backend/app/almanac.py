"""Painéis editoriais: previsão do tempo, Google Doodles e agenda de datas comemorativas (config/almanac.yaml).

Cada painel tem cache em memória, atualização periódica e isolamento de falhas: erro de uma fonte nunca derruba as
outras nem a pesquisa; falha total mantém o último resultado bom, sinalizado (`stale`). Tudo passa pelo cliente
seguro (allowlist, robots.txt, limite de bytes) e é carregado sob demanda (nada é buscado na inicialização).

- Tempo: Open-Meteo (API gratuita, uso não comercial, CC BY 4.0). O robots.txt de api.open-meteo.com proíbe
  rastreadores em geral; a API documentada é licenciada para consumo programático pelos termos de uso
  (open-meteo.com/en/terms), por isso esta única chamada dispensa a consulta ao robots (o resto do sistema não).
- Doodles: seção pública "Latest Doodles from around the world" de doodles.google + página oficial de cada Doodle
  (data de lançamento e países). A busca do site exige reCAPTCHA e não é usada. Imagens não são exibidas.
- Agenda: lista oficial de dias internacionais da ONU (+ nomes em português da UNRIC, ligados pelo link oficial) e
  feriados/datas nacionais calculados das leis citadas na configuração. Data sem nome oficial em português (ainda
  ausente na UNRIC) aparece com o nome oficial em inglês, sinalizado.
"""
from __future__ import annotations

import asyncio
import html
import json
import re
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import yaml

from .config import config_path
from .net import Fetcher

TZ = ZoneInfo("America/Sao_Paulo")
_WD = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
_MON = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_cfg: dict | None = None


def cfg() -> dict:
    global _cfg
    if _cfg is None:
        with open(config_path("almanac.yaml"), encoding="utf-8") as f:
            _cfg = yaml.safe_load(f) or {}
    return _cfg


def hosts() -> set[str]:
    """Hosts dos painéis para a allowlist anti-SSRF."""
    c = cfg()
    urls = [c["weather"]["url"], c["doodles"]["home"], c["agenda"]["un_list"], c["agenda"]["unric_list"]]
    return {re.match(r"https?://([^/:?]+)", u).group(1).lower() for u in urls}


def today() -> date:
    return datetime.now(TZ).date()


def _now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _err(e: Exception) -> str:
    return (str(e) or type(e).__name__)[:160]


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


class _Panel:
    """Cache com atualização periódica; falha mantém o último resultado bom (sinalizado)."""

    def __init__(self, ttl: float):
        self.ttl = ttl
        self.data: dict | None = None
        self.at = 0.0
        self.lock = asyncio.Lock()

    async def get(self, build, force: bool = False) -> dict:
        async with self.lock:
            if force or not self.data or time.time() - self.at > self.ttl:
                try:
                    self.data = {**await build(), "stale": False, "error": None}
                    self.at = time.time()
                except Exception as e:  # isolamento: o painel informa a falha, o sistema segue
                    if self.data:
                        self.data = {**self.data, "stale": True, "error": _err(e)}
                    else:
                        return {"stale": True, "error": _err(e), "fetched_at": _now_iso()}
                    self.at = time.time() - self.ttl + 300  # nova tentativa em 5 min
            return self.data


# ------------------------------------------------------------------------------------------------------ datas

def easter(y: int) -> date:
    """Domingo de Páscoa (calendário gregoriano, algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l) // 433
    month = (h + l - 7 * m + 90) // 25
    return date(y, month, (h + l - 7 * m + 33 * month + 19) % 32)


def nth_weekday(y: int, n: int, wd: str, month: int) -> date:
    d = date(y, month, 1)
    d += timedelta(days=(_WD[wd] - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def last_weekday(y: int, wd: str, month: int) -> date:
    d = date(y + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - _WD[wd]) % 7)


def rule_date(rule: dict, y: int) -> date | None:
    if "date" in rule:
        m, d = map(int, str(rule["date"]).split("-"))
        return date(y, m, d)
    if "easter" in rule:
        return easter(y) + timedelta(days=int(rule["easter"]))
    if "nth" in rule:
        n, wd, m = rule["nth"]
        return nth_weekday(y, int(n), wd, int(m))
    if "last" in rule:
        wd, m = rule["last"]
        return last_weekday(y, wd, int(m))
    return None


def national_events(start: date, days: int) -> list[dict]:
    """Feriados e datas nacionais no intervalo, das regras legais da configuração (inclui ponte de Angola e folga
    federal observada dos EUA)."""
    end = start + timedelta(days=days - 1)
    out = []
    for cc, c in cfg()["agenda"]["national"].items():
        for y in {start.year, end.year}:
            for it in c["items"]:
                d = rule_date(it, y)
                if d is None:
                    continue
                base = {"country": cc, "kind": it["kind"], "source": c["source"], "url": c["url"], "org": c["name"]}
                note = None
                if c.get("observed") and it["kind"] == "feriado" and d.weekday() >= 5:
                    obs = d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1)
                    note = f"folga federal em {obs.strftime('%d/%m')}"
                    if start <= obs <= end:
                        out.append({**base, "date": obs.isoformat(), "name": f"{it['name']} (folga observada)",
                                    "kind": "folga"})
                if start <= d <= end:
                    out.append({**base, "date": d.isoformat(), "name": it["name"], "note": note})
                if c.get("bridge") and it["kind"] == "feriado" and d.weekday() in (1, 3):
                    b = d - timedelta(days=1) if d.weekday() == 1 else d + timedelta(days=1)
                    if start <= b <= end:
                        out.append({**base, "date": b.isoformat(), "name": f"Ponte: {it['name']}", "kind": "ponte"})
    return out


# ------------------------------------------------------------------------------------------------------ agenda

def _norm_url(u: str) -> str:
    u = html.unescape(u).split("?")[0].split("#")[0].rstrip("/").lower()
    return re.sub(r"^https?://(www\.)?", "", u)


def parse_un(page: str) -> list[dict]:
    """Lista oficial da ONU: título (inglês), link oficial, resolução/organismo e data de referência."""
    out = []
    for row in re.split(r'<div class="views-row', page)[1:]:
        tm = re.search(r'views-field-title.*?<span class="field-content">(.*?)</span>\s*</span>', row, re.S)
        dm = re.search(r'content="(\d{4}-\d\d-\d\d)T', row)
        if not tm or not dm:
            continue
        title = _text(tm.group(1))
        lm = re.search(r'href="([^"]+)"', tm.group(1))
        org = re.search(r"\[([^\]]+)\]\s*$", title)
        out.append({"title": re.sub(r"\s*\[[^\]]+\]\s*$", "", title), "url": html.unescape(lm.group(1)) if lm else "",
                    "org": org.group(1) if org else "ONU", "ref": dm.group(1),
                    "week": bool(re.search(r"\bWeek\b", title))})
    return out


def parse_unric(page: str) -> dict[str, str]:
    """UNRIC (português): link oficial normalizado → nome em português; também "MM-DD" → [(link, nome)] para casar
    itens que a lista da ONU publica sem link."""
    names, by_day = {}, {}
    for head, body in re.findall(r'<article class="pid-card"([^>]*)>(.*?)</article>', page, re.S):
        nm = re.search(r'<h3 class="pid-card-title">(.*?)</h3>', body, re.S)
        lk = re.search(r'class="pid-source-link" href="([^"]+)"', body)
        dd, mm = re.search(r'data-day="(\d+)"', head), re.search(r'data-month="(\d+)"', head)
        if nm and lk:
            names[_norm_url(lk.group(1))] = _text(nm.group(1))
            if dd and mm:
                by_day.setdefault(f"{int(mm.group(1)):02d}-{int(dd.group(1)):02d}", []).append(
                    (_norm_url(lk.group(1)), _text(nm.group(1))))
    names["_by_day"] = by_day
    return names


def unric_name(names: dict, item: dict, used: set) -> str | None:
    """Nome em português pelo link oficial; sem link, pela data quando só sobra um candidato não usado."""
    key = _norm_url(item["url"]) if item["url"] else None
    if key and key in names:
        return names[key]
    left = [(u, n) for u, n in names.get("_by_day", {}).get(item["ref"][5:], []) if u not in used]
    return left[0][1] if len(left) == 1 else None


def pt_br(name: str) -> str:
    for a, b in cfg()["agenda"].get("pt_br", {}).items():
        name = re.sub(a, b, name)
    return name


def _key_match(keys, item) -> bool:
    slug = _norm_url(item["url"]).rsplit("/", 1)[-1]
    return any(k == slug or (len(k) > 12 and k.lower() in item["title"].lower()) for k in keys)


def un_events(items: list[dict], start: date, days: int) -> list[dict]:
    a = cfg()["agenda"]
    end = start + timedelta(days=days - 1)
    out = []
    for it in items:
        ref = date.fromisoformat(it["ref"])
        movable = next((r for k, r in a.get("movable", {}).items() if _key_match([k], it)), None)
        cands = []
        for y in sorted({start.year, end.year, start.year - 1}):
            if movable:
                cands.append(rule_date(movable, y))
            elif _key_match(a.get("year_only", []), it):
                cands.append(ref if ref.year == y else None)
            else:
                try:
                    cands.append(ref.replace(year=y))
                except ValueError:  # 29/02 fora de ano bissexto
                    cands.append(None)
        for d in filter(None, cands):
            span = 7 if it["week"] else 1
            if d <= end and d + timedelta(days=span - 1) >= start:
                out.append({**it, "date": max(d, start).isoformat(), "start": d.isoformat(),
                            "end": (d + timedelta(days=span - 1)).isoformat() if span > 1 else None})
    return out


async def _build_agenda() -> dict:
    a = cfg()["agenda"]
    start, days = today(), int(a["days"])
    f = Fetcher()
    errors = {}
    try:
        un, unric = await asyncio.gather(f.get(a["un_list"], ttl=86400 * 3, max_bytes=3_000_000),
                                         f.get(a["unric_list"], ttl=86400 * 3, max_bytes=3_000_000),
                                         return_exceptions=True)
    finally:
        await f.aclose()
    items, names = [], {}
    if isinstance(un, Exception) or un.status != 200:
        errors["onu"] = _err(un) if isinstance(un, Exception) else f"HTTP {un.status}"
    else:
        items = parse_un(un.text)
        if not items:
            errors["onu"] = "lista oficial sem itens reconhecíveis"
    if isinstance(unric, Exception) or unric.status != 200:
        errors["unric"] = _err(unric) if isinstance(unric, Exception) else f"HTTP {unric.status}"
    else:
        names = parse_unric(unric.text)
    ev = un_events(items, start, days)
    used = {_norm_url(i["url"]) for i in items if i["url"]}
    pt_names = {id(e): unric_name(names, e, used) for e in ev}
    events = []
    for e in ev:
        pt = pt_names[id(e)]
        # sem versão oficial em português: nome oficial em inglês (tradução automática seria imprecisa)
        name, how = (pt_br(pt), "unric") if pt else (e["title"], "original")
        events.append({"date": e["date"], "start": e["start"], "end": e["end"], "name": name, "original": e["title"],
                       "name_source": how, "org": e["org"], "scope": "internacional", "kind": "internacional",
                       "url": e["url"] or a["un_list"], "country": None})
    for n in national_events(start, days):
        events.append({"date": n["date"], "start": n["date"], "end": None, "name": n["name"], "original": None,
                       "name_source": "lei", "org": n["org"], "scope": "nacional", "kind": n["kind"],
                       "url": n["url"], "country": n["country"], "source": n["source"], "note": n.get("note")})
    order = {"feriado": 0, "folga": 1, "ponte": 2, "ponto_facultativo": 3, "celebracao": 4, "internacional": 5}
    events.sort(key=lambda e: (e["date"], order.get(e["kind"], 9), e["country"] or "~", e["name"]))
    if not items and not events:
        raise RuntimeError(f"lista da ONU indisponível ({errors.get('onu', 'sem dados')})")
    return {"start": start.isoformat(), "days": days, "events": events, "errors": errors,
            "sources": {"onu": a["un_list"], "unric": a["unric_list"]}, "fetched_at": _now_iso()}


# ------------------------------------------------------------------------------------------------------ Doodles

def parse_doodle_home(page: str, base: str) -> list[dict]:
    i = page.find("Latest Doodles from around the world")
    if i < 0:
        return []
    seg = page[i: page.find("<h2", i + 10) if page.find("<h2", i + 10) > 0 else None]
    out = []
    for m in re.finditer(r'href="(/doodle/[^"]+)".*?doodle-card-content__date">([^<]*)<.*?doodle-card-content__event">'
                         r'([^<]*)<', seg, re.S):
        out.append({"url": base.rstrip("/") + m.group(1), "date": _us_date(m.group(2)), "title": _text(m.group(3))})
    return out


def _us_date(s: str) -> str | None:
    m = re.match(r"\s*([A-Z][a-z]{2})\w* (\d{1,2}), (\d{4})", s or "")
    if not m or m.group(1) not in _MON:
        return None
    return date(int(m.group(3)), _MON[m.group(1)], int(m.group(2))).isoformat()


def parse_doodle_page(page: str) -> dict:
    title = re.search(r'<h1 class="title">([^<]*)', page)
    t = _text(re.sub(r"<(script|style).*?</\1>", " ", page, flags=re.S))
    launched = re.search(r"launched ([A-Z][a-z]{2} \d{1,2}, \d{4})", t)
    countries = []
    cm = re.search(r'countries="([^"]*)"', page)
    if cm:
        try:
            countries = sorted({c["country_code"].upper() for c in json.loads(html.unescape(cm.group(1)))
                                if c.get("country_code")})
        except (ValueError, TypeError, KeyError):
            countries = []
    return {"title": _text(title.group(1)) if title else None, "date": _us_date(launched.group(1)) if launched else None,
            "countries": countries}


async def _build_doodles() -> dict:
    c = cfg()["doodles"]
    f = Fetcher()
    try:
        home = await f.get(c["home"], ttl=c["refresh_hours"] * 3600, max_bytes=3_000_000)
        if home.status != 200:
            raise RuntimeError(f"doodles.google respondeu HTTP {home.status}")
        cards = parse_doodle_home(home.text, c["home"])[: int(c["max_pages"])]
        if not cards:
            raise RuntimeError("seção de Doodles recentes não encontrada na página oficial")

        async def detail(card):
            try:
                r = await f.get(card["url"], ttl=86400, max_bytes=3_000_000)
                return parse_doodle_page(r.text) if r.status == 200 else {}
            except Exception:
                return {}

        details = await asyncio.gather(*(detail(x) for x in cards))
    finally:
        await f.aclose()
    t = today().isoformat()
    items = []
    for card, d in zip(cards, details):
        day = d.get("date") or card["date"]
        items.append({"title": d.get("title") or card["title"], "date": day, "url": card["url"],
                      "countries": d.get("countries") or [], "countries_known": bool(d.get("countries")),
                      "status": "anunciado" if day and day > t else ("hoje" if day == t else "publicado")})
    items.sort(key=lambda x: x["date"] or "", reverse=True)
    return {"items": items, "upcoming": [x for x in items if x["status"] == "anunciado"],
            "show_images": bool(c.get("show_images")), "source": c["home"], "fetched_at": _now_iso()}


# ------------------------------------------------------------------------------------------------------ tempo

def weather_cities() -> list[dict]:
    return cfg()["weather"]["cities"]


async def _build_weather(city: dict) -> dict:
    w = cfg()["weather"]
    url = (f"{w['url']}?latitude={city['lat']}&longitude={city['lon']}&timezone={city['tz']}&forecast_days=3"
           "&current=temperature_2m,weather_code,is_day"
           "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset")
    f = Fetcher()
    try:
        r = await f.get(url, ttl=w["refresh_minutes"] * 60, max_bytes=200_000, robots=False)
    finally:
        await f.aclose()
    if r.status != 200:
        raise RuntimeError(f"Open-Meteo respondeu HTTP {r.status}")
    raw = json.loads(r.text)
    d = raw["daily"]
    cur = raw.get("current") or {}
    # condição atual (modelo da Open-Meteo, intervalos de 15 min); ausente ⇒ None, nunca "céu limpo"
    current = {"time": cur.get("time"), "code": cur.get("weather_code"), "temp": cur.get("temperature_2m"),
               "is_day": cur.get("is_day")} if cur.get("time") else None
    days = []
    for i, day in enumerate(d["time"][:3]):
        val = lambda k: (d.get(k) or [None] * 3)[i]
        days.append({"date": day, "code": val("weather_code"), "tmax": val("temperature_2m_max"),
                     "tmin": val("temperature_2m_min"), "rain_pct": val("precipitation_probability_max"),
                     "sunrise": val("sunrise"), "sunset": val("sunset")})
    return {"city": {k: city[k] for k in ("id", "name", "country", "tz")}, "current": current, "days": days,
            "source": w["attribution"], "source_url": w["attribution_url"], "terms_url": w["terms_url"],
            "fetched_at": _now_iso()}


# ------------------------------------------------------------------------------------------------------ API

_agenda = _Panel(6 * 3600)
_doodles = _Panel(3 * 3600)
_weather: dict[str, _Panel] = {}


async def get_agenda() -> dict:
    # a agenda é "hoje + 6": refaz também quando o dia muda
    if _agenda.data and _agenda.data.get("start") != today().isoformat():
        return await _agenda.get(_build_agenda, force=True)
    return await _agenda.get(_build_agenda)


async def get_doodles() -> dict:
    return await _doodles.get(_build_doodles)


async def get_weather(city_id: str | None) -> dict:
    w = cfg()["weather"]
    cities = {c["id"]: c for c in w["cities"]}
    city = cities.get(city_id or w["default_city"]) or cities[w["default_city"]]
    p = _weather.setdefault(city["id"], _Panel(w["refresh_minutes"] * 60))
    data = await p.get(lambda: _build_weather(city))
    return {**data, "cities": [{k: c[k] for k in ("id", "name", "country")} for c in w["cities"]],
            "default_city": w["default_city"]}
