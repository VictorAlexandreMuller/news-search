"""Câmbio (valor em reais de 1 unidade de cada moeda) a partir de fontes oficiais, gratuitas e sem chave.

- BCRA (Banco Central de la República Argentina), API pública de Estadísticas Cambiarias: cotações oficiais em pesos
  argentinos de ~40 moedas, com histórico por data (`?fecha=`). X/BRL = (ARS por X) / (ARS por BRL); ARS/BRL = 1 / (ARS
  por BRL). Variação = contra o dia útil anterior publicado.
- BNA (Banco Nacional de Angola), taxa de referência de venda: kwanzas por moeda, inclusive o real. AOA/BRL = 1 / (AOA
  por BRL). O serviço só expõe o dia corrente: a variação vem do histórico gravado localmente (tabela `fx`).
- BCB (Banco Central do Brasil), arquivo diário de fechamento (`Download/fechamento/AAAAMMDD.csv`, taxa de venda em
  reais de ~150 moedas): fonte das moedas ausentes no BCRA (KRW, PLN, AED, SAR) e reserva de qualquer outra quando a
  fonte principal falha. Variação = contra o arquivo do dia útil anterior.

Cada moeda tem fontes em ordem de preferência; a primeira com valor vence. Moeda sem valor em nenhuma fonte aparece
como indisponível (nunca estimada). Tudo passa pelo cliente seguro (allowlist, robots.txt, limite de bytes). Resultado
em memória por `REFRESH` segundos.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .net import Fetcher
from .store import get_store

TZ = ZoneInfo("America/Sao_Paulo")
REFRESH = 1800
STALE_DAYS = 4   # cotação com mais de 4 dias corridos (cobre fim de semana + feriado) é sinalizada como desatualizada
BCRA = "https://api.bcra.gob.ar/estadisticascambiarias/v1.0/Cotizaciones"
BNA = "https://www.bna.ao/service/rest/taxas/get/taxa/referencia?tipocambio=b"
BCB = "https://www4.bcb.gov.br/Download/fechamento/{}.csv"

# (ISO, nome, bandeira, seção, fontes em ordem de preferência: (fonte, código na fonte))
REGIONS = ["Prioritárias", "América do Sul", "Europa", "Ásia", "Outras moedas"]
_P, _AS, _EU, _AX, _OU = REGIONS
CURRENCIES = [
    ("USD", "Dólar americano", "us", _P, [("bcra", "USD"), ("bcb", "USD")]),
    ("EUR", "Euro", "eu", _P, [("bcra", "EUR"), ("bcb", "EUR")]),
    ("GBP", "Libra esterlina", "gb", _P, [("bcra", "GBP"), ("bcb", "GBP")]),
    ("AOA", "Kwanza angolano", "ao", _P, [("bna", "BRL"), ("bcb", "AOA")]),
    ("CLP", "Peso chileno", "cl", _AS, [("bcra", "CLP"), ("bcb", "CLP")]),
    ("ARS", "Peso argentino", "ar", _AS, [("bcra", "ARS"), ("bcb", "ARS")]),
    ("PYG", "Guarani paraguaio", "py", _AS, [("bcra", "PYG"), ("bcb", "PYG")]),
    ("UYU", "Peso uruguaio", "uy", _AS, [("bcra", "UYU"), ("bcb", "UYU")]),
    ("COP", "Peso colombiano", "co", _AS, [("bcra", "COP"), ("bcb", "COP")]),
    ("PEN", "Sol peruano", "pe", _AS, [("bcra", "PEN"), ("bcb", "PEN")]),
    ("BOB", "Boliviano", "bo", _AS, [("bcra", "BOB"), ("bcb", "BOB")]),
    ("CHF", "Franco suíço", "ch", _EU, [("bcra", "CHF"), ("bcb", "CHF")]),
    ("SEK", "Coroa sueca", "se", _EU, [("bcra", "SEK"), ("bcb", "SEK")]),
    ("NOK", "Coroa norueguesa", "no", _EU, [("bcra", "NOK"), ("bcb", "NOK")]),
    ("DKK", "Coroa dinamarquesa", "dk", _EU, [("bcra", "DKK"), ("bcb", "DKK")]),
    ("PLN", "Zlóti polonês", "pl", _EU, [("bcb", "PLN")]),
    ("CZK", "Coroa tcheca", "cz", _EU, [("bcra", "CZK"), ("bcb", "CZK")]),
    ("CNY", "Yuan chinês", "cn", _AX, [("bcra", "CNY"), ("bcb", "CNY")]),
    ("JPY", "Iene japonês", "jp", _AX, [("bcra", "JPY"), ("bcb", "JPY")]),
    ("KRW", "Won sul-coreano", "kr", _AX, [("bcb", "KRW")]),
    ("INR", "Rúpia indiana", "in", _AX, [("bcra", "INR"), ("bcb", "INR")]),
    ("HKD", "Dólar de Hong Kong", "hk", _AX, [("bcra", "HKD"), ("bcb", "HKD")]),
    ("SGD", "Dólar de Singapura", "sg", _AX, [("bcra", "SGD"), ("bcb", "SGD")]),
    ("CAD", "Dólar canadense", "ca", _OU, [("bcra", "CAD"), ("bcb", "CAD")]),
    ("MXN", "Peso mexicano", "mx", _OU, [("bcra", "MXP"), ("bcb", "MXN")]),
    ("ZAR", "Rand sul-africano", "za", _OU, [("bcra", "ZAR"), ("bcb", "ZAR")]),
    ("AUD", "Dólar australiano", "au", _OU, [("bcra", "AUD"), ("bcb", "AUD")]),
    ("AED", "Dirham dos Emirados Árabes", "ae", _OU, [("bcb", "AED")]),
    ("SAR", "Riyal saudita", "sa", _OU, [("bcb", "SAR")]),
]
SOURCES = {
    "bcra": {"name": "BCRA (Argentina) · cotações oficiais, cruzadas com o real", "url": "https://www.bcra.gob.ar/"},
    "bna": {"name": "Banco Nacional de Angola · taxa de referência", "url": "https://www.bna.ao/"},
    "bcb": {"name": "Banco Central do Brasil · taxas de fechamento (venda)", "url": "https://www.bcb.gov.br/"},
}

_cache: dict = {"at": 0.0, "data": None}
_lock = asyncio.Lock()


async def _json(f: Fetcher, url: str):
    r = await f.get(url, ttl=1800, max_bytes=2_000_000)
    if r.status != 200:
        raise RuntimeError(f"HTTP {r.status}")
    return json.loads(r.body.decode("utf-8", "replace"))


def _bcra_table(d) -> tuple[str, dict[str, float]]:
    res = d.get("results") or {}
    return res.get("fecha", ""), {x["codigoMoneda"]: float(x["tipoCotizacion"] or 0) for x in res.get("detalle", [])}


def _bcra_brl(tab: dict[str, float]) -> dict[str, float]:
    brl = tab.get("BRL") or 0
    if brl <= 0:
        return {}
    out = {"ARS": 1 / brl}
    for *_, srcs in CURRENCIES:
        for src, code in srcs:
            if src == "bcra" and code != "ARS" and tab.get(code, 0) > 0:
                out[code] = tab[code] / brl
    return out


async def _bcra(f: Fetcher):
    day, tab = _bcra_table(await _json(f, BCRA))
    cur = _bcra_brl(tab)
    if not cur:
        raise RuntimeError("sem cotação do real")
    prev_day, prev = "", {}
    d0 = date.fromisoformat(day)
    for back in range(1, 8):  # dia útil anterior publicado
        pd, ptab = _bcra_table(await _json(f, f"{BCRA}?fecha={(d0 - timedelta(days=back)).isoformat()}"))
        if pd and pd < day and ptab:
            prev_day, prev = pd, _bcra_brl(ptab)
            break
    return day, cur, prev_day, prev


async def _bna(f: Fetcher):
    d = await _json(f, BNA)
    for x in d.get("genericResponse", []):
        if x.get("codigoMoeda") == "BRL" and float(x.get("taxa") or 0) > 0:
            return x.get("data", ""), 1 / float(x["taxa"])
    raise RuntimeError("sem taxa do real")


def _bcb_parse(text: str) -> tuple[str, dict[str, float]]:
    """Linhas `dd/mm/aaaa;cód;tipo;ISO;compra;venda;paridade compra;paridade venda` → (dia ISO, {ISO: venda em R$})."""
    day, out = "", {}
    for line in text.splitlines():
        p = line.strip().split(";")
        if len(p) < 6 or len(p[3]) != 3:
            continue
        try:
            v = float(p[5].replace(".", "").replace(",", "."))
            d, m, y = p[0].split("/")
        except ValueError:
            continue
        if v > 0:
            out[p[3]] = v
            day = f"{y}-{m}-{d}"
    return day, out


async def _bcb(f: Fetcher):
    today = datetime.now(TZ).date()
    found = []
    for back in range(0, 10):  # arquivo mais recente publicado e o do dia útil anterior
        d = today - timedelta(days=back)
        r = await f.get(BCB.format(d.strftime("%Y%m%d")), ttl=1800 if back < 2 else 30 * 86400, max_bytes=200_000)
        if r.status == 200:
            day, tab = _bcb_parse(r.body.decode("latin-1", "replace"))
            if day and tab:
                found.append((day, tab))
                if len(found) == 2:
                    break
    if not found:
        raise RuntimeError("nenhum arquivo de fechamento publicado nos últimos 10 dias")
    day, cur = found[0]
    prev_day, prev = found[1] if len(found) > 1 else ("", {})
    return day, cur, prev_day, prev


def _err(e: Exception) -> str:
    return str(e)[:160] or type(e).__name__


async def _build() -> dict:
    store = get_store()
    f = Fetcher()
    try:
        res = await asyncio.gather(_bcra(f), _bna(f), _bcb(f), return_exceptions=True)
    finally:
        await f.aclose()
    got = dict(zip(("bcra", "bna", "bcb"), res))
    errors = {k: _err(v) for k, v in got.items() if isinstance(v, Exception)}
    today = datetime.now(TZ).date()
    items = []
    for iso, name, flag, region, srcs in CURRENCIES:
        value = prev = None
        day = prev_day = src_used = ""
        for src, code in srcs:
            r = got[src]
            if isinstance(r, Exception):
                continue
            if src == "bna":
                day, value = r
                prev_day, prev = "", None
                store.fx_put(iso, day, value, src)
                row = store.fx_prev(iso, day)
                if row:
                    prev_day, prev = row
            else:
                day, cur, prev_day, prevs = r
                key = "ARS" if (src == "bcra" and iso == "ARS") else code
                value, prev = cur.get(key), prevs.get(key)
                if value:
                    store.fx_put(iso, day, value, src)
                    if prev:
                        store.fx_put(iso, prev_day, prev, src)
            if value:
                src_used = src
                break
        if not value:
            items.append({"code": iso, "name": name, "flag": flag, "region": region, "value": None,
                          "date": None, "source": None, "prev_date": None, "change_pct": None, "stale": False})
            continue
        try:
            stale = (today - date.fromisoformat(day)).days > STALE_DAYS
        except ValueError:
            stale = False
        items.append({
            "code": iso, "name": name, "flag": flag, "region": region, "value": value, "date": day,
            "source": src_used, "prev_date": (prev_day or None) if prev else None,
            "change_pct": (100 * (value / prev - 1)) if prev else None, "stale": stale,
        })
    return {
        "items": items,
        "regions": REGIONS,
        "sources": SOURCES,
        "errors": errors,
        "fetched_at": datetime.now(TZ).isoformat(timespec="seconds"),
    }


async def get_fx(force: bool = False) -> dict:
    async with _lock:
        if force or not _cache["data"] or time.time() - _cache["at"] > REFRESH:
            data = await _build()
            # falha total: mantém o último resultado bom, sinalizando o erro
            if not any(i["value"] for i in data["items"]) and _cache["data"]:
                data = {**_cache["data"], "errors": data["errors"], "stale": True}
            else:
                _cache["at"] = time.time()
            _cache["data"] = data
        return _cache["data"]
