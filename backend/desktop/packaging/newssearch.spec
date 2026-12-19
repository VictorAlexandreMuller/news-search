# -*- mode: python -*-
# PyInstaller: NewsSearchApp (pasta, sem console) + NewsSearchUpdate (arquivo único, sem console).
# Uso: pyinstaller desktop/packaging/newssearch.spec --distpath <dist> --workpath <work>  (cwd = backend/)
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

BACKEND = Path(os.getcwd()).resolve()
ROOT = BACKEND.parent
ICON = str(BACKEND / "desktop" / "assets" / "icon.ico")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

datas = [
    (str(BACKEND / "config"), "config"),
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    (str(ROOT / "VERSION"), "."),
    (str(BACKEND / "requirements.txt"), "."),
    (str(BACKEND / "desktop" / "assets"), "desktop/assets"),
]
datas += collect_data_files("certifi") + collect_data_files("fastembed") + collect_data_files("tzdata")
datas += collect_data_files("webview") + collect_data_files("pythonnet") + collect_data_files("clr_loader")
binaries = collect_dynamic_libs("ctranslate2") + collect_dynamic_libs("onnxruntime") + collect_dynamic_libs("sentencepiece")
hidden = (collect_submodules("app") + collect_submodules("desktop") + collect_submodules("uvicorn")
          + collect_submodules("webview.platforms") + ["updater", "truststore", "pystray._win32", "clr",
                                                        "tzdata", "dateutil.tz"])
EXCLUDES = ["tkinter", "matplotlib", "IPython", "pytest", "torch", "tensorflow", "PyQt5", "PyQt6", "PySide2",
            "PySide6", "webview.platforms.qt", "webview.platforms.gtk", "webview.platforms.cocoa",
            "webview.platforms.android", "webview.platforms.cef"]

vinfo = f"""VSVersionInfo(ffi=FixedFileInfo(filevers=({VERSION.replace('.', ', ')}, 0), prodvers=({VERSION.replace('.', ', ')}, 0)),
kids=[StringFileInfo([StringTable('041604B0', [StringStruct('ProductName', 'News Search'),
StringStruct('FileDescription', '{{desc}}'), StringStruct('FileVersion', '{VERSION}'),
StringStruct('ProductVersion', '{VERSION}'), StringStruct('OriginalFilename', '{{name}}')])]),
VarFileInfo([VarStruct('Translation', [1046, 1200])])])"""
work = Path(workpath)
for name, desc in (("NewsSearchApp.exe", "News Search"), ("NewsSearchUpdate.exe", "News Search - atualizador e reparo")):
    (work / f"{name}.version.txt").parent.mkdir(parents=True, exist_ok=True)
    (work / f"{name}.version.txt").write_text(vinfo.replace("{desc}", desc).replace("{name}", name), encoding="utf-8")

# ── aplicativo ──
a = Analysis([str(BACKEND / "desktop" / "packaging" / "entry_app.py")], pathex=[str(BACKEND)], datas=datas,
             binaries=binaries, hiddenimports=hidden, excludes=EXCLUDES, noarchive=False, optimize=1)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="NewsSearchApp", icon=ICON, console=False,
          version=str(work / "NewsSearchApp.exe.version.txt"), upx=False)
COLLECT(exe, a.binaries, a.datas, name="NewsSearchApp", upx=False)

# ── atualizador / reparo (independente: não importa o aplicativo) ──
u = Analysis([str(BACKEND / "desktop" / "packaging" / "entry_update.py")], pathex=[str(BACKEND)],
             datas=collect_data_files("certifi") + [(ICON, "desktop/assets")],
             hiddenimports=["updater", "truststore", "desktop.progress_win"],
             excludes=["tkinter", "numpy", "fastapi", "uvicorn", "httpx", "app", "webview", "pystray", "PIL", "onnxruntime",
                       "ctranslate2", "fastembed", "yaml", "pydantic"], optimize=1)
EXE(PYZ(u.pure), u.scripts, u.binaries, u.datas, [], name="NewsSearchUpdate", icon=ICON, console=False,
    version=str(work / "NewsSearchUpdate.exe.version.txt"), upx=False, runtime_tmpdir=None,
    disable_windowed_traceback=True)  # falha não fica presa numa caixa de erro: o aplicativo detecta e informa
