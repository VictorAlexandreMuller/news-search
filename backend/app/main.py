"""API HTTP (FastAPI). Execução: uvicorn app.main:app --port 8000 (a partir de backend/)."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import threading
import uuid
from collections import OrderedDict
from datetime import date, datetime, timedelta

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import time

from .config import ROOT_DIR, get_config
from .engine.nlp import warmup
from .engine.search import SearchJob
from .fx import get_fx
from . import almanac
from . import desktop_api, updates
from .store import get_store

log = logging.getLogger("news_search")

app = FastAPI(title="News Search", version=updates.current_version())
app.include_router(desktop_api.router)  # antes de /api/search/{job_id}: /api/search/last é rota própria
JOBS: "OrderedDict[str, SearchJob | dict]" = OrderedDict()
MAX_RANGE_DAYS = 92
DRAINING = {"on": False}  # atualização: não aceita novas pesquisas
ACTIVITY = {"at": time.time()}  # última pesquisa (o aplicativo desktop libera modelos ociosos)


def busy() -> bool:
    return any(not isinstance(j, dict) and j.status == "running" for j in JOBS.values())


class SearchReq(BaseModel):
    date_from: date
    date_to: date
    countries: list[str] = Field(default_factory=list, max_length=20)
    sources: list[str] = Field(default_factory=list, max_length=500)
    categories: list[str] = Field(default_factory=list, max_length=20)
    sort: str = "relevance"
    free_only: bool = False  # "Somente notícias gratuitas"
    refresh: bool = False


@app.on_event("startup")
async def _startup():
    get_store().archive_reassign(get_config().source_for_url)  # origem determinística também no histórico
    if not updates.DESKTOP:  # no aplicativo desktop os modelos só carregam quando a janela principal abre
        threading.Thread(target=warmup, daemon=True).start()
    asyncio.create_task(_bg_check())
    asyncio.create_task(_housekeeping_loop())


async def _housekeeping_loop():
    """Faxina do banco de cache 2 minutos depois de abrir e a cada 24 h (fora do caminho da interface)."""
    await asyncio.sleep(120)
    while True:
        try:
            r = await asyncio.to_thread(get_store().housekeeping)
            log.info("faxina do cache: %s", r)
        except Exception as e:  # noqa: BLE001 — faxina nunca derruba o servidor
            log.warning("faxina do cache falhou: %s", e)
        await asyncio.sleep(24 * 3600)


async def _bg_check():
    try:
        await updates.check()
    except Exception:  # noqa: BLE001  falha de rede nunca impede o uso
        pass


@app.get("/api/catalog")
def catalog():
    cfg = get_config()
    return {
        "version": updates.current_version(),
        "timezone": cfg.settings["timezone"],
        "today": datetime.now(cfg.tz).date().isoformat(),
        "countries": [{"code": c.code, "name": c.name} for c in cfg.countries.values()],
        "categories": [{"id": c.id, "name": c.name} for c in cfg.categories.values()],
        "sources": [{"id": s.id, "name": s.name, "country": s.country, "lang": s.lang} for s in cfg.sources.values()],
    }


def _normalize(req: SearchReq) -> dict:
    cfg = get_config()
    today = datetime.now(cfg.tz).date()
    if req.date_to < req.date_from:
        raise HTTPException(400, "Data final anterior à inicial.")
    if req.date_from > today:
        raise HTTPException(400, "Data inicial no futuro.")
    date_to = min(req.date_to, today)
    if (date_to - req.date_from).days + 1 > MAX_RANGE_DAYS:
        raise HTTPException(400, f"Intervalo máximo: {MAX_RANGE_DAYS} dias.")
    bad = [c for c in req.countries if c not in cfg.countries] + [s for s in req.sources if s not in cfg.sources] \
        + [c for c in req.categories if c not in cfg.categories]
    if bad:
        raise HTTPException(400, f"Identificadores desconhecidos: {bad[:5]}")
    if req.sources:
        srcs = [s for s in req.sources if not req.countries or cfg.sources[s].country in req.countries]
    else:
        srcs = [s.id for s in cfg.sources.values() if not req.countries or s.country in req.countries]
    if not srcs:
        raise HTTPException(400, "Nenhuma fonte selecionada.")
    cats = [c for c in cfg.categories if c in req.categories] or list(cfg.categories)
    return {"date_from": req.date_from, "date_to": date_to, "sources": sorted(set(srcs)), "categories": cats,
            "sort": "date" if req.sort == "date" else "relevance", "free_only": req.free_only}


def _key(n: dict) -> str:
    return hashlib.sha1(json.dumps(n, default=str, sort_keys=True).encode()).hexdigest()


@app.post("/api/search")
async def search(req: SearchReq):
    if DRAINING["on"]:
        raise HTTPException(503, "Atualização em andamento: o sistema reinicia em instantes.")
    n = _normalize(req)
    ACTIVITY["at"] = time.time()
    cfg = get_config()
    key = _key(n)
    today = datetime.now(cfg.tz).date()
    ttl = cfg.settings["cache"]["ttl_search_seconds"] if n["date_to"] < today - timedelta(days=1) else 600
    jid = uuid.uuid4().hex[:12]
    cached = None if req.refresh else get_store().search_get(key, ttl)
    if cached:
        JOBS[jid] = {"status": "done", "stage": "concluído (cache)", "done": len(n["sources"]),
                     "total": len(n["sources"]), "elapsed": 0, "sources": cached.get("_sources", []),
                     "result": cached, "error": None, "cached": True, "rev": 1}
    else:
        job = SearchJob(n)
        JOBS[jid] = job

        async def runner():
            try:
                await job.run()
                snap = job.snapshot()
                query = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in n.items() if k != "sources"}
                get_store().search_put(key, {**job.result, "_sources": snap["sources"],
                                             "_query": {**query, "sources": len(n["sources"]), "countries": len(
                                                 {cfg.sources[s].country for s in n["sources"] if s in cfg.sources})}})
            except Exception:  # noqa: BLE001  erro já registrado no job
                pass

        job.task = asyncio.create_task(runner())
    while len(JOBS) > 50:
        JOBS.popitem(last=False)
    return {"job_id": jid}


@app.get("/api/search/{job_id}")
def search_status(job_id: str, rev: int | None = None):
    """rev: última revisão recebida pelo cliente; o resultado só é reenviado quando muda."""
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "Pesquisa não encontrada.")
    if isinstance(job, dict):
        return {**job, "result": None} if rev == job["rev"] else job
    return job.snapshot(rev)


@app.post("/api/search/{job_id}/cancel")
async def search_cancel(job_id: str, request: Request):
    """Interrompe a pesquisa em andamento (botão "Cancelar pesquisa"); nada parcial vai para o cache."""
    _local_ui(request)
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "Pesquisa não encontrada.")
    task = getattr(job, "task", None)
    if isinstance(job, SearchJob) and job.status == "running" and task:
        task.cancel()
        job.status, job.stage = "cancelled", "cancelada"
    return {"status": job["status"] if isinstance(job, dict) else job.status}


@app.get("/api/fx")
async def fx():
    """Cotações oficiais (BCRA/BNA) em reais; atualizadas no máximo a cada hora."""
    return await get_fx()


@app.get("/api/weather")
async def weather(city: str | None = None):
    """Previsão de hoje e dos próximos 2 dias (Open-Meteo, CC BY 4.0) para uma cidade cadastrada."""
    return await almanac.get_weather(city)


@app.get("/api/agenda")
async def agenda():
    """Datas internacionais (ONU) e nacionais (BR, AO, ES, US) de hoje e dos próximos 6 dias."""
    return await almanac.get_agenda()


@app.get("/api/health")
def health():
    return {"ok": True, "version": updates.current_version(), "desktop": updates.DESKTOP}


# ── atualização (GitHub Releases) ──
LOOPBACK = {"127.0.0.1", "localhost"}


def _local_ui(request: Request) -> None:
    """Só a própria interface pode pedir (Host/Origin locais e cabeçalho próprio: bloqueia CSRF e DNS rebinding)."""
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    origin = request.headers.get("origin")
    o_host = origin.split("://", 1)[-1].rsplit(":", 1)[0] if origin else None
    if host not in LOOPBACK or (origin and o_host not in LOOPBACK) or request.headers.get("x-news-search") != "1":
        raise HTTPException(403, "Requisição não autorizada.")


def _updater(request: Request) -> None:
    _local_ui(request)
    if request.headers.get("x-update-token") != updates.TOKEN:
        raise HTTPException(403, "Token inválido.")


@app.get("/api/update/check")
async def update_check(force: bool = False):
    return await updates.check(force)


@app.get("/api/update/progress")
def update_progress():
    return updates.progress()


@app.post("/api/update/apply")
def update_apply(request: Request):
    _local_ui(request)
    try:
        win = desktop_api.HOST.windows_state() if desktop_api.HOST else None
        return updates.start(request.url.port or 8000, win)
    except (ValueError, RuntimeError, OSError) as e:
        raise HTTPException(409, str(e)) from e


@app.post("/api/update/ack")
def update_ack(request: Request):
    _local_ui(request)
    updates.acknowledge()
    return {"ok": True}


@app.post("/api/update/drain")
def update_drain(request: Request):
    _updater(request)
    DRAINING["on"] = True
    running = sum(1 for j in JOBS.values() if not isinstance(j, dict) and j.status == "running")
    return {"running": running}


@app.post("/api/update/undrain")
def update_undrain(request: Request):
    _updater(request)
    DRAINING["on"] = False
    return {"ok": True}


@app.post("/api/update/shutdown")
def update_shutdown(request: Request):
    """Encerra o motor de forma ordenada (banco fechado) para o atualizador substituir os arquivos."""
    _updater(request)
    DRAINING["on"] = True

    def stop():
        if desktop_api.HOST:  # aplicativo desktop: fecha janelas e bandeja antes de sair
            desktop_api.HOST.shutdown_for_update()
        get_store().close()
        os._exit(0)
    threading.Timer(0.5, stop).start()
    return {"ok": True}


DIST = ROOT_DIR / "frontend" / "dist"


@app.middleware("http")
async def _immutable_assets(request, call_next):
    """Arquivos de /assets têm hash no nome: cache permanente (filtros e bandeiras não geram requisições)."""
    resp = await call_next(request)
    if request.url.path.startswith("/assets/"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.url.path.startswith("/clima/"):  # paisagens do painel de tempo (nome sem hash): 1 dia
        resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
    if (DIST / "clima").is_dir():
        app.mount("/clima", StaticFiles(directory=DIST / "clima"), name="clima")

    @app.get("/")
    def index():
        # sempre revalidada: após uma atualização a página aponta para os novos /assets (o WebView2 guarda cache)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
