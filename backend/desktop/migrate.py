"""Migração da instalação por scripts (instalar.cmd) para o aplicativo desktop.

A instalação antiga NÃO é alterada nem removida (continua funcionando até o usuário decidir). Copiamos:
- o banco SQLite (histórico de notícias, pesquisas, traduções, câmbio) pela API de backup (cópia consistente);
- arquivos de configuração editados localmente (diferentes do que a release instalou, conferido pelo
  release-manifest.json), para HOME\\config — o aplicativo os prefere aos da versão.
Os modelos de IA não são copiados (o instalador traz os seus). Preferências guardadas no navegador (localStorage:
relógios fixados, moedas, cidade do tempo) não são acessíveis a outro programa e não migram.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

MARKER = "legacy-migration.json"
CONFIGS = ("settings.yaml", "countries.yaml", "categories.yaml", "sources.yaml", "glossary.yaml", "almanac.yaml")


def _is_legacy(root: Path) -> bool:
    return (root / "backend" / "app" / "main.py").is_file() and (root / "backend" / "config").is_dir()


def _shortcut_root() -> Path | None:
    """Pasta da instalação antiga pelo atalho "News Search.lnk" da área de trabalho (criado pelo instalar.ps1)."""
    if os.name != "nt":
        return None
    # o instalador do aplicativo renomeia o atalho antigo para "News Search (versão anterior).lnk" (o método por
    # scripts continua disponível) e o novo "News Search.lnk" aponta para o executável, sem abrir.ps1
    ps = ("$d=[Environment]::GetFolderPath('Desktop');foreach($n in 'News Search (versão anterior).lnk',"
          "'News Search.lnk','Belon News Search.lnk'){$l=Join-Path $d $n;if(Test-Path -LiteralPath $l){"
          "(New-Object -ComObject WScript.Shell).CreateShortcut($l).Arguments}}")
    try:
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           timeout=20, creationflags=0x08000000)
        out = r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return None
    import re
    m = re.search(r'-File\s+"([^"]+abrir\.ps1)"', out)
    if m:
        root = Path(m.group(1)).parent
        return root if _is_legacy(root) else None
    return None


def find_legacy() -> Path | None:
    env = os.environ.get("NEWS_SEARCH_LEGACY")
    if env and _is_legacy(Path(env)):
        return Path(env)
    return _shortcut_root()


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _copy_db(src: Path, dest: Path) -> dict:
    tmp = dest.with_name(dest.name + ".migrating")
    tmp.unlink(missing_ok=True)
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    b = sqlite3.connect(tmp)
    try:
        with b:
            a.backup(b)
        if b.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("cópia do banco reprovada na verificação de integridade")
        n = b.execute("SELECT count(*) FROM article").fetchone()[0] if b.execute(
            "SELECT 1 FROM sqlite_master WHERE name='article'").fetchone() else 0
    finally:
        a.close()
        b.close()
    if dest.exists():  # banco do aplicativo já existe: guarda-o ao lado em vez de sobrescrever
        dest.replace(dest.with_name(f"cache.before-migration-{time.strftime('%Y%m%d-%H%M%S')}.sqlite3"))
    for ext in ("-wal", "-shm"):
        Path(str(dest) + ext).unlink(missing_ok=True)
    os.replace(tmp, dest)
    return {"articles": n, "bytes": dest.stat().st_size}


def _edited_configs(root: Path) -> list[str]:
    try:
        man = json.loads((root / "release-manifest.json").read_text(encoding="utf-8"))
        files = man.get("files", {})
    except (OSError, ValueError):
        return []  # sem manifesto (instalação de desenvolvimento): não dá para saber o que foi editado
    out = []
    for name in CONFIGS:
        p = root / "backend" / "config" / name
        want = files.get(f"backend/config/{name}")
        h = want.get("sha256") if isinstance(want, dict) else want
        if p.is_file() and h and _sha(p) != h:
            out.append(name)
    return out


def migrate(home: Path, root: Path) -> dict:
    if not _is_legacy(root):
        raise ValueError("A pasta indicada não é uma instalação do News Search (falta backend\\app\\main.py).")
    data = home / "data"
    data.mkdir(parents=True, exist_ok=True)
    res = {"from": str(root), "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "db": None, "configs": []}
    src = root / "backend" / "data" / "cache.sqlite3"
    if src.resolve() == (data / "cache.sqlite3").resolve():
        raise ValueError("Essa pasta já é a pasta de dados do aplicativo.")
    if src.is_file():
        res["db"] = _copy_db(src, data / "cache.sqlite3")
    edited = _edited_configs(root)
    if edited:
        (home / "config").mkdir(parents=True, exist_ok=True)
        for name in edited:
            shutil.copy2(root / "backend" / "config" / name, home / "config" / name)
        res["configs"] = edited
    (data / MARKER).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def auto(home: Path) -> dict | None:
    """Primeira execução: migra uma única vez, e só se o aplicativo ainda não tem histórico próprio."""
    from app.config import BASE_DIR
    data = home / "data"
    if (data / MARKER).exists() or home.resolve() == BASE_DIR.resolve():
        return None
    root = find_legacy()
    if not root:
        (data / MARKER).parent.mkdir(parents=True, exist_ok=True)
        (data / MARKER).write_text(json.dumps({"from": None, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}),
                                   encoding="utf-8")
        return None
    db = data / "cache.sqlite3"
    if db.is_file() and db.stat().st_size > 2 * 2**20:  # já há histórico do aplicativo: só o usuário decide
        return None
    return migrate(home, root)


def manual(home: Path, path: str) -> dict:
    """Importação pedida nas Configurações (pasta da instalação antiga). O motor reabre o banco em seguida."""
    root = Path(path.strip().strip('"'))
    if root.name.lower() == "backend":
        root = root.parent
    from app.store import reset_store
    reset_store()
    try:
        return migrate(home, root)
    finally:
        reset_store()


def status(home: Path) -> dict:
    m = home / "data" / MARKER
    try:
        done = json.loads(m.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        done = None
    root = find_legacy()
    return {"migrated": done, "legacy": str(root) if root else None}
