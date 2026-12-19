"""Autoteste de uma versão do aplicativo (sem abrir janelas nem alterar dados do usuário).

Usado pelo atualizador ANTES de trocar de versão (a nova versão se valida a partir da pasta temporária), pelo
instalador (--ensure-models) e pelo diagnóstico. O banco é testado numa cópia: as migrações rodam na cópia, nunca no
banco real. Última linha da saída com --json: {"ok", "version", "checks": [{"name", "ok", "detail"}]}.
"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import time
import traceback
from pathlib import Path


def run(ensure_models: bool = False, as_json: bool = False, log: bool = False) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    checks: list[dict] = []
    t_all = time.time()

    def check(name: str, fn):
        t0 = time.time()
        try:
            detail = fn() or ""
            checks.append({"name": name, "ok": True, "detail": str(detail), "s": round(time.time() - t0, 2)})
            return True
        except Exception as e:  # noqa: BLE001
            checks.append({"name": name, "ok": False, "detail": f"{type(e).__name__}: {e}"[:600],
                           "trace": traceback.format_exc()[-1500:], "s": round(time.time() - t0, 2)})
            return False

    from app import config as C
    version = (C.ROOT_DIR / "VERSION").read_text(encoding="utf-8").strip() if (C.ROOT_DIR / "VERSION").is_file() else "?"

    def deps():
        import ctranslate2, fastapi, fastembed, numpy, sentencepiece, uvicorn, yaml  # noqa: F401,E401
        import httpx, truststore  # noqa: F401,E401
        if sys.platform == "win32":
            import pystray, webview  # noqa: F401,E401
        import app.main  # noqa: F401  (rotas, coletores, motor)
        return "bibliotecas e motor carregados"
    check("dependências", deps)

    def config():
        cfg = C.get_config()
        return f"{len(cfg.sources)} fontes, {len(cfg.categories)} editorias, {len(cfg.countries)} países"
    check("configuração", config)

    def ui():
        idx = C.ROOT_DIR / "frontend" / "dist" / "index.html"
        if not idx.is_file():
            raise FileNotFoundError(str(idx))
        return "interface compilada presente"
    check("interface", ui)

    tmp = Path(tempfile.mkdtemp(prefix="ns-selftest-"))

    def database():
        from app import store as S
        db = C.HOME / C.get_config().settings["cache"]["path"]
        copy = tmp / "cache.sqlite3"
        if db.is_file():
            a = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
            b = sqlite3.connect(copy)
            with b:
                a.backup(b)
            a.close()
            b.close()
        S._store = S.Store(copy)  # migrações desta versão aplicadas na CÓPIA
        v = S._store._db.execute("PRAGMA user_version").fetchone()[0]
        ok = S._store._db.execute("PRAGMA quick_check").fetchone()[0]
        if ok != "ok":
            raise ValueError(f"integridade: {ok}")
        return f"banco {'copiado e ' if db.is_file() else 'novo, '}migrado na cópia (esquema {v})"
    check("banco de dados", database)

    def models_files():
        import updater as U
        m = C.get_config().settings["models"]
        root = C.HOME / "models"
        missing = [p for p in m["translation_pairs"].values() if not U.argos_marker(root, p).is_file()]
        if missing and ensure_models:
            for p in missing:
                U.install_argos(root, p, C.HOME / "data" / "update" / "downloads")
            missing = [p for p in missing if not U.argos_marker(root, p).is_file()]
        if missing:
            raise FileNotFoundError(f"modelos de tradução ausentes: {', '.join(missing)}")
        return f"{len(m['translation_pairs'])} pares de tradução"
    check("modelos (arquivos)", models_files)

    def embedder():
        from app.engine import nlp
        v = nlp.Embedder.get().embed(["teste do modelo de similaridade", "model self test"])
        if v.shape[0] != 2 or not v.any():
            raise ValueError("vetores inválidos")
        return f"fastembed ok ({v.shape[1]} dimensões)"
    check("modelo de similaridade", embedder)

    def translator():
        from app.engine import nlp
        t = nlp.Translator.get()
        out = []
        for lang, text in (("en", "The company hired new employees."), ("es", "La empresa contrató empleados.")):
            if not t.available(lang):
                raise FileNotFoundError(f"tradução {lang} indisponível")
            r = t.translate(lang, [text]).get(text, "")
            if not r.strip():
                raise ValueError(f"tradução {lang} vazia")
            out.append(f"{lang}: {r}")
        return " | ".join(out)
    check("modelo de tradução", translator)

    try:
        from app import store as S
        if S._store is not None:
            S._store._db.close()
            S._store = None
    except Exception:  # noqa: BLE001
        pass
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    ok = all(c["ok"] for c in checks)
    rep = {"ok": ok, "version": version, "home": str(C.HOME), "seconds": round(time.time() - t_all, 1), "checks": checks}
    lines = [f"[{'ok' if c['ok'] else 'FALHA'}] {c['name']}: {c['detail']}" for c in checks]
    lines.append(f"{'Tudo certo' if ok else 'Há falhas'} — versão {version} ({rep['seconds']} s)")
    if as_json:
        for c in checks:
            c.pop("trace", None) if c["ok"] else None
    if log or sys.stdout is None:  # instalador: executável sem console não tem saída padrão
        try:
            logs = C.HOME / "data" / "logs"
            logs.mkdir(parents=True, exist_ok=True)
            traces = "\n".join(c.get("trace", "") for c in checks if not c["ok"] and c.get("trace"))
            (logs / "selftest.log").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n") + "\n".join(lines) + "\n"
                                               + traces, encoding="utf-8")
        except OSError:
            pass
    if sys.stdout is not None:
        sys.stdout.write((json.dumps(rep, ensure_ascii=False) if as_json else "\n".join(lines)) + "\n")
        sys.stdout.flush()
    return 0 if ok else 1
