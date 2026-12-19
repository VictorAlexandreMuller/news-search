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

from .config import BASE_DIR, FROZEN, HOME, ROOT_DIR, get_config

ROOT = ROOT_DIR
WORK = HOME / "data" / "update"
# Aplicativo executável: pacote próprio no release e atualizador independente (NewsSearchUpdate.exe). Fora do
# executável, NEWS_SEARCH_DESKTOP=1 + NEWS_SEARCH_INSTALL simulam o modo (testes a partir do código-fonte).
DESKTOP = FROZEN or os.environ.get("NEWS_SEARCH_DESKTOP") == "1"


def install_dir() -> Path | None:
    """Pasta da instalação (…/News Search): o executável fica em app/<versão>/NewsSearchApp.exe."""
    if FROZEN:
        return Path(sys.executable).resolve().parents[2]
    env = os.environ.get("NEWS_SEARCH_INSTALL")
    return Path(env) if env else None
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
    error = error or cache.get("error")
    pending = cache.get("unpackaged")  # versão mais nova publicada sem o pacote deste tipo de instalação
    if pending and not U.is_newer(pending, cur):
        pending = None
    # "updated" só com consulta bem-sucedida: falha nunca aparece como "sistema atualizado"
    status = "available" if available else "error" if error else "pending" if pending else \
        "updated" if cache.get("last_ok") else "unknown"
    return {"current": cur, "latest": rel["version"] if rel else None, "available": available, "status": status,
            "notes": rel["notes"] if available else "", "published_at": rel.get("published_at") if rel else None,
            "checked_at": cache.get("checked_at"), "last_ok": cache.get("last_ok"), "error": error,
            "unpackaged": pending, "desktop": DESKTOP, "updating": _lock_alive()}


async def check(force: bool = False) -> dict:
    """Release estável mais recente (cache em disco, ETag, timeout e respeito ao limite de requisições)."""
    async with _lock:
        cfg = U.settings()
        cache = U.read_json(CHECK_FILE) or {}
        if cache.get("api") not in (None, cfg["api"]):  # outro endereço (ex.: API de teste): consulta descartada
            cache = {}
        now = time.time()
        if now < cache.get("rate_reset", 0):
            return _result(cache, "Limite de consultas do GitHub atingido; nova verificação após "
                                  + time.strftime("%H:%M", time.localtime(cache["rate_reset"])))
        if now - cache.get("checked_at", 0) < (30 if force else TTL) and "error" not in cache:
            return _result(cache)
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
                data = r.json()
                tag = str(data.get("tag_name", "")) if isinstance(data, dict) else ""
                info = U.release_info(data, desktop=DESKTOP)
                cache.update(release=info, etag=r.headers.get("etag"), api=cfg["api"],
                             unpackaged=tag[1:] if not info and U.parse_version(tag) else None)
            elif r.status_code == 404:  # repositório sem release estável
                cache.update(release=None, etag=None, api=cfg["api"], unpackaged=None)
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
            cache["last_ok"] = now
        U.write_json(CHECK_FILE, cache)
        return _result(cache, error)


def _lock_alive() -> bool:
    try:
        return U.pid_alive(int(LOCK.read_text().strip()))
    except (OSError, ValueError):
        return False


def progress() -> dict:
    p = U.read_json(PROGRESS_FILE) or {"state": "idle"}
    # atualizador encerrado sem concluir (falha ao iniciar, processo finalizado, desligamento): nunca "em andamento"
    if p.get("state") == "running" and time.time() - float(p.get("updated") or 0) > 20 and not _lock_alive():
        p.update(state="failed", failed_step=p.get("step"), component="atualizador",
                 cause="o atualizador foi encerrado antes de concluir",
                 hint="Nada foi aplicado ou a versão anterior foi mantida. Tente de novo; se persistir, execute o "
                      "NewsSearch-Repair.exe.", log_file=str(WORK / "update.log"))
        U.write_json(PROGRESS_FILE, p)
        LOCK.unlink(missing_ok=True)
    return p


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


def _detached(cmd: list, cwd: Path | None = None) -> subprocess.Popen:
    if os.name == "nt":
        base = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        kw = dict(close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                  cwd=cwd)
        try:
            return subprocess.Popen(cmd, creationflags=base | 0x01000000, **kw)  # BREAKAWAY_FROM_JOB
        except OSError:
            return subprocess.Popen(cmd, creationflags=base, **kw)
    return subprocess.Popen(cmd, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, cwd=cwd)


def _prune_jobs(run: Path, max_age: float = 86400) -> None:
    """Pedidos de atualização antigos (job-*.json): o atualizador só lê o seu ao iniciar."""
    for old in run.glob("job-*.json"):
        try:
            if time.time() - old.stat().st_mtime > max_age:
                old.unlink()
        except OSError:
            pass


def _start_desktop(port: int, rel: dict, windows: dict) -> dict:
    """Executável: o atualizador independente é copiado para fora da pasta da versão e roda destacado (a pasta antiga
    só é apagada depois de a nova versão ser validada)."""
    inst = install_dir()
    if not inst:
        raise RuntimeError("Pasta da instalação desconhecida.")
    run = WORK / "run"
    run.mkdir(parents=True, exist_ok=True)
    _prune_jobs(run)
    tag = secrets.token_hex(6)
    job = run / f"job-{tag}.json"
    job.write_text(json.dumps({"mode": "desktop", "install": str(inst), "home": str(HOME), "port": port,
                               "token": TOKEN, "pid": os.getpid(), "current": current_version(), "release": rel,
                               "windows": windows}), encoding="utf-8")
    if FROZEN:
        src = Path(sys.executable).with_name("NewsSearchUpdate.exe")
        for old in run.glob("NewsSearchUpdate*.exe"):  # cópias anteriores (as ainda abertas ficam para a próxima)
            try:
                old.unlink()
            except OSError:
                pass
        exe = run / f"NewsSearchUpdate-{tag}.exe"  # nome próprio: uma janela de resultado ainda aberta não trava
        shutil.copy2(src, exe)
        cmd, cwd = [str(exe), "--run", str(job)], run
    else:
        cmd, cwd = [sys.executable, "-m", "desktop.updater_app", "--run", str(job)], BASE_DIR
    U.write_json(PROGRESS_FILE, {"state": "running", "percent": 0, "step": "start", "from": current_version(),
                                 "to": rel["version"], "label": "Iniciando o atualizador", "updated": time.time()})
    return {"proc": _detached(cmd, cwd)}


def start(port: int, windows: dict | None = None) -> dict:
    """Inicia o atualizador num processo independente (sobrevive ao encerramento deste servidor)."""
    cache = U.read_json(CHECK_FILE) or {}
    rel = cache.get("release")
    if not rel or not U.is_newer(rel["version"], current_version()):
        raise ValueError("Nenhuma atualização disponível.")
    if not U.acquire_lock(LOCK):
        raise RuntimeError("Já existe uma atualização em andamento.")
    try:
        if DESKTOP:
            p = _start_desktop(port, rel, windows or {})["proc"]
            LOCK.write_text(str(p.pid))
            return {"started": True, "to": rel["version"]}
        run = WORK / "run"
        run.mkdir(parents=True, exist_ok=True)
        _prune_jobs(run)
        script = run / "updater.py"  # cópia: a atualização substitui o original
        script.write_bytes((BASE_DIR / "updater.py").read_bytes())
        _vendor_tls(run / "vendor")
        job = run / f"job-{secrets.token_hex(6)}.json"
        job.write_text(json.dumps({"root": str(ROOT), "port": port, "token": TOKEN, "pid": os.getpid(),
                                   "db": str(HOME / get_config().settings["cache"]["path"]), "release": rel}),
                       encoding="utf-8")
        U.write_json(PROGRESS_FILE, {"state": "running", "percent": 0, "step": "start", "from": current_version(),
                                     "to": rel["version"], "label": "Iniciando o atualizador", "updated": time.time()})
        py = getattr(sys, "_base_executable", None) or sys.executable  # Python base: o .venv pode ser trocado
        p = _detached([py, "-I", str(script), "--run", str(job)])
        LOCK.write_text(str(p.pid))
        return {"started": True, "to": rel["version"]}
    except Exception:
        LOCK.unlink(missing_ok=True)
        raise
