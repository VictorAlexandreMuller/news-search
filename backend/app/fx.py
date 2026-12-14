"""Faixa de câmbio (valor em reais de 1 unidade de cada moeda) a partir de fontes oficiais, gratuitas e sem chave.

- BCRA (Banco Central de la República Argentina), API pública de Estadísticas Cambiarias: cotações oficiais em pesos
  argentinos de ~40 moedas, com histórico por data (`?fecha=`). X/BRL = (ARS por X) / (ARS por BRL); ARS/BRL = 1 / (ARS
  por BRL). Variação = contra o dia útil anterior publicado.
- BNA (Banco Nacional de Angola), taxa de referência de venda: kwanzas por moeda, inclusive o real. AOA/BRL = 1 / (AOA
  por BRL). O serviço só expõe o dia corrente: a variação vem do histórico gravado localmente (tabela `fx`).

Tudo passa pelo cliente seguro (allowlist, robots.txt, limite de bytes). Resultado em memória por `REFRESH` segundos.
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
REFRESH = 3600
BCRA = "https://api.bcra.gob.ar/estadisticascambiarias/v1.0/Cotizaciones"
BNA = "https://www.bna.ao/service/rest/taxas/get/taxa/referencia?tipocambio=b"
# ordem de exibição: código ISO, nome, código na fonte
CURRENCIES = [
    ("USD", "Dólar", "bcra", "USD"),
    ("EUR", "Euro", "bcra", "EUR"),
    ("AOA", "Kwanza", "bna", "BRL"),
    ("GBP", "Libra esterlina", "bcra", "GBP"),
    ("ARS", "Peso argentino", "bcra", "ARS"),
    ("MXN", "Peso mexicano", "bcra", "MXP"),
    ("CNY", "Yuan", "bcra", "CNY"),
]
SOURCES = {
    "bcra": {"name": "BCRA (Argentina) · cotações oficiais, cruzadas com o real", "url": "https://www.bcra.gob.ar/"},
    "bna": {"name": "Banco Nacional de Angola · taxa de referência", "url": "https://www.bna.ao/"},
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
    for _, _, src, code in CURRENCIES:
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


async def _build() -> dict:
    store = get_store()
    f = Fetcher()
    try:
        r_bcra, r_bna = await asyncio.gather(_bcra(f), _bna(f), return_exceptions=True)
    finally:
        await f.aclose()
    items, errors = [], {}
    if isinstance(r_bcra, Exception):
        errors["bcra"] = str(r_bcra)[:160] or type(r_bcra).__name__
    if isinstance(r_bna, Exception):
        errors["bna"] = str(r_bna)[:160] or type(r_bna).__name__
    for iso, name, src, code in CURRENCIES:
        value = prev = None
        day = prev_day = ""
        if src == "bcra" and not isinstance(r_bcra, Exception):
            day, cur, prev_day, prevs = r_bcra
            key = "ARS" if iso == "ARS" else code
            value, prev = cur.get(key), prevs.get(key)
            if value:
                store.fx_put(iso, day, value, src)
                if prev:
                    store.fx_put(iso, prev_day, prev, src)
        elif src == "bna" and not isinstance(r_bna, Exception):
            day, value = r_bna
            store.fx_put(iso, day, value, src)
            row = store.fx_prev(iso, day)
            if row:
                prev_day, prev = row
        if value is None:
            continue
        items.append({
            "code": iso, "name": name, "value": value, "date": day, "source": src,
            "prev_date": prev_day or None,
            "change_pct": (100 * (value / prev - 1)) if prev else None,
        })
    return {
        "items": items,
        "sources": SOURCES,
        "errors": errors,
        "fetched_at": datetime.now(TZ).isoformat(timespec="seconds"),
    }


async def get_fx(force: bool = False) -> dict:
    async with _lock:
        if force or not _cache["data"] or time.time() - _cache["at"] > REFRESH:
            data = await _build()
            # falha total: mantém o último resultado bom, sinalizando o erro
            if not data["items"] and _cache["data"]:
                data = {**_cache["data"], "errors": data["errors"], "stale": True}
            else:
                _cache["at"] = time.time()
            _cache["data"] = data
        return _cache["data"]
