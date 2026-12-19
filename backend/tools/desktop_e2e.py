"""Teste de ponta a ponta do aplicativo executável INSTALADO (Windows): instalação real → atualização real → desinstalação.

  python -m tools.desktop_e2e --setup ..\\build\\desktop\\NewsSearch-Setup.exe --app-dir ..\\build\\desktop\\stage\\app\\1.0.5

Usado pelo workflow de release (bloqueia a publicação se falhar) e localmente. Roda numa conta SEM o News Search
instalado (recusa sobrescrever uma instalação existente, salvo --allow-existing). Nada sai da máquina: as versões
seguintes são geradas da própria pasta montada (mesmos binários, VERSION trocado + um componente novo), assinadas
com uma chave Ed25519 EFÊMERA e servidas por uma imitação local da API de Releases do GitHub em 127.0.0.1 (o
atualizador só aceita essa troca de endereço e de chave pública em loopback: NEWS_SEARCH_UPDATE_API/_PUBKEY).

Verifica, no executável instalado:
  1. instalação silenciosa por usuário (sem administrador), current.json, entrada de desinstalação;
  2. abertura pelo lançador, /api/health e /api/catalog;
  3. assinatura inválida → recusada na etapa 1, nada alterado, versão atual continua respondendo;
  4. atualização real com queda de conexão no meio do download → retomada por HTTP Range (206), 10 etapas,
     componente novo presente, preferências e banco (marcador) preservados, backup criado, pending.txt removido;
  5. desinstalação silenciosa: programa removido, dados do usuário mantidos.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import updater as U  # noqa: E402

LOCAL = Path(os.environ.get("LOCALAPPDATA", ""))
INSTALL = LOCAL / "Programs" / "News Search"
HOME = LOCAL / "NewsSearch"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6C1F0E2B-6B1A-4F43-9E39-4E5753A7D1B2}_is1"
REPORT: list[dict] = []


class Fail(Exception):
    pass


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def check(name: str, ok: bool, detail: str = "") -> None:
    REPORT.append({"check": name, "ok": bool(ok), "detail": detail})
    log(f"{'OK  ' if ok else 'FALHA'} {name}{' · ' + detail if detail else ''}")
    if not ok:
        raise Fail(f"{name}: {detail}")


# ── versões de teste ────────────────────────────────────────────────────────────────────────────────────────────
def bump(v: str, n: int) -> str:
    a, b, c = U.parse_version(v)
    return f"{a}.{b}.{c + n}"


def make_release(app_dir: Path, version: str, out: Path, seed: bytes, *, bad_sig: bool = False) -> None:
    rel = out / version
    tmp = out / f"_app-{version}"
    for p in (rel, tmp):
        shutil.rmtree(p, ignore_errors=True)
    rel.mkdir(parents=True)
    shutil.copytree(app_dir, tmp)
    (tmp / "_internal" / "VERSION").write_text(version + "\n")
    (tmp / "_internal" / f"componente-e2e-{version}.txt").write_text("dependência nova da versão de teste\n")
    src = rel / f"{U.PACKAGE_NAME}-{version}.zip"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr("VERSION", version + "\n")
    dzip = rel / f"{U.DESKTOP_PACKAGE}-{version}.zip"
    files = {}
    with zipfile.ZipFile(dzip, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
        for p in sorted(x for x in tmp.rglob("*") if x.is_file()):
            n = p.relative_to(tmp).as_posix()
            z.write(p, n)
            files[n] = U.sha256_file(p)
    shutil.rmtree(tmp)
    m = {"format": 1, "name": U.PACKAGE_NAME, "repo": U.REPO, "version": version, "tag": f"v{version}",
         "commit": "0" * 40, "created": "2026-01-01T00:00:00Z",
         "package": {"name": src.name, "size": src.stat().st_size, "sha256": U.sha256_file(src)},
         "files": {"VERSION": hashlib.sha256((version + "\n").encode()).hexdigest()},
         "desktop": {"package": {"name": dzip.name, "size": dzip.stat().st_size, "sha256": U.sha256_file(dzip)},
                     "files": files, "min_from": "0.0.0"}}
    raw = json.dumps(m, indent=1, sort_keys=True).encode()
    (rel / "manifest.json").write_bytes(raw)
    sig = U.ed25519_sign(secrets.token_bytes(32) if bad_sig else seed, raw)
    (rel / "manifest.json.sig").write_text(base64.b64encode(sig).decode() + "\n")
    (rel / "CHANGELOG.txt").write_text(f"- Versão de teste {version}.\n", encoding="utf-8")


# ── imitação local da API de Releases ───────────────────────────────────────────────────────────────────────────
class FakeGitHub:
    def __init__(self, root: Path):
        self.root, self.latest, self.drop_after, self.dropped, self.ranges = root, "", 0, set(), []
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _send(self, code, body: bytes, ctype="application/json", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                return body

            def do_GET(self):
                port = self.server.server_address[1]
                if self.path == f"/repos/{U.REPO}/releases/latest":
                    v = outer.latest
                    d = outer.root / v
                    assets = [{"name": p.name, "browser_download_url": f"http://127.0.0.1:{port}/dl/{v}/{p.name}",
                               "size": p.stat().st_size} for p in sorted(d.iterdir()) if p.is_file()]
                    body = json.dumps({"tag_name": f"v{v}", "name": f"News Search {v}", "draft": False,
                                       "prerelease": False, "body": (d / "CHANGELOG.txt").read_text("utf-8"),
                                       "published_at": "2026-01-01T00:00:00Z", "assets": assets}).encode()
                    self.wfile.write(self._send(200, body))
                    return
                if self.path.startswith("/dl/"):
                    _, _, v, name = self.path.split("/", 3)
                    p = outer.root / v / name
                    if not p.is_file():
                        self.wfile.write(self._send(404, b"{}"))
                        return
                    data = p.read_bytes()
                    rng = self.headers.get("Range", "")
                    start = int(rng[6:].split("-")[0] or 0) if rng.startswith("bytes=") else 0
                    if name.endswith(".zip"):
                        outer.ranges.append(start)
                    body = data[start:]
                    extra = {"Accept-Ranges": "bytes"}
                    if start:
                        extra["Content-Range"] = f"bytes {start}-{len(data) - 1}/{len(data)}"
                    self.send_response(206 if start else 200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(body)))
                    for k, val in extra.items():
                        self.send_header(k, val)
                    self.end_headers()
                    if outer.drop_after and name.endswith(".zip") and name not in outer.dropped \
                            and len(body) > outer.drop_after:
                        outer.dropped.add(name)  # uma queda por arquivo, no meio do download
                        self.wfile.write(body[:outer.drop_after])
                        self.wfile.flush()
                        self.close_connection = True
                        return
                    for i in range(0, len(body), 1 << 20):
                        self.wfile.write(body[i:i + (1 << 20)])
                    return
                self.wfile.write(self._send(404, b"{}"))

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


# ── aplicativo instalado ────────────────────────────────────────────────────────────────────────────────────────
def runtime() -> dict:
    try:
        return json.loads((HOME / "data" / "desktop-runtime.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def api(method: str, path: str, body: dict | None = None, timeout: float = 30) -> dict:
    port = runtime().get("port")
    if not port:
        raise OSError("aplicativo sem porta registrada")
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=json.dumps(body or {}).encode() if method == "POST" else None,
                                 headers={"Content-Type": "application/json", "X-News-Search": "1",
                                          "Origin": f"http://127.0.0.1:{port}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def wait_health(version: str | None, timeout: float = 180) -> dict | None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            h = api("GET", "/api/health", timeout=5)
            if h.get("ok") and (not version or h.get("version") == version):
                return h
        except (OSError, ValueError, urllib.error.URLError):
            pass
        time.sleep(0.5)
    return None


def progress() -> dict:
    try:
        return json.loads((HOME / "data" / "update" / "progress.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def follow(timeout: float = 900) -> dict:
    t0, last, st = time.time(), "", {}
    time.sleep(1)
    while time.time() - t0 < timeout:
        st = progress()
        key = f"{st.get('state')}|{st.get('step')}"
        if key != last:
            log(f"  [{time.time() - t0:5.1f}s] {st.get('state')} {st.get('percent')}% {st.get('label')}")
            last = key
        if st.get("state") in ("success", "failed", "rolled_back"):
            return st
        time.sleep(0.4)
    return st


def quit_app() -> None:
    launcher = INSTALL / "NewsSearch.exe"
    if launcher.is_file():
        subprocess.run([str(launcher), "--quit"], timeout=90)
    for _ in range(120):
        if not app_processes():
            return
        time.sleep(0.5)


def app_processes() -> list[str]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq NewsSearchApp.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return [ln for ln in out.splitlines() if "NewsSearchApp" in ln]


def close_result_windows() -> None:
    subprocess.run(["taskkill", "/F", "/FI", "IMAGENAME eq NewsSearchUpdate*"], capture_output=True)


def installed() -> dict:
    try:
        return json.loads((INSTALL / "current.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def db_marker(write: str | None = None) -> str | None:
    db = HOME / "data" / "cache.sqlite3"
    c = sqlite3.connect(db, timeout=30)
    try:
        c.execute("CREATE TABLE IF NOT EXISTS e2e_marker (v TEXT)")
        if write is not None:
            c.execute("DELETE FROM e2e_marker")
            c.execute("INSERT INTO e2e_marker VALUES (?)", (write,))
            c.commit()
        row = c.execute("SELECT v FROM e2e_marker").fetchone()
        return row[0] if row else None
    finally:
        c.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--setup", required=True)
    ap.add_argument("--app-dir", required=True)
    ap.add_argument("--work", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--allow-existing", action="store_true")
    ap.add_argument("--keep-installed", action="store_true")
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    if sys.platform != "win32":
        print("somente Windows", file=sys.stderr)
        return 2
    if (INSTALL / "current.json").exists() and not a.allow_existing:
        print(f"Já existe uma instalação em {INSTALL}: use outra conta/VM ou --allow-existing.", file=sys.stderr)
        return 2
    app_dir = Path(a.app_dir)
    base = (app_dir / "_internal" / "VERSION").read_text().strip()
    good, bad = bump(base, 1), bump(base, 2)
    work = Path(a.work) if a.work else Path(os.environ.get("RUNNER_TEMP") or os.environ["TEMP"]) / "news-search-e2e"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    seed = secrets.token_bytes(32)
    t0 = time.time()
    rc = 1
    try:
        log(f"gerando versões de teste {good} (válida) e {bad} (assinatura inválida) a partir de {base}")
        make_release(app_dir, good, work, seed)
        make_release(app_dir, bad, work, seed, bad_sig=True)
        gh = FakeGitHub(work)
        env = {**os.environ, "NEWS_SEARCH_UPDATE_API": f"http://127.0.0.1:{gh.port}",
               "NEWS_SEARCH_UPDATE_PUBKEY": base64.b64encode(U.ed25519_public(seed)).decode()}

        # 1. instalação
        t = time.time()
        r = subprocess.run([a.setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={work / 'setup.log'}"],
                           timeout=1800)
        cur = installed()
        check("instalação silenciosa por usuário", r.returncode == 0 and cur.get("version") == base,
              f"rc={r.returncode} em {time.time() - t:.0f}s · current.json={cur}")
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
                name = winreg.QueryValueEx(k, "DisplayName")[0]
        except OSError:
            name = ""
        check("entrada em Aplicativos instalados", name.startswith("News Search"), name)

        # 2. abertura
        subprocess.Popen([str(INSTALL / "NewsSearch.exe")], env=env, close_fds=True)
        h = wait_health(base)
        check("aplicativo abre pelo lançador", bool(h), json.dumps(h))
        cat = api("GET", "/api/catalog")
        check("catálogo carregado", len(cat.get("sources", [])) > 0, f"{len(cat.get('sources', []))} fontes")
        api("POST", "/api/desktop/settings", {"widget": {"opacity": 0.61, "refresh_min": 45}})
        prefs_before = api("GET", "/api/desktop")["settings"]
        marker = secrets.token_hex(8)
        db_marker(marker)

        # 3. assinatura inválida
        gh.latest = bad
        chk = api("GET", "/api/update/check?force=true", timeout=60)
        check("nova versão detectada", chk.get("latest") == bad and chk.get("available"), json.dumps(chk)[:300])
        api("POST", "/api/update/apply")
        st = follow(300)
        check("assinatura inválida recusada", st.get("state") == "failed" and st.get("failed_step") == "manifest",
              f"{st.get('state')} · {st.get('failed_step')} · {st.get('cause')}")
        check("nada alterado após a recusa", installed().get("version") == base and bool(wait_health(base, 60)))
        close_result_windows()  # a janela de falha fica aberta para o usuário ler; a trava já foi liberada

        # 4. atualização real com queda no download
        gh.latest = good
        size = (work / good / f"{U.DESKTOP_PACKAGE}-{good}.zip").stat().st_size
        gh.drop_after = size // 3
        time.sleep(31)  # "Verificar atualizações" reaproveita a consulta dos últimos 30 s (proteção da API)
        chk = api("GET", "/api/update/check?force=true", timeout=60)
        check("versão válida detectada", chk.get("latest") == good, chk.get("status", ""))
        t = time.time()
        api("POST", "/api/update/apply")
        st = follow(1200)
        check("atualização concluída", st.get("state") == "success", f"{st.get('state')} em {time.time() - t:.0f}s · "
              f"{st.get('cause') or st.get('detail')}")
        check("download retomado com HTTP Range", len(gh.ranges) >= 2 and gh.ranges[0] == 0 and gh.ranges[-1] > 0,
              f"inícios das requisições: {gh.ranges}")
        steps = [ln.split(" ", 1)[1] for ln in st.get("log", [])]
        check("10 etapas registradas", sum(1 for s in steps if s.startswith("Etapa ")) == 10, " | ".join(steps))
        h = wait_health(good, 120)
        check("nova versão em execução", bool(h), json.dumps(h))
        cur = installed()
        check("current.json aponta a nova versão com retorno", cur.get("version") == good and cur.get("previous") == base,
              json.dumps(cur))
        check("componente novo instalado", (INSTALL / "app" / good / "_internal" / f"componente-e2e-{good}.txt").is_file())
        check("confirmação gravada (sem pending.txt)", not (INSTALL / "pending.txt").exists())
        prefs_after = api("GET", "/api/desktop")["settings"]
        check("preferências preservadas", prefs_after == prefs_before)
        check("banco preservado", db_marker() == marker)
        backups = [p.name for p in (HOME / "data" / "update" / "backup").glob("*") if p.is_dir()]
        check("backup criado", any(b.startswith(base) for b in backups), ", ".join(backups))

        # 5. desinstalação
        quit_app()
        unins = INSTALL / "unins000.exe"
        r = subprocess.run([str(unins), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=600)
        for _ in range(60):  # o desinstalador se copia para %TEMP% e termina depois (e repete a remoção de app\)
            if not INSTALL.exists() or not any(INSTALL.rglob("*")):  # unins000.exe se apaga por último
                break
            time.sleep(1)
        rest = sorted(str(f.relative_to(INSTALL)) for f in INSTALL.rglob("*")) if INSTALL.exists() else []
        check("desinstalação remove o programa (inclusive as versões instaladas pelo atualizador)",
              not rest and not app_processes(), f"rc={r.returncode}" + (f" · restos: {rest[:5]}" if rest else ""))
        check("desinstalação mantém os dados do usuário", (HOME / "data" / "cache.sqlite3").is_file() and
              db_marker() == marker)
        rc = 0
    except Fail as e:
        log(f"FALHOU: {e}")
        tail = HOME / "data" / "update" / "update.log"
        if tail.exists():
            print(tail.read_text("utf-8", "replace")[-6000:])
    except Exception as e:  # noqa: BLE001
        log(f"ERRO: {type(e).__name__}: {e}")
        REPORT.append({"check": "execução", "ok": False, "detail": f"{type(e).__name__}: {e}"})
    finally:
        close_result_windows()
        if rc and not a.keep_installed and (INSTALL / "unins000.exe").exists():
            quit_app()
            subprocess.run([str(INSTALL / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                           timeout=600)
        summary = {"ok": rc == 0, "seconds": round(time.time() - t0), "base": base, "checks": REPORT}
        if a.report:
            Path(a.report).write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        log(f"{'APROVADO' if rc == 0 else 'REPROVADO'}: {sum(c['ok'] for c in REPORT)}/{len(REPORT)} verificações "
            f"em {summary['seconds']}s")
    return rc


if __name__ == "__main__":
    sys.exit(main())
