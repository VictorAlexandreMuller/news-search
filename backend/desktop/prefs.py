"""Preferências do aplicativo desktop (HOME/data/desktop.json). Todas as opções começam desativadas."""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path

MODULES = ("weather", "clocks", "fx", "headlines", "almanac")
DEFAULTS: dict = {
    "theme": "light",                # Modo claro/escuro (a janela principal grava; o widget acompanha)
    "autostart": False,              # Iniciar com o Windows
    "start_minimized": False,        # Iniciar minimizado (só na bandeja)
    "close_to_tray": False,          # Fechar a janela mantém o sistema na bandeja
    "widget_enabled": False,         # Widget na área de trabalho
    "widget_only_autostart": False,  # Com o Windows, abrir só o widget
    "widget": {"x": None, "y": None, "width": 380, "height": 620, "opacity": 0.82, "monitor": 0, "locked": False,
               "on_top": False, "refresh_min": 15,
               "modules": {"weather": True, "clocks": True, "fx": True, "headlines": True, "almanac": False}},
    "main": {"width": 1380, "height": 900, "maximized": False},
}
_lock = threading.Lock()


def _num(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(round(float(v)))))
    except (TypeError, ValueError):
        return default


def clean(d: dict | None) -> dict:
    """Mescla com o padrão e normaliza tipos e limites (nada vindo da interface é usado sem validar)."""
    out = copy.deepcopy(DEFAULTS)
    d = d if isinstance(d, dict) else {}
    for k in ("autostart", "start_minimized", "close_to_tray", "widget_enabled", "widget_only_autostart"):
        if k in d:
            out[k] = bool(d[k])
    if d.get("theme") in ("light", "dark"):
        out["theme"] = d["theme"]
    w, dw = out["widget"], d.get("widget") if isinstance(d.get("widget"), dict) else {}
    for k in ("x", "y"):
        if dw.get(k) is not None:
            w[k] = _num(dw[k], -32000, 32000, None)
    w["width"] = _num(dw.get("width", w["width"]), 260, 2000, 380)
    w["height"] = _num(dw.get("height", w["height"]), 220, 1400, 620)
    try:
        w["opacity"] = max(0.0, min(1.0, float(dw.get("opacity", w["opacity"]))))
    except (TypeError, ValueError):
        pass
    w["monitor"] = _num(dw.get("monitor", 0), 0, 15, 0)
    w["refresh_min"] = _num(dw.get("refresh_min", w["refresh_min"]), 5, 240, 15)
    for k in ("locked", "on_top"):
        if k in dw:
            w[k] = bool(dw[k])
    mods = dw.get("modules") if isinstance(dw.get("modules"), dict) else {}
    for k in MODULES:
        if k in mods:
            w["modules"][k] = bool(mods[k])
    dm = d.get("main") if isinstance(d.get("main"), dict) else {}
    out["main"]["width"] = _num(dm.get("width", 1380), 900, 10000, 1380)
    out["main"]["height"] = _num(dm.get("height", 900), 600, 10000, 900)
    out["main"]["maximized"] = bool(dm.get("maximized", False))
    return out


class Prefs:
    def __init__(self, path: Path):
        self.path = path
        self.data = clean(self._read())

    def _read(self):
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def save(self, data: dict | None = None) -> dict:
        with _lock:
            if data is not None:
                self.data = clean(data)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)  # gravação atômica: queda de energia não corrompe as preferências
            return copy.deepcopy(self.data)

    def update(self, patch: dict) -> dict:
        merged = copy.deepcopy(self.data)
        for k, v in (patch or {}).items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                sub = merged[k]
                for k2, v2 in v.items():
                    if isinstance(v2, dict) and isinstance(sub.get(k2), dict):
                        sub[k2] = {**sub[k2], **v2}
                    else:
                        sub[k2] = v2
            else:
                merged[k] = v
        return self.save(merged)

    def reset(self) -> dict:
        return self.save(copy.deepcopy(DEFAULTS))
