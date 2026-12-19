"""API local do aplicativo desktop (configurações, widget, comandos, diagnóstico) e manchetes da última pesquisa.

No modo navegador (scripts) HOST é None: /api/desktop responde {"desktop": false} e o resto recusa com 404.
"""
from __future__ import annotations

import queue
import time
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException, Request

from . import updates
from .config import FROZEN, HOME, get_config
from .store import get_store

router = APIRouter()
HOST = None  # desktop.host.Host quando o aplicativo desktop está rodando
LOOPBACK = {"127.0.0.1", "localhost"}
UI_COMMANDS = {"show", "news", "settings", "widget_on", "widget_off", "check_updates", "update_now", "update_prompt",
               "quit"}


def _local(request: Request) -> None:
    host = (request.headers.get("host") or "").rsplit(":", 1)[0]
    origin = request.headers.get("origin")
    o_host = origin.split("://", 1)[-1].rsplit(":", 1)[0] if origin else None
    if host not in LOOPBACK or (origin and o_host not in LOOPBACK) or request.headers.get("x-news-search") != "1":
        raise HTTPException(403, "Requisição não autorizada.")


def _host(request: Request, token: bool = False):
    _local(request)
    if HOST is None:
        raise HTTPException(404, "Disponível só no aplicativo desktop.")
    if token and request.headers.get("x-desktop-token") != HOST.token:
        raise HTTPException(403, "Token inválido.")
    return HOST


def _tail(path: Path, lines: int = 80) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 64 * 1024))
            return "\n".join(f.read().decode("utf-8", "replace").splitlines()[-lines:])
    except OSError:
        return ""


@router.get("/api/desktop")
def desktop_info():
    if HOST is None:
        return {"desktop": False}
    from desktop import winapi
    from desktop.host import launcher_command
    inst = updates.install_dir()
    return {"desktop": True, "version": updates.current_version(), "settings": HOST.prefs.data,
            "monitors": [{"index": m["index"], "label": f"{'Principal' if m['primary'] else 'Monitor ' + str(m['index'] + 1)}"
                          f" · {m['width']}×{m['height']}"} for m in winapi.monitors()],
            "autostart_registered": winapi.get_autostart() == launcher_command("--autostart"),
            "home": str(HOME), "install": str(inst) if inst else None, "frozen": FROZEN,
            "windows": HOST.windows_state()}


@router.post("/api/desktop/settings")
def desktop_settings(request: Request, body: dict = Body(...)):
    h = _host(request)
    old = dict(h.prefs.data)
    # mescla só o que mudou (o widget pode ter sido arrastado depois que a tela de configurações abriu)
    new = h.prefs.update({k: v for k, v in body.items() if k != "main"})
    h.apply_settings(old, new)
    return {"settings": new}


@router.post("/api/desktop/settings/reset")
def desktop_reset(request: Request):
    h = _host(request)
    old = dict(h.prefs.data)
    main = old.get("main")
    new = h.prefs.reset()
    if main:
        new = h.prefs.update({"main": main})  # tamanho da janela não é "configuração"
    h.apply_settings(old, new)
    return {"settings": new}


@router.post("/api/desktop/command")
def desktop_command(request: Request, body: dict = Body(...)):
    h = _host(request)
    cmd = str(body.get("cmd", ""))
    if cmd not in UI_COMMANDS:
        raise HTTPException(400, "Comando inválido.")
    return h.handle(cmd, str(body.get("arg", ""))[:200])


@router.post("/api/desktop/ipc")
def desktop_ipc(request: Request, body: dict = Body(...)):
    h = _host(request, token=True)
    return h.handle(str(body.get("cmd", "")), str(body.get("arg", ""))[:200])


@router.get("/api/desktop/wait")
def desktop_wait(request: Request, role: str):
    """Long-poll das janelas: devolve o próximo comando do host (ou {} após 25 s)."""
    h = _host(request, token=True)
    if role not in h.queues:
        raise HTTPException(400, "Janela inválida.")
    try:
        return h.queues[role].get(timeout=25)
    except queue.Empty:
        return {}


@router.post("/api/desktop/widget/geometry")
def widget_geometry(request: Request, body: dict = Body(...)):
    h = _host(request, token=True)
    if h.prefs.data["widget"]["locked"]:
        return {"ok": False}
    geo = {k: int(body[k]) for k in ("x", "y", "monitor") if isinstance(body.get(k), (int, float))}
    if "x" in geo and "y" in geo:
        h.prefs.update({"widget": geo})  # só a geometria: não dispara apply_settings (o widget já está lá)
    return {"ok": True}


@router.post("/api/desktop/main/geometry")
def main_geometry(request: Request, body: dict = Body(...)):
    h = _host(request, token=True)
    h.prefs.update({"main": {k: body[k] for k in ("width", "height", "maximized") if k in body}})
    return {"ok": True}


@router.get("/api/desktop/diagnostics")
def desktop_diagnostics(request: Request):
    _host(request)
    work = HOME / "data" / "update"
    return {"version": updates.current_version(), "install": str(updates.install_dir() or ""), "home": str(HOME),
            "check": updates._result(updates.U.read_json(updates.CHECK_FILE) or {}),
            "last_update": updates.progress(), "update_log": _tail(work / "update.log"),
            "desktop_log": _tail(HOME / "data" / "logs" / "desktop.log", 60)}


@router.post("/api/desktop/migrate")
def desktop_migrate(request: Request, body: dict = Body(...)):
    _host(request)
    from desktop import migrate
    try:
        return migrate.manual(HOME, str(body.get("path", "")))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/api/desktop/legacy")
def desktop_legacy(request: Request):
    _host(request)
    from desktop import migrate
    return migrate.status(HOME)


# ── manchetes e última pesquisa (sem modelos de IA: só o resultado já gravado) ──
@router.get("/api/search/last")
def search_last():
    payload, created = get_store().search_last()
    if not payload:
        return {"status": "empty"}
    return {"status": "done", "stage": "concluído (última pesquisa)", "result": payload, "created_at": created,
            "query": _last_query(payload), "sources": payload.get("_sources", []), "rev": 1, "error": None}


def _last_query(payload: dict) -> dict:
    """Resumo da pauta. Pesquisas gravadas antes da versão desktop não guardam o período: deriva só o que o próprio
    resultado comprova (fontes consultadas, países delas, editorias) e deixa o período vazio (nunca estimado)."""
    q = payload.get("_query")
    if q:
        return q
    cfg = get_config()
    ids = [s.get("id") for s in payload.get("_sources", []) if isinstance(s, dict)]
    return {"date_from": None, "date_to": None, "categories": [c.get("id") for c in payload.get("categories", [])],
            "sources": len(ids), "countries": len({cfg.sources[i].country for i in ids if i in cfg.sources}),
            "free_only": False, "legacy": True}


@router.get("/api/headlines")
def headlines(limit: int = 12):
    """Principais manchetes da última pesquisa: as mais relevantes de cada editoria, alternando editorias."""
    payload, created = get_store().search_last()
    if not payload:
        return {"items": [], "created_at": None}
    limit = max(1, min(40, limit))
    cats = [c for c in payload.get("categories", []) if c.get("items")]
    out, i = [], 0
    while len(out) < limit and any(i < len(c["items"]) for c in cats):
        for c in cats:
            if i < len(c["items"]) and len(out) < limit:
                it = c["items"][i]
                out.append({k: it.get(k) for k in ("title", "url", "source", "source_country", "published", "access")}
                           | {"category": c.get("name")})
        i += 1
    names = {c.id: c.name for c in get_config().categories.values()}
    q = payload.get("_query") or {}
    return {"items": out, "created_at": created, "period": [q.get("date_from"), q.get("date_to")],
            "categories": [names.get(c, c) for c in q.get("categories", [])], "now": time.time()}
