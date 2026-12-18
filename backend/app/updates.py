"""Verificação de atualizações (GitHub Releases, API pública sem token) e disparo do atualizador independente."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

import certifi
import httpx

import updater as U

from .config import BASE_DIR, get_config

ROOT = BASE_DIR.parent
WORK = BASE_DIR / "data" / "update"
CHECK_FILE = WORK / "check.json"
PROGRESS_FILE = WORK / "progress.json"
LOCK = WORK / "update.lock"
TTL = 15 * 60          # sem nova consulta à API por 15 min (manual: 30 s)
TIMEOUT = 8.0
TOKEN = secrets.token_urlsafe(32)   # autoriza o atualizador a pausar e encerrar este processo
_lock = asyncio.Lock()


def current_version() -> str:
    return U.read_version(ROOT)


def _result(cache: dict, error: str | None = None) -> dict:
    cur = current_version()
    rel = cache.get("release")
    available = bool(rel and U.is_newer(rel["version"], cur))
    return {"current": cur, "latest": rel["version"] if rel else None, "available": available,
            "notes": rel["notes"] if available else "", "published_at": rel.get("published_at") if rel else None,
            "checked_at": cache.get("checked_at"), "error": error or cache.get("error"),
            "updating": _lock_alive()}


async def check(force: bool = False) -> dict:
    """Release estável mais recente (cache em disco, ETag, timeout e respeito ao limite de requisições)."""
    async with _lock:
        cache = U.read_json(CHECK_FILE) or {}
        now = time.time()
        if now < cache.get("rate_reset", 0):
            return _result(cache, "Limite de consultas do GitHub atingido; nova verificação após "
                                  + time.strftime("%H:%M", time.localtime(cache["rate_reset"])))
        if now - cache.get("checked_at", 0) < (30 if force else TTL) and "error" not in cache:
            return _result(cache)
        cfg = U.settings()
        headers = {"Accept": "application/vnd.github+json", "User-Agent": U.UA, "X-GitHub-Api-Version": "2022-11-28"}
        if cache.get("etag") and cache.get("api") == cfg["api"]:
            headers["If-None-Match"] = cache["etag"]
        error = None
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, verify=U.ssl_context()) as c:
                r = await c.get(cfg["latest_url"], headers=headers)
            if r.status_code == 304:
                pass
            elif r.status_code == 200:
                cache.update(release=U.release_info(r.json()), etag=r.headers.get("etag"), api=cfg["api"])
            elif r.status_code == 404:  # repositório sem release estável
                cache.update(release=None, etag=None, api=cfg["api"])
            elif r.status_code in (403, 429):
                reset = r.headers.get("x-ratelimit-reset")
                retry = r.headers.get("retry-after")
                cache["rate_reset"] = int(reset) if reset and reset.isdigit() else now + int(retry or 900)
                error = "Limite de consultas do GitHub atingido; tente mais tarde."
            else:
                error = f"GitHub respondeu HTTP {r.status_code}."
        except (httpx.HTTPError, ValueError, OSError) as e:
            error = f"Sem conexão com o GitHub: {U.explain_error(e)[0]}."
        cache["checked_at"] = now
        if error:
            cache["error"] = error
        else:
            cache.pop("error", None)
        U.write_json(CHECK_FILE, cache)
        return _result(cache, error)


def _lock_alive() -> bool:
    try:
        return U.pid_alive(int(LOCK.read_text().strip()))
    except (OSError, ValueError):
        return False


def progress() -> dict:
    return U.read_json(PROGRESS_FILE) or {"state": "idle"}


def acknowledge() -> None:
    p = U.read_json(PROGRESS_FILE)
    if p and p.get("state") != "running":
        p["seen"] = True
        U.write_json(PROGRESS_FILE, p)


def _vendor_tls(dest: Path) -> None:
    """O atualizador roda com o Python base (-I, fora do .venv): leva cópias do truststore (verificador do Windows) e
    das raízes do certifi. Sem elas ele ainda valida com o repositório do Windows, mas pode falhar em PC novo."""
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    shutil.copy2(certifi.where(), dest / "cacert.pem")
    try:
        import truststore
        shutil.copytree(Path(truststore.__file__).parent, dest / "truststore",
                        ignore=shutil.ignore_patterns("__pycache__"))
    except ImportError:
        pass


def start(port: int) -> dict:
    """Inicia o atualizador num processo independente (sobrevive ao encerramento deste servidor)."""
    cache = U.read_json(CHECK_FILE) or {}
    rel = cache.get("release")
    if not rel or not U.is_newer(rel["version"], current_version()):
        raise ValueError("Nenhuma atualização disponível.")
    if not U.acquire_lock(LOCK):
        raise RuntimeError("Já existe uma atualização em andamento.")
    try:
        run = WORK / "run"
        run.mkdir(parents=True, exist_ok=True)
        script = run / "updater.py"  # cópia: a atualização substitui o original
        script.write_bytes((BASE_DIR / "updater.py").read_bytes())
        _vendor_tls(run / "vendor")
        job = run / f"job-{secrets.token_hex(6)}.json"
        job.write_text(json.dumps({"root": str(ROOT), "port": port, "token": TOKEN, "pid": os.getpid(),
                                   "db": str(BASE_DIR / get_config().settings["cache"]["path"]), "release": rel}),
                       encoding="utf-8")
        U.write_json(PROGRESS_FILE, {"state": "running", "percent": 0, "step": "start", "from": current_version(),
                                     "to": rel["version"], "label": "Iniciando o atualizador", "updated": time.time()})
        py = getattr(sys, "_base_executable", None) or sys.executable  # Python base: o .venv pode ser trocado
        cmd = [py, "-I", str(script), "--run", str(job)]
        if os.name == "nt":
            base = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            try:
                p = subprocess.Popen(cmd, creationflags=base | 0x01000000, close_fds=True,  # BREAKAWAY_FROM_JOB
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                p = subprocess.Popen(cmd, creationflags=base, close_fds=True, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            p = subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        LOCK.write_text(str(p.pid))
        return {"started": True, "to": rel["version"]}
    except Exception:
        LOCK.unlink(missing_ok=True)
        raise
