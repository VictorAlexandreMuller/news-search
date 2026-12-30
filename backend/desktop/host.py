"""Aplicativo desktop: um processo "host" (servidor local, bandeja, agendador) e as janelas em processos próprios.

  NewsSearchApp.exe                 abre (ou traz para a frente) a janela principal
  NewsSearchApp.exe --autostart     chamado pelo Windows ao entrar (respeita "iniciar minimizado"/"só o widget")
  NewsSearchApp.exe --widget|--news|--settings|--quit
  NewsSearchApp.exe --window main|widget --port N   (uso interno: processo de cada janela)
  NewsSearchApp.exe --selftest [--json]             (atualizador/instalador: valida a versão sem abrir nada)
  NewsSearchApp.exe --ensure-models                 (instalador/atualizador: instala e valida os modelos de IA)

Fechar a janela principal encerra o processo dela (libera a memória do WebView2); o host continua só se a opção
"Minimizar para a bandeja ao fechar" estiver ligada ou se o widget estiver aberto.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import logging.handlers
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

from desktop import winapi
from desktop.prefs import Prefs

PORTS = range(47800, 47810)
CHECK_EVERY = 6 * 3600
IDLE_RELEASE = 15 * 60  # modelos de IA saem da memória após 15 min sem janela principal nem pesquisa
log = logging.getLogger("newssearch.desktop")


def home() -> Path:
    from app.config import HOME
    return HOME


def self_cmd() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "desktop"]


def runtime_file() -> Path:
    return home() / "data" / "desktop-runtime.json"


def launcher_command(extra: str = "") -> str:
    """Comando estável para o Windows (atalho/inicialização): o lançador da instalação, não a pasta da versão."""
    if getattr(sys, "frozen", False):
        launcher = Path(sys.executable).resolve().parents[2] / "NewsSearch.exe"
        target = launcher if launcher.is_file() else Path(sys.executable)
        return f'"{target}" {extra}'.strip()
    return f'"{sys.executable}" -m desktop {extra}'.strip()


def _setup_logging() -> None:
    logs = home() / "data" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    h = logging.handlers.RotatingFileHandler(logs / "desktop.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(h)
    root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpcore", "fastembed", "urllib3"):  # uma linha por requisição HTTP: só avisos
        logging.getLogger(noisy).setLevel(logging.WARNING)
    if getattr(sys, "frozen", False) and sys.stderr is None:  # executável sem console
        err = logs / "desktop-stderr.log"
        try:  # sem rotação automática: acima de 1 MB, o anterior vira .1 (substituindo o mais antigo)
            if err.stat().st_size > 1_000_000:
                os.replace(err, err.with_name("desktop-stderr.log.1"))
        except OSError:
            pass
        f = open(err, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stderr = f


def _http(port: int, method: str, path: str, body: dict | None = None, token: str | None = None,
          timeout: float = 5) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=json.dumps(body or {}).encode() if method == "POST" else None,
                                 headers={"X-News-Search": "1", "Content-Type": "application/json",
                                          **({"X-Desktop-Token": token} if token else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


class Host:
    def __init__(self, args):
        self.args = args
        self.data = home() / "data"
        self.prefs = Prefs(self.data / "desktop.json")
        self.token = secrets.token_urlsafe(24)
        self.procs: dict[str, subprocess.Popen] = {}
        self.queues = {"main": queue.Queue(), "widget": queue.Queue()}
        self.quit_evt = threading.Event()
        self.lock = threading.RLock()
        self.port = 0
        self.loop: asyncio.AbstractEventLoop | None = None
        self.server = None
        self.tray = None
        self.update_state: dict = {}
        self.notified: str | None = None
        self.quitting = False
        self.screens: list[dict] = []

    # ── servidor ──
    def _pick_port(self) -> int:
        for p in PORTS:
            with socket.socket() as s:
                try:
                    s.bind(("127.0.0.1", p))
                    return p
                except OSError:
                    continue
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def _serve(self):
        import uvicorn
        from app.main import app
        cfg = uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning", access_log=False,
                             lifespan="on", log_config=None)
        self.server = uvicorn.Server(cfg)
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.run_until_complete(self.server.serve())

    def _wait_ready(self, limit=60) -> bool:
        t0 = time.time()
        while time.time() - t0 < limit:
            try:
                if _http(self.port, "GET", "/api/health", timeout=2).get("ok"):
                    return True
            except OSError:
                time.sleep(0.2)
        return False

    # ── ciclo de vida ──
    def run(self) -> int:
        os.environ["NEWS_SEARCH_DESKTOP"] = "1"
        self._first_run_migration()  # antes do servidor: o banco ainda não está aberto
        self.port = self._pick_port()
        from app import desktop_api
        desktop_api.HOST = self
        threading.Thread(target=self._serve, name="server", daemon=True).start()
        if not self._wait_ready():
            log.error("o servidor local não respondeu")
            winapi.message_box("O News Search não conseguiu iniciar o servidor local. Veja os registros em "
                               f"{self.data / 'logs'}.")
            return 2
        tmp = runtime_file().with_suffix(".tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "port": self.port, "token": self.token}), encoding="utf-8")
        os.replace(tmp, runtime_file())
        log.info("host %s na porta %s (home %s)", os.getpid(), self.port, home())
        self.sync_autostart()
        self._start_tray()
        self._initial_windows()
        threading.Thread(target=self._scheduler, name="scheduler", daemon=True).start()
        threading.Thread(target=self._confirm_start, name="confirm", daemon=True).start()
        while not self.quit_evt.wait(1.0):
            self._watch_children()
        self._shutdown()
        return 0

    def _confirm_start(self):
        """Inicialização confirmada (servidor + catálogo): apaga pending.txt, que faria o lançador voltar à versão
        anterior se esta versão não conseguisse iniciar (queda de energia ou falha logo após uma atualização)."""
        if not getattr(sys, "frozen", False):
            return
        pending = Path(sys.executable).resolve().parents[2] / "pending.txt"
        if not pending.exists():
            return
        try:
            from app.config import get_config
            if get_config().sources:
                pending.unlink(missing_ok=True)
                log.info("inicialização confirmada: pending.txt removido")
        except Exception as e:  # noqa: BLE001
            log.warning("inicialização não confirmada: %s", e)

    def _initial_windows(self):
        p = self.prefs.data
        a = self.args
        after = self._after_update()
        if a.autostart:
            if p["widget_only_autostart"]:
                self.open_widget()
                return
            if p["widget_enabled"]:
                self.open_widget()
            if not p["start_minimized"]:
                self.open_main()
            return
        if p["widget_enabled"] or a.widget or after.get("widget"):
            self.open_widget()
        if a.widget and not after.get("main"):
            return
        self.open_main("#/noticias" if a.news else "#/configuracoes" if a.settings else "")

    def _after_update(self) -> dict:
        """Depois de uma atualização, reabre as janelas que estavam abertas (o atualizador grava o estado)."""
        if not self.args.after_update:
            return {}
        try:
            from app import updates
            return (updates.progress().get("windows") or {})
        except Exception:  # noqa: BLE001
            return {}

    def _watch_children(self):
        with self.lock:
            for role, p in list(self.procs.items()):
                if p.poll() is None:
                    continue
                del self.procs[role]
                log.info("janela %s encerrada (código %s)", role, p.returncode)
                if self.quitting:
                    continue
                if role == "main" and not self.prefs.data["close_to_tray"] and "widget" not in self.procs:
                    self.request_quit("janela principal fechada")
                elif role == "widget" and p.returncode not in (0, None) and self.prefs.data["widget_enabled"]:
                    log.warning("widget encerrou com erro; não será reaberto automaticamente")

    def request_quit(self, why: str = ""):
        log.info("encerrando: %s", why)
        self.quitting = True
        self.quit_evt.set()

    def close_windows(self, timeout: float = 6):
        with self.lock:
            procs = dict(self.procs)
        for role in procs:
            self.queues[role].put({"cmd": "close"})
        t0 = time.time()
        for role, p in procs.items():
            try:
                p.wait(max(0.1, timeout - (time.time() - t0)))
                log.info("janela %s fechada em %.1f s", role, time.time() - t0)
            except subprocess.TimeoutExpired:
                log.warning("janela %s não fechou em %.0f s: encerrada à força", role, timeout)
                p.kill()
        with self.lock:
            self.procs.clear()

    def _shutdown(self):
        self.quitting = True
        self.close_windows()
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        if self.server:
            self.server.should_exit = True
        try:
            from app.store import get_store
            get_store().close()
        except Exception:  # noqa: BLE001
            pass
        runtime_file().unlink(missing_ok=True)
        log.info("encerrado")

    def shutdown_for_update(self):
        """Chamado por /api/update/shutdown: fecha janelas e bandeja antes de o motor sair."""
        self.quitting = True
        self.close_windows(timeout=8)
        if self.tray:
            try:
                self.tray.stop()
            except Exception:  # noqa: BLE001
                pass
        runtime_file().unlink(missing_ok=True)

    def windows_state(self) -> dict:
        with self.lock:
            return {r: self.procs[r].poll() is None for r in self.procs} | {
                k: False for k in ("main", "widget") if k not in self.procs}

    # ── janelas ──
    def _spawn(self, role: str, extra: list[str] | None = None) -> subprocess.Popen:
        env = {**os.environ, "NEWS_SEARCH_DESKTOP_TOKEN": self.token, "NEWS_SEARCH_HOME": str(home())}
        cmd = self_cmd() + ["--window", role, "--port", str(self.port)] + (extra or [])
        cwd = None if getattr(sys, "frozen", False) else str(Path(__file__).resolve().parents[1])
        p = subprocess.Popen(cmd, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                             creationflags=0x08000000 if os.name == "nt" else 0)  # CREATE_NO_WINDOW
        log.info("janela %s aberta (pid %s)", role, p.pid)
        return p

    def open_main(self, hash_: str = ""):
        with self.lock:
            p = self.procs.get("main")
            if p and p.poll() is None:
                for h in winapi.windows_of(p.pid):
                    winapi.bring_to_front(h)
                self.queues["main"].put({"cmd": "focus", "hash": hash_})
                return
            self.queues["main"] = queue.Queue()
            self.procs["main"] = self._spawn("main", ["--hash", hash_] if hash_ else [])
        threading.Thread(target=self._warmup, daemon=True).start()

    def _warmup(self):
        try:
            from app.engine.nlp import warmup
            warmup()
        except Exception as e:  # noqa: BLE001
            log.warning("pré-carregamento dos modelos falhou: %s", e)

    def open_widget(self):
        with self.lock:
            p = self.procs.get("widget")
            if p and p.poll() is None:
                for h in winapi.windows_of(p.pid):
                    winapi.bring_to_front(h)
                return
            self.queues["widget"] = queue.Queue()
            self.procs["widget"] = self._spawn("widget")

    def close_widget(self):
        with self.lock:
            p = self.procs.get("widget")
        if p and p.poll() is None:
            self.queues["widget"].put({"cmd": "close"})
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        with self.lock:
            self.procs.pop("widget", None)
        if "main" not in self.procs and not self.prefs.data["close_to_tray"] and not self.quitting:
            self.request_quit("widget fechado sem janela principal")

    def restart_widget(self):
        with self.lock:
            running = "widget" in self.procs and self.procs["widget"].poll() is None
        if running:
            p = self.procs["widget"]
            self.queues["widget"].put({"cmd": "close"})
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
            with self.lock:
                self.procs.pop("widget", None)
            self.open_widget()

    # ── comandos (segunda instância, bandeja, widget, interface) ──
    def handle(self, cmd: str, arg: str = "") -> dict:
        log.info("comando %s %s", cmd, arg)
        if cmd == "show":
            self.open_main(arg)
        elif cmd == "news":
            self.open_main("#/noticias")
        elif cmd == "settings":
            self.open_main("#/configuracoes")
        elif cmd == "widget_on":
            self.open_widget()
        elif cmd == "widget_off":
            threading.Thread(target=self.close_widget, daemon=True).start()
        elif cmd == "widget_restart":
            threading.Thread(target=self.restart_widget, daemon=True).start()
        elif cmd == "quit":
            self.request_quit("pedido do usuário")
        elif cmd == "check_updates":
            threading.Thread(target=self.check_updates, args=(True,), daemon=True).start()
        elif cmd == "update_now":
            return self.update_now()
        elif cmd == "update_prompt":  # bandeja/widget: aviso com versões, novidades e "Atualizar agora"/"Mais tarde"
            self.open_main("#/atualizacao")
        elif cmd == "autostart":
            pass
        else:
            return {"ok": False, "error": "comando desconhecido"}
        return {"ok": True}

    def apply_settings(self, old: dict, new: dict):
        self.sync_autostart()
        if new["widget_enabled"] and not old["widget_enabled"]:
            self.open_widget()
        elif not new["widget_enabled"] and old["widget_enabled"]:
            threading.Thread(target=self.close_widget, daemon=True).start()
        elif new["widget_enabled"] and new["widget"] != old["widget"]:
            keys = ("on_top", "width", "height", "monitor", "x", "y")  # aplicados na hora, sem reabrir o widget
            moved = any(new["widget"].get(k) != old["widget"].get(k) for k in keys)
            self.queues["widget"].put({"cmd": "place" if moved else "settings"})
        elif new["widget_enabled"] and new["theme"] != old["theme"]:
            self.queues["widget"].put({"cmd": "settings"})
        if self.tray:
            self.tray.update_menu()

    def sync_autostart(self):
        p = self.prefs.data
        try:
            winapi.set_autostart(launcher_command("--autostart")
                                 if p["autostart"] or p["widget_only_autostart"] else None)
        except OSError as e:
            log.warning("inicialização com o Windows: %s", e)

    # ── atualizações ──
    def _run_async(self, coro, timeout=30):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def check_updates(self, force: bool = False) -> dict:
        from app import updates
        try:
            res = self._run_async(updates.check(force))
        except Exception as e:  # noqa: BLE001
            log.warning("verificação de atualização falhou: %s", e)
            return {}
        self.update_state = res
        log.info("atualizações: %s (atual %s, última %s, erro %s)", res.get("status"), res.get("current"),
                 res.get("latest"), res.get("error"))
        if res.get("available") and self.notified != res.get("latest"):
            self.notified = res["latest"]
            self.notify(f"Versão {res['latest']} disponível (instalada: {res['current']}). "
                        "Abra o News Search para atualizar em um clique.", "Atualização do News Search")
            self.queues["main"].put({"cmd": "update"})
            self.queues["widget"].put({"cmd": "reload"})
        elif force and self.tray:
            msg = {"updated": f"Sistema atualizado (versão {res.get('current')}).",
                   "error": f"Não foi possível verificar atualizações: {res.get('error')}"}.get(res.get("status"))
            if msg and "main" not in self.procs:
                self.notify(msg, "News Search")
        if self.tray:
            self.tray.update_menu()
        return res

    def update_now(self) -> dict:
        from app import updates
        try:
            return updates.start(self.port, self.windows_state())
        except (ValueError, RuntimeError, OSError) as e:
            self.notify(f"Não foi possível iniciar a atualização: {e}", "News Search")
            return {"ok": False, "error": str(e)}

    def _scheduler(self):
        """Verifica atualizações ao iniciar, a cada 6 h, na volta da internet e da suspensão (com cache, ETag e
        respeito ao limite da API); também libera os modelos de IA quando ociosos."""
        last_check = 0.0
        retry_at = 0.0
        fails = 0
        wall = time.time()
        was_online = winapi.online()
        while not self.quit_evt.wait(30):
            now = time.time()
            resumed = now - wall > 120  # o computador estava suspenso
            wall = now
            on = winapi.online()
            restored = was_online is False and on
            was_online = on
            due = now - last_check >= CHECK_EVERY or resumed or restored or (retry_at and now >= retry_at)
            if last_check == 0.0 or due:
                if resumed or restored:
                    log.info("verificando atualizações: %s", "retorno da suspensão" if resumed else "internet de volta")
                res = self.check_updates()
                last_check = now
                if res.get("status") == "error":
                    fails += 1
                    retry_at = now + min(3600, 300 * 2 ** (fails - 1))  # 5, 10, 20, 40, 60 min
                else:
                    fails, retry_at = 0, 0.0
            self._release_idle_models(now)

    def _release_idle_models(self, now: float):
        try:
            from app import main
            from app.engine import nlp
        except Exception:  # noqa: BLE001
            return
        busy = "main" in self.procs or main.busy() or now - main.ACTIVITY["at"] < IDLE_RELEASE
        if not busy and nlp.release():
            log.info("modelos de IA liberados da memória (ociosos)")

    # ── bandeja ──
    def notify(self, msg: str, title: str):
        try:
            if self.tray:
                self.tray.notify(msg, title)
        except Exception as e:  # noqa: BLE001
            log.warning("notificação: %s", e)

    def _start_tray(self):
        try:
            import pystray
            from PIL import Image
        except ImportError as e:
            log.warning("bandeja indisponível: %s", e)
            return
        icon_path = Path(__file__).with_name("assets") / "icon-64.png"
        img = Image.open(icon_path) if icon_path.is_file() else Image.new("RGB", (64, 64), "#141414")
        M = pystray.MenuItem

        def upd_text(_):
            s = self.update_state
            if s.get("available"):
                return f"Atualizar para a versão {s.get('latest')}"
            return "Verificar atualizações"

        def upd_action(_icon, _item):
            if self.update_state.get("available"):
                self.open_main("#/atualizacao")
            else:
                threading.Thread(target=self.check_updates, args=(True,), daemon=True).start()

        def widget_toggle(_icon, _item):
            on = not self.prefs.data["widget_enabled"]
            old = dict(self.prefs.data)
            new = self.prefs.update({"widget_enabled": on})
            self.apply_settings(old, new)

        menu = pystray.Menu(
            M("Abrir o News Search", lambda *_: self.open_main(), default=True),
            M("Notícias da última pesquisa", lambda *_: self.open_main("#/noticias")),
            M("Widget na área de trabalho", widget_toggle, checked=lambda _: self.prefs.data["widget_enabled"]),
            pystray.Menu.SEPARATOR,
            M(upd_text, upd_action),
            M("Configurações", lambda *_: self.open_main("#/configuracoes")),
            pystray.Menu.SEPARATOR,
            M("Sair do News Search", lambda *_: self.request_quit("menu da bandeja")),
        )
        self.tray = pystray.Icon("NewsSearch", img, "News Search", menu)
        threading.Thread(target=self.tray.run, name="tray", daemon=True).start()

    # ── migração da instalação anterior (scripts) ──
    def _first_run_migration(self):
        try:
            from desktop import migrate
            res = migrate.auto(home())
            if res:
                log.info("migração: %s", res)
        except Exception as e:  # noqa: BLE001
            log.exception("migração automática falhou: %s", e)


# ── entrada ──
def _forward(args) -> int:
    """Outra instância já roda: entrega o pedido a ela (e, com --quit, espera ela sair)."""
    rt = None
    for _ in range(100):
        try:
            rt = json.loads(runtime_file().read_text(encoding="utf-8"))
            break
        except (OSError, ValueError):
            time.sleep(0.2)
    if not rt:
        return 3
    cmd = "quit" if args.quit else "widget_on" if args.widget else "news" if args.news else \
        "settings" if args.settings else "autostart" if args.autostart else "show"
    winapi.allow_foreground()
    for _ in range(50):
        try:
            _http(rt["port"], "POST", "/api/desktop/ipc", {"cmd": cmd}, rt["token"])
            break
        except OSError:
            time.sleep(0.2)
    else:
        return 4
    if args.quit:
        from updater import pid_alive
        t0 = time.time()
        while pid_alive(int(rt["pid"])) and time.time() - t0 < 30:
            time.sleep(0.2)
    return 0


def _migrate(as_json: bool) -> int:
    rep: dict = {"ok": False}
    try:
        from app import store as S
        st = S.get_store()
        db = st._db
        rep = {"ok": True, "schema": db.execute("PRAGMA user_version").fetchone()[0],
               "articles": db.execute("SELECT count(*) FROM article").fetchone()[0],
               "integrity": db.execute("PRAGMA quick_check").fetchone()[0]}
        rep["ok"] = rep["integrity"] == "ok"
        db.close()
    except Exception as e:  # noqa: BLE001
        rep = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if sys.stdout is not None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
        sys.stdout.write(json.dumps(rep, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0 if rep["ok"] else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="NewsSearch")
    ap.add_argument("--window", choices=("main", "widget"))
    ap.add_argument("--port", type=int)
    ap.add_argument("--hash", default="")
    ap.add_argument("--autostart", action="store_true")
    ap.add_argument("--widget", action="store_true")
    ap.add_argument("--news", action="store_true")
    ap.add_argument("--settings", action="store_true")
    ap.add_argument("--quit", action="store_true")
    ap.add_argument("--after-update", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--ensure-models", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--migrate", action="store_true")
    args, _ = ap.parse_known_args(argv)
    winapi.dpi_aware()
    if args.window:
        from desktop.window import run_window
        return run_window(args.window, args.port, args.hash)
    if args.migrate:  # atualizador (etapa 8): migra o banco real com esta versão, sem abrir nada
        return _migrate(args.json)
    if args.selftest or args.ensure_models:
        from desktop.selftest import run
        return run(ensure_models=args.ensure_models, as_json=args.json, log=args.log)
    _setup_logging()
    if not winapi.single_instance():
        return _forward(args)
    if args.quit:
        return 0
    try:
        return Host(args).run()
    except Exception:
        log.exception("falha fatal do host")
        raise
