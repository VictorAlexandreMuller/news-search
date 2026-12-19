"""Janela de progresso do atualizador/reparo em Win32 puro (ctypes): sem tkinter nem outra dependência.

O executável do atualizador precisa funcionar em qualquer Windows 10/11 e não pode depender de bibliotecas que o
Python de origem talvez não tenha (o CPython do nuget.org, por exemplo, vem sem Tcl/Tk). Interface: Window(title),
push(state), loop() — o trabalho roda em outra thread e envia estados; a janela só fecha quando o trabalho termina.
"""
from __future__ import annotations

import ctypes
import os
import queue
import sys
from ctypes import wintypes
from pathlib import Path

u32 = ctypes.WinDLL("user32", use_last_error=True)
g32 = ctypes.WinDLL("gdi32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
cc32 = ctypes.WinDLL("comctl32", use_last_error=True)
try:
    ux = ctypes.WinDLL("uxtheme")
except OSError:  # pragma: no cover
    ux = None

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]


class INITCOMMONCONTROLSEX(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("dwICC", wintypes.DWORD)]


u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.DefWindowProcW.restype = LRESULT
u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                wintypes.HINSTANCE, wintypes.LPVOID]
u32.CreateWindowExW.restype = wintypes.HWND
u32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
u32.SendMessageW.restype = LRESULT
u32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
u32.RegisterClassExW.restype = wintypes.ATOM
u32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, wintypes.LPVOID]
u32.SetTimer.restype = ctypes.c_size_t
u32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
u32.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT]
u32.LoadImageW.restype = wintypes.HANDLE
u32.LoadCursorW.argtypes = [wintypes.HINSTANCE, wintypes.LPVOID]
u32.LoadCursorW.restype = wintypes.HANDLE
u32.SetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPCWSTR]
u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
u32.DestroyWindow.argtypes = [wintypes.HWND]
u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
u32.DispatchMessageW.restype = LRESULT
u32.GetSystemMetrics.argtypes = [ctypes.c_int]
u32.EnableWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
g32.CreateFontW.argtypes = [ctypes.c_int] * 5 + [wintypes.DWORD] * 8 + [wintypes.LPCWSTR]
g32.CreateFontW.restype = wintypes.HFONT
g32.CreateSolidBrush.argtypes = [wintypes.COLORREF]
g32.CreateSolidBrush.restype = wintypes.HBRUSH
g32.SetTextColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
g32.SetBkColor.argtypes = [wintypes.HDC, wintypes.COLORREF]
g32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
k32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
k32.GetModuleHandleW.restype = wintypes.HMODULE

WS_OVERLAPPED, WS_CAPTION, WS_SYSMENU, WS_MINIMIZEBOX = 0x0, 0xC00000, 0x80000, 0x20000
WS_CHILD, WS_VISIBLE = 0x40000000, 0x10000000
SS_LEFT, SS_NOPREFIX, SS_ENDELLIPSIS = 0x0, 0x80, 0x4000
BS_PUSHBUTTON = 0x0
WM_DESTROY, WM_CLOSE, WM_TIMER, WM_COMMAND, WM_SETFONT, WM_CTLCOLORSTATIC, WM_SETICON = (
    0x2, 0x10, 0x113, 0x111, 0x30, 0x138, 0x80)
PBM_SETRANGE32, PBM_SETPOS, PBM_SETBARCOLOR, PBM_SETBKCOLOR = 0x406, 0x402, 0x409, 0x2001
ID_LOG, ID_CLOSE, T_PUMP, T_AUTOCLOSE = 101, 102, 1, 2


def _rgb(hexcolor: str) -> int:
    h = hexcolor.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return r | (g << 8) | (b << 16)


PAPER, INK, MUTED = _rgb("#F7F4ED"), _rgb("#141414"), _rgb("#555555")


def _icon_path() -> Path | None:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    for p in (base / "desktop" / "assets" / "icon.ico", base / "icon.ico",
              Path(__file__).resolve().parent / "assets" / "icon.ico"):
        if p.is_file():
            return p
    return None


class Window:
    def __init__(self, title: str):
        self.q: queue.Queue = queue.Queue()
        self.done = False
        self.log_file = ""
        self.title = title
        try:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
        except (AttributeError, OSError):
            pass
        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
        except (AttributeError, OSError):
            dpi = 96
        self.k = dpi / 96
        icc = INITCOMMONCONTROLSEX(ctypes.sizeof(INITCOMMONCONTROLSEX), 0x20)  # ICC_PROGRESS_CLASS
        cc32.InitCommonControlsEx(ctypes.byref(icc))
        self.hinst = k32.GetModuleHandleW(None)
        self.brush = g32.CreateSolidBrush(PAPER)
        self._proc = WNDPROC(self._wndproc)  # referência mantida (senão o coletor libera o callback)
        cls = WNDCLASSEXW()
        cls.cbSize = ctypes.sizeof(WNDCLASSEXW)
        cls.lpfnWndProc = self._proc
        cls.hInstance = self.hinst
        cls.hCursor = u32.LoadCursorW(None, ctypes.c_void_p(32512))  # IDC_ARROW
        cls.hbrBackground = self.brush
        cls.lpszClassName = "NewsSearchProgress"
        ico = _icon_path()
        self.hicon = u32.LoadImageW(None, str(ico), 1, 0, 0, 0x10 | 0x40) if ico else None  # LR_LOADFROMFILE|DEFAULTSIZE
        cls.hIcon = self.hicon
        cls.hIconSm = self.hicon
        if not u32.RegisterClassExW(ctypes.byref(cls)) and ctypes.get_last_error() != 1410:  # já registrada
            raise OSError(ctypes.get_last_error(), "RegisterClassExW")
        s = self.k
        W, H = int(580 * s), int(350 * s)
        x = (u32.GetSystemMetrics(0) - W) // 2
        y = (u32.GetSystemMetrics(1) - H) // 2
        self.hwnd = u32.CreateWindowExW(0, cls.lpszClassName, title, WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU |
                                        WS_MINIMIZEBOX, x, y, W, H, None, None, self.hinst, None)
        if not self.hwnd:
            raise OSError(ctypes.get_last_error(), "CreateWindowExW")

        def font(size, bold=False, face="Segoe UI"):
            return g32.CreateFontW(-int(size * s * 96 / 72), 0, 0, 0, 700 if bold else 400, 0, 0, 0, 1, 0, 0, 5, 0, face)
        f_title, f_small, f_bold, f_btn = font(18, True, "Georgia"), font(9), font(10, True), font(9)
        L, CW = int(26 * s), int(580 * s) - int(52 * s) - int(16 * s)

        def ctl(cls_name, text, style, x, y, w, h, fnt, cid=0):
            hw = u32.CreateWindowExW(0, cls_name, text, WS_CHILD | WS_VISIBLE | style, x, y, w, h, self.hwnd,
                                     wintypes.HMENU(cid), self.hinst, None)
            u32.SendMessageW(hw, WM_SETFONT, fnt, 1)
            return hw
        self.h_title = ctl("STATIC", title, SS_LEFT | SS_NOPREFIX, L, int(18 * s), CW, int(34 * s), f_title)
        self.h_ver = ctl("STATIC", "", SS_LEFT | SS_NOPREFIX, L, int(56 * s), CW, int(20 * s), f_small)
        self.h_bar = ctl("msctls_progress32", "", 0, L, int(84 * s), CW, int(12 * s), f_small)
        if ux:
            ux.SetWindowTheme(self.h_bar, "", "")  # sem tema: cores próprias (barra preta, fundo branco, cantos retos)
        u32.SendMessageW(self.h_bar, PBM_SETRANGE32, 0, 1000)
        u32.SendMessageW(self.h_bar, PBM_SETBARCOLOR, 0, INK)
        u32.SendMessageW(self.h_bar, PBM_SETBKCOLOR, 0, _rgb("#FFFFFF"))
        self.h_label = ctl("STATIC", "Preparando…", SS_LEFT | SS_NOPREFIX, L, int(108 * s), CW, int(40 * s), f_bold)
        self.h_detail = ctl("STATIC", "", SS_LEFT | SS_NOPREFIX, L, int(150 * s), CW, int(110 * s), f_small)
        bw, bh, by = int(130 * s), int(30 * s), int(268 * s)
        self.h_log = ctl("BUTTON", "Abrir registro", BS_PUSHBUTTON, L, by, bw, bh, f_btn, ID_LOG)
        self.h_close = ctl("BUTTON", "Fechar", BS_PUSHBUTTON, L + CW - bw, by, bw, bh, f_btn, ID_CLOSE)
        u32.ShowWindow(self.h_log, 0)
        u32.EnableWindow(self.h_close, False)  # só fecha quando o trabalho termina
        if self.hicon:
            u32.SendMessageW(self.hwnd, WM_SETICON, 0, self.hicon)
            u32.SendMessageW(self.hwnd, WM_SETICON, 1, self.hicon)
        u32.ShowWindow(self.hwnd, 5)
        u32.SetTimer(self.hwnd, T_PUMP, 150, None)

    # ── thread de trabalho → janela ──
    def push(self, state: dict):
        self.q.put(state)

    def _pump(self):
        s = None
        while not self.q.empty():
            s = self.q.get_nowait()
        if not s:
            return
        u32.SetWindowTextW(self.h_ver, f"Versão instalada: {s.get('from') or '—'}   →   nova versão: {s.get('to') or '—'}")
        pct = float(s.get("percent") or 0)
        u32.SendMessageW(self.h_bar, PBM_SETPOS, int(pct * 10), 0)
        u32.SetWindowTextW(self.h_label, f"{pct:.0f}% · {s.get('label', '')}")
        det = s.get("detail") or ""
        if s.get("state") in ("failed", "rolled_back"):
            det = f"{s.get('component') or ''}: {s.get('cause') or ''}\n\n{s.get('hint') or ''}"
            if s.get("log_file"):
                det += f"\n\nRegistro: {s.get('log_file')}"
        u32.SetWindowTextW(self.h_detail, det)
        if s.get("state") != "running" and not self.done:
            self.done = True
            self.log_file = s.get("log_file") or ""
            u32.EnableWindow(self.h_close, True)
            if s.get("state") == "success":
                u32.SetTimer(self.hwnd, T_AUTOCLOSE, 4000, None)
            elif self.log_file:
                u32.ShowWindow(self.h_log, 5)

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_TIMER:
                if wp == T_PUMP:
                    self._pump()
                elif wp == T_AUTOCLOSE:
                    u32.DestroyWindow(hwnd)
                return 0
            if msg == WM_CTLCOLORSTATIC:
                g32.SetTextColor(wintypes.HDC(wp), INK if lp in (self.h_title, self.h_label) else MUTED)
                g32.SetBkColor(wintypes.HDC(wp), PAPER)
                return self.brush
            if msg == WM_COMMAND:
                cid = wp & 0xFFFF
                if cid == ID_CLOSE and self.done:
                    u32.DestroyWindow(hwnd)
                elif cid == ID_LOG and self.log_file:
                    try:
                        os.startfile(self.log_file)  # noqa: S606  registro local do próprio atualizador
                    except OSError:
                        pass
                return 0
            if msg == WM_CLOSE:
                if self.done:
                    u32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                u32.PostQuitMessage(0)
                return 0
        except Exception:  # noqa: BLE001  exceção em callback ctypes não pode derrubar o laço de mensagens
            pass
        return u32.DefWindowProcW(hwnd, msg, wp, lp)

    def loop(self):
        msg = wintypes.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            u32.TranslateMessage(ctypes.byref(msg))
            u32.DispatchMessageW(ctypes.byref(msg))
