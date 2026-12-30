"""Processo de uma janela (principal ou widget): WebView2 via pywebview apontando para o servidor local do host.

Cada janela é um processo: fechar libera toda a memória do navegador embutido. Comandos do host chegam por long-poll
(/api/desktop/wait); a interface fala com o host pela API local (cabeçalho anti-CSRF + token do host).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from desktop import winapi

TOKEN = os.environ.get("NEWS_SEARCH_DESKTOP_TOKEN", "")
PAPER = {"light": "#F8F5EE", "dark": "#171512"}  # --color-paper da interface em cada tema


def _req(port: int, method: str, path: str, body: dict | None = None, timeout: float = 5):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                               data=json.dumps(body or {}).encode() if method == "POST" else None,
                               headers={"X-News-Search": "1", "X-Desktop-Token": TOKEN,
                                        "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read() or b"{}")


class Api:
    """Exposto ao JavaScript como window.pywebview.api (só nesta janela)."""

    def __init__(self, port: int, role: str):
        # atributos com "_": o pywebview não os expõe ao JavaScript (expor a janela travaria a inicialização)
        self._port, self._role, self._window = port, role, None

    def command(self, cmd: str, arg: str = ""):
        winapi.allow_foreground()  # o clique foi aqui: autoriza o host a trazer a janela principal para a frente
        return _req(self._port, "POST", "/api/desktop/ipc", {"cmd": cmd, "arg": arg})

    def close(self):
        if self._role == "widget":
            return self.command("widget_off")
        self._window.destroy()
        return {"ok": True}

    def minimize(self):
        self._window.minimize()
        return {"ok": True}


def run_window(role: str, port: int, hash_: str = "") -> int:
    import logging
    winapi.dpi_aware()  # coordenadas reais (GetWindowRect/SetWindowPos) em telas com escala
    import webview
    from app.config import HOME
    logs = HOME / "data" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=logs / f"window-{role}.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("newssearch.window")
    if sys.stderr is None:  # executável sem console
        sys.stdout = sys.stderr = open(logs / f"window-{role}.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115

    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    webview.settings["ALLOW_DOWNLOADS"] = False
    info = {}
    for _ in range(50):
        try:
            info = _req(port, "GET", "/api/desktop")
            break
        except OSError:
            time.sleep(0.2)
    prefs = info.get("settings") or {}
    api = Api(port, role)
    paper = PAPER.get(prefs.get("theme"), PAPER["light"])
    base = f"http://127.0.0.1:{port}/"
    m = prefs.get("main") or {}
    if role == "main":
        win = webview.create_window("News Search", base + (hash_ or ""), js_api=api, width=m.get("width", 1380),
                                    height=m.get("height", 900), min_size=(960, 640), maximized=m.get("maximized", False),
                                    background_color=paper, text_select=True)
    else:
        w = prefs.get("widget") or {}
        g = winapi.widget_geometry(w)  # o pywebview mistura pixels reais e lógicos: posição exata via Win32 ao abrir
        win = webview.create_window("News Search — Widget", base + "#/widget", js_api=api,
                                    width=round(g["width"] / g["scale"]), height=round(g["height"] / g["scale"]),
                                    x=round(g["x"] / g["scale"]), y=round(g["y"] / g["scale"]), frameless=True, easy_drag=False,
                                    on_top=bool(w.get("on_top")), transparent=True, resizable=False, shadow=False,
                                    background_color=paper, text_select=False)
    api._window = win
    state = {"max": bool(prefs.get("main", {}).get("maximized")) if role == "main" else False, "moved": 0.0, "xy": None}

    def on_shown():
        if role == "main" and not state["max"]:  # tamanho pedido × informado (bordas/título): salvo sem encolher
            time.sleep(0.3)
            state["dw"] = max(0, (m.get("width", 1380) - win.width)) if win.width else 0
            state["dh"] = max(0, (m.get("height", 900) - win.height)) if win.height else 0
        if role == "widget":
            place_widget()
            for h in winapi.windows_of(os.getpid()):
                winapi.tool_window(h)

    def hwnd() -> int:
        hs = winapi.windows_of(os.getpid())
        return hs[0] if hs else 0

    def place_widget(w: dict | None = None):
        """Aplica tamanho, posição e "sempre visível" das preferências (ao abrir e quando mudam, sem reabrir)."""
        if w is None:
            try:
                w = (_req(port, "GET", "/api/desktop").get("settings") or {}).get("widget") or {}
            except OSError:
                return
        g = winapi.widget_geometry(w)
        state["placing"] = time.time()
        winapi.place(hwnd(), g["x"], g["y"], g["width"], g["height"], topmost=bool(w.get("on_top")))
        log.info("widget em %s,%s %sx%s (monitor %s, escala %.2f)", g["x"], g["y"], g["width"], g["height"],
                 g["monitor"], g["scale"])

    def on_moved(x, y):
        if role != "widget":
            return
        state["moved"] = time.time()

        def save():
            time.sleep(0.8)
            if time.time() - state["moved"] < 0.75 or time.time() - state.get("placing", 0) < 1.5:
                return  # ainda arrastando, ou foi o próprio posicionamento
            r = winapi.window_rect(hwnd())
            if not r:
                return
            mon = winapi.monitor_index_at(r[0] + r[2] // 2, r[1] + 20)
            try:
                _req(port, "POST", "/api/desktop/widget/geometry",
                     {"x": r[0], "y": r[1], **({"monitor": mon} if mon is not None else {})})
            except OSError:
                pass
        threading.Thread(target=save, daemon=True).start()

    def on_closing():
        if role == "main":
            try:
                geo = {"maximized": True} if state["max"] else {  # maximizada: guarda só isso (e o tamanho anterior)
                    "width": win.width + state.get("dw", 0), "height": win.height + state.get("dh", 0), "maximized": False}
                _req(port, "POST", "/api/desktop/main/geometry", geo, timeout=2)
            except OSError:
                pass

    win.events.shown += on_shown
    win.events.moved += on_moved
    win.events.closing += on_closing
    win.events.maximized += lambda: state.update(max=True)
    win.events.restored += lambda: state.update(max=False)

    def inbox():
        """Comandos do host: trazer para a frente, navegar, recarregar, fechar."""
        loaded = win.events.loaded.wait(60)
        log.info("janela %s carregada: %s", role, bool(loaded))
        if role == "widget":
            place_widget()  # o pywebview reaplica o próprio tamanho depois de "shown": confirma o retângulo exato
        while True:
            try:
                cmd = _req(port, "GET", f"/api/desktop/wait?role={role}", timeout=35)
            except (OSError, urllib.error.URLError):
                time.sleep(2)
                try:
                    _req(port, "GET", "/api/health", timeout=3)
                except OSError:
                    win.destroy()  # host encerrado: a janela não fica órfã
                    return
                continue
            c = cmd.get("cmd")
            if c:
                log.info("comando %s", c)
            if c == "close":
                win.destroy()
                return
            if c == "focus":
                try:
                    win.restore()
                    win.show()
                    for h in winapi.windows_of(os.getpid()):
                        winapi.bring_to_front(h)
                except Exception:  # noqa: BLE001
                    pass
                if cmd.get("hash"):
                    win.evaluate_js(f"location.hash = {json.dumps(cmd['hash'])}")
            elif c == "place":
                place_widget()
                win.evaluate_js("window.dispatchEvent(new Event('ns-settings'))")
            elif c == "settings":
                win.evaluate_js("window.dispatchEvent(new Event('ns-settings'))")
            elif c == "reload":
                win.evaluate_js("window.dispatchEvent(new Event('ns-refresh'))")
            elif c == "update":
                win.evaluate_js("window.dispatchEvent(new Event('ns-update'))")

    threading.Thread(target=inbox, daemon=True).start()
    icon = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "desktop" / "assets" / "icon.ico"
    webview.start(gui="edgechromium", private_mode=False, storage_path=str(HOME / "data" / "webview"),
                  icon=str(icon) if icon.is_file() else None)
    return 0
