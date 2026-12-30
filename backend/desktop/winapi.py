"""Chamadas do Windows usadas pelo aplicativo (ctypes/winreg, sem dependências externas)."""
from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

IS_WIN = os.name == "nt"
if IS_WIN:
    import winreg

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    k32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    u32.GetWindowLongW.restype = ctypes.c_long
    u32.SetWindowLongW.restype = ctypes.c_long
    u32.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_long)
    u32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "NewsSearch"
_mutex = None


def single_instance(name: str = "Local\\NewsSearch.Desktop") -> bool:
    """True se esta é a única instância (mutex nomeado; liberado pelo Windows quando o processo termina)."""
    global _mutex
    if not IS_WIN:
        return True
    h = k32.CreateMutexW(None, False, name)
    if not h:
        return True
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        k32.CloseHandle(h)
        return False
    _mutex = h
    return True


def set_autostart(command: str | None) -> None:
    """Inicialização com o Windows por usuário (HKCU\\…\\Run; não exige administrador). None remove."""
    if not IS_WIN:
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if command:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def get_autostart() -> str | None:
    if not IS_WIN:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, RUN_NAME)[0]
    except OSError:
        return None


def allow_foreground() -> None:
    """Quem recebeu o clique do usuário autoriza outro processo do app a trazer a janela para a frente."""
    if IS_WIN:
        u32.AllowSetForegroundWindow(-1)  # ASFW_ANY


def windows_of(pid: int) -> list[int]:
    out: list[int] = []
    if not IS_WIN:
        return out
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(hwnd) and u32.GetWindowTextLengthW(hwnd) > 0:
            out.append(hwnd)
        return True
    u32.EnumWindows(proc(cb), 0)
    return out


def bring_to_front(hwnd: int) -> None:
    if not IS_WIN or not hwnd:
        return
    if u32.IsIconic(hwnd):
        u32.ShowWindow(hwnd, 9)  # SW_RESTORE
    u32.ShowWindow(hwnd, 5)      # SW_SHOW
    u32.SetForegroundWindow(hwnd)


def tool_window(hwnd: int) -> None:
    """Widget: fora da barra de tarefas e do Alt+Tab (WS_EX_TOOLWINDOW)."""
    if not IS_WIN or not hwnd:
        return
    ex = u32.GetWindowLongW(hwnd, -20)
    u32.SetWindowLongW(hwnd, -20, (ex | 0x00000080) & ~0x00040000)


def online() -> bool | None:
    """Estado da conexão segundo o Windows (sem tráfego de rede). None se indisponível."""
    if not IS_WIN:
        return None
    try:
        flags = wintypes.DWORD()
        return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(flags), 0))
    except OSError:
        return None


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT), ("rcWork", _RECT), ("dwFlags", wintypes.DWORD),
                ("szDevice", wintypes.WCHAR * 32)]


def monitors() -> list[dict]:
    """Monitores na ordem do Windows (principal primeiro), com a área útil (sem a barra de tarefas), em pixels."""
    if not IS_WIN:
        return [{"index": 0, "name": "Tela", "primary": True, "x": 0, "y": 0, "width": 1920, "height": 1080,
                 "work": [0, 0, 1920, 1040]}]
    found: list[dict] = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(_RECT), wintypes.LPARAM)

    def cb(hmon, hdc, rect, _):
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(_MONITORINFOEXW)
        if u32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            m, w = info.rcMonitor, info.rcWork
            found.append({"name": info.szDevice.replace("\\\\.\\", ""), "primary": bool(info.dwFlags & 1),
                          "x": m.left, "y": m.top, "width": m.right - m.left, "height": m.bottom - m.top,
                          "work": [w.left, w.top, w.right, w.bottom]})
        return True
    u32.EnumDisplayMonitors(None, None, proc(cb), 0)
    found.sort(key=lambda m: (not m["primary"], m["x"], m["y"]))
    for i, m in enumerate(found):
        m["index"] = i
    return found


def dpi_at(x: int, y: int) -> int:
    """DPI do monitor que contém o ponto (96 = 100%)."""
    if not IS_WIN:
        return 96
    try:
        hmon = u32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)  # MONITOR_DEFAULTTONEAREST
        dx, dy = ctypes.c_uint(), ctypes.c_uint()
        ctypes.windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy))
        return int(dx.value) or 96
    except (AttributeError, OSError):
        return 96


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """(x, y, largura, altura) da janela em pixels reais."""
    if not IS_WIN or not hwnd:
        return None
    r = _RECT()
    if not u32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def place(hwnd: int, x: int, y: int, w: int, h: int, topmost: bool | None = None) -> None:
    """Posição e tamanho exatos em pixels reais; topmost None = não mexe na ordem."""
    if not IS_WIN or not hwnd:
        return
    flags = 0x0010  # SWP_NOACTIVATE
    after = None
    if topmost is None:
        flags |= 0x0004  # SWP_NOZORDER
    else:
        after = wintypes.HWND(-1 if topmost else -2)  # HWND_TOPMOST / HWND_NOTOPMOST
    u32.SetWindowPos(wintypes.HWND(hwnd), after, int(x), int(y), int(w), int(h), flags)


def widget_geometry(w: dict) -> dict:
    """Retângulo do widget em pixels reais: tamanho da preferência (px da interface) × escala do monitor escolhido;
    posição salva se ainda estiver na área útil desse monitor, senão canto superior direito (monitor trocado,
    desconectado ou resolução alterada)."""
    mons = monitors()
    mon = mons[min(int(w.get("monitor") or 0), len(mons) - 1)] if mons else None
    wl, wt, wr, wb = mon["work"] if mon else (0, 0, 1920, 1040)
    scale = dpi_at(wl + 1, wt + 1) / 96
    pw = min(round(float(w.get("width") or 380) * scale), wr - wl)
    ph = min(round(float(w.get("height") or 620) * scale), wb - wt)
    x, y = w.get("x"), w.get("y")
    if x is None or y is None or not (wl <= x <= wr - 80 and wt <= y <= wb - 60):
        x, y = wr - pw - round(24 * scale), wt + round(24 * scale)
    x = max(wl, min(x, wr - pw))  # alargado perto da borda direita: recua em vez de sair da tela
    return {"x": int(x), "y": int(y), "width": int(pw), "height": int(ph), "scale": scale,
            "monitor": mon["index"] if mon else 0}


def monitor_index_at(x: int, y: int) -> int | None:
    for m in monitors():
        l, t, r, b = m["work"]
        if l <= x < r and t <= y < b:
            return m["index"]
    return None


def dpi_aware() -> None:
    """Coordenadas em pixels reais em telas com escala (125%, 150%…), iguais às do WebView2."""
    if IS_WIN:
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
        except (AttributeError, OSError):
            pass


def message_box(text: str, title: str = "News Search") -> None:
    if IS_WIN:
        u32.MessageBoxW(None, text, title, 0x40)
    else:
        print(text, file=sys.stderr)
