"""Atualizador e reparo do aplicativo executável (NewsSearchUpdate.exe / NewsSearch-Repair.exe).

Somente biblioteca padrão (janela de progresso em Win32 puro: desktop/progress_win.py) e o módulo updater.py (assinatura Ed25519, download
retomável, TLS do Windows + certifi, extração validada). Independente do aplicativo: roda de uma cópia fora da pasta
da versão, então pode instalar uma versão nova de si mesmo.

Instalação:   <install>\\NewsSearch.exe (lançador) · current.json · pending.txt · NewsSearch-Repair.exe
              <install>\\app\\<versão>\\NewsSearchApp.exe + _internal\\ + NewsSearchUpdate.exe + NewsSearch.exe
Dados:        <home>\\data (SQLite, preferências, update\\) e <home>\\models

Fluxo (atualização e reparo): manifesto assinado → download (retomável, SHA-256) → extração validada em
app\\<v>.staging → validação da nova versão (--selftest: dependências, banco numa cópia, modelos) → backup do banco
→ encerramento seguro (drain + shutdown, janelas e bandeja) → troca atômica de current.json (pasta antiga mantida)
→ reinício → validação (versão + /api/catalog) → limpeza. Falha depois da troca ⇒ rollback automático.
Queda de energia: staging incompleto é descartado; current.json é trocado atomicamente; pending.txt faz o lançador
voltar à versão anterior se a nova não confirmar a inicialização duas vezes.

  NewsSearchUpdate.exe --run job.json [--no-gui]
  NewsSearch-Repair.exe [--install DIR] [--package ZIP --manifest JSON --sig SIG] [--no-gui] [--force]
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from pathlib import Path

import updater as U

# 10 etapas com progresso real (a assinatura é conferida antes do download: nada não oficial é baixado por inteiro)
STEPS = {"manifest": (0, 3), "download": (3, 40), "extract": (40, 46), "verify": (46, 60), "backup": (60, 65),
         "stop": (65, 72), "apply": (72, 78), "migrate": (78, 84), "restart": (84, 94), "validate": (94, 99)}
LABELS = {"manifest": "Etapa 1 de 10 · Conferindo a assinatura da atualização",
          "download": "Etapa 2 de 10 · Baixando o pacote oficial (SHA-256)",
          "extract": "Etapa 3 de 10 · Preparando os arquivos numa pasta temporária",
          "verify": "Etapa 4 de 10 · Validando dependências, compatibilidade e modelos de IA",
          "backup": "Etapa 5 de 10 · Backup da instalação, do banco de dados e das preferências",
          "stop": "Etapa 6 de 10 · Encerrando o aplicativo, o widget e o motor com segurança",
          "apply": "Etapa 7 de 10 · Instalando a nova versão",
          "migrate": "Etapa 8 de 10 · Migrando o banco de dados",
          "restart": "Etapa 9 de 10 · Reiniciando o News Search",
          "validate": "Etapa 10 de 10 · Validando e confirmando a atualização",
          "rollback": "Restaurando a versão anterior"}
APP_EXE = "NewsSearchApp.exe"
NO_WINDOW = 0x08000000
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6C1F0E2B-6B1A-4F43-9E39-4E5753A7D1B2}_is1"


# ── processos (ctypes) ──
def _image(pid: int) -> str:
    k = ctypes.windll.kernel32
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.c_ulong(len(buf))
        return buf.value if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(h)


def processes_under(folder: Path) -> list[int]:
    """PIDs de executáveis dentro da pasta (janelas órfãs, host travado)."""
    if os.name != "nt":
        return []
    arr = (ctypes.c_ulong * 4096)()
    need = ctypes.c_ulong()
    ctypes.windll.psapi.EnumProcesses(arr, ctypes.sizeof(arr), ctypes.byref(need))
    base = str(folder.resolve()).lower().rstrip("\\") + "\\"
    me = os.getpid()
    return [p for p in arr[: need.value // 4] if p and p != me and _image(p).lower().startswith(base)]


def kill(pid: int) -> None:
    h = ctypes.windll.kernel32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
    if h:
        ctypes.windll.kernel32.TerminateProcess(h, 1)
        ctypes.windll.kernel32.CloseHandle(h)


def find_install() -> Path | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            p = Path(winreg.QueryValueEx(k, "InstallLocation")[0])
            if (p / "current.json").is_file() or (p / "app").is_dir():
                return p
    except OSError:
        pass
    for p in (Path(sys.executable).resolve().parent,
              Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "News Search"):
        if (p / "current.json").is_file() or (p / "app").is_dir():
            return p
    return None


def default_home() -> Path:
    env = os.environ.get("NEWS_SEARCH_HOME")
    return Path(env) if env else Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "NewsSearch"


def read_current(install: Path) -> dict:
    return U.read_json(install / "current.json") or {}


def installed_version(install: Path) -> str:
    v = read_current(install).get("version")
    if v and (install / "app" / v / APP_EXE).is_file():
        return v
    vs = [d.name for d in (install / "app").glob("*") if U.parse_version(d.name) and (d / APP_EXE).is_file()]
    return max(vs, key=U.parse_version) if vs else "0.0.0"


def _hint(h: str) -> str:
    return (h or "").replace("rode reparar.cmd", "execute o NewsSearch-Repair.exe") \
        .replace("Rode reparar.cmd", "Execute o NewsSearch-Repair.exe").replace("reparar.cmd", "NewsSearch-Repair.exe")


class DesktopUpdater:
    def __init__(self, job: dict, echo: bool = False):
        self.job = job
        self.install = Path(job["install"]).resolve()
        self.home = Path(job.get("home") or default_home())
        self.work = self.home / "data" / "update"
        self.repair = job.get("mode") == "repair"
        self.local = bool(job.get("local"))
        self.cfg = U.settings()
        self.current = job.get("current") or installed_version(self.install)
        rel = job.get("release") or {}
        self.prog = U.Progress(self.work / "progress.json",
                               {"from": self.current, "to": rel.get("version"), "notes": (rel.get("notes") or "")[:4000],
                                "mode": "repair" if self.repair else "update", "desktop": True,
                                "windows": job.get("windows") or {"main": True}}, echo, STEPS, LABELS)
        self.swapped = False
        self.backup_dir: Path | None = None
        self.replaced: list[tuple[Path, Path]] = []  # (arquivo, cópia .bak) na raiz da instalação
        self.old_same: Path | None = None             # reparo da mesma versão: pasta anterior renomeada
        self.prog.write_log(f"[início] {self.prog.state['mode']} {self.current} → {rel.get('version')} | instalação: "
                            f"{self.install} | dados: {self.home} | TLS: {U.ssl_context().news_search_tls}")

    # ── utilitários ──
    def _runtime(self) -> dict:
        return U.read_json(self.home / "data" / "desktop-runtime.json") or {}

    def _api(self, port: int, method: str, path: str, headers: dict | None = None, timeout: float = 10,
             body: dict | None = None) -> dict:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                     data=json.dumps(body or {}).encode() if method == "POST" else None,
                                     headers={"X-News-Search": "1", "Content-Type": "application/json", **(headers or {})})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")

    def _fail(self, stage: str, e: BaseException) -> U.StepError:
        self.prog.write_log(f"[{stage}] ERRO {type(e).__name__}: {e}\n" + traceback.format_exc().rstrip())
        if isinstance(e, U.StepError):
            e.hint = _hint(e.hint)
            return e
        cause, hint = U.explain_error(e)
        return U.StepError(stage, self.prog.state.get("component") or stage, cause, _hint(hint))

    # ── etapas ──
    def step_manifest(self) -> tuple[dict, dict]:
        self.prog.step("manifest", 0.1, "Baixando manifesto e assinatura", "manifesto")
        rel = self.job["release"]
        get = (lambda k, n: Path(rel["assets"][k]).read_bytes()[: n + 1]) if self.local else \
            (lambda k, n: U.fetch_small(rel["assets"][k], self.cfg["test"], n))
        try:
            raw, sig = get("manifest", 2 * 2**20), get("signature", 4096)
        except Exception as e:
            cause, hint = U.explain_error(e)
            raise U.StepError("manifest", "manifesto (GitHub)", cause, _hint(hint)) from e
        m = U.verify_manifest(raw, sig, self.cfg["pubkey"])
        d = U.verify_desktop(m)
        if m["version"] != rel["version"]:
            raise ValueError("manifesto não corresponde ao release")
        newer = U.is_newer(m["version"], self.current)
        same = m["version"] == self.current
        if not (newer or (self.repair and same) or (self.repair and self.job.get("force"))):
            raise U.StepError("manifest", "versão", f"{m['version']} não é mais nova que a instalada ({self.current})",
                              "Downgrade recusado por segurança. O reparo aceita --force.")
        if U.parse_version(self.current) and U.parse_version(d.get("min_from", "0.0.0")) and \
                self.current != "0.0.0" and U.is_newer(d.get("min_from", "0.0.0"), self.current) and not self.repair:
            raise U.StepError("manifest", "versão", f"a versão {self.current} não atualiza direto para {m['version']}",
                              "Baixe e execute o NewsSearch-Setup.exe da página de Releases.")
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / "manifest.json").write_bytes(raw)
        self.prog.step("manifest", 1.0, f"Manifesto assinado conferido (Ed25519): versão {m['version']}")
        return m, d

    def step_download(self, m: dict, d: dict) -> Path:
        size, sha = d["package"]["size"], d["package"]["sha256"]
        if self.local:
            pkg = Path(self.job["release"]["assets"]["package"])
            if not pkg.is_file() or pkg.stat().st_size != size or U.sha256_file(pkg) != sha:
                raise U.StepError("download", "pacote", "pacote local diferente do manifesto assinado",
                                  "Baixe o pacote de novo.")
            self.prog.step("download", 1.0, "SHA-256 conferido", "pacote")
            return pkg
        dl = self.work / "downloads"
        dl.mkdir(parents=True, exist_ok=True)
        for old in dl.iterdir():
            if not old.name.startswith(d["package"]["name"]):
                old.unlink(missing_ok=True)
        dest = dl / d["package"]["name"]
        part = dest.with_name(dest.name + ".part")
        self.prog.step("download", part.stat().st_size / size if part.exists() else 0,
                       "Retomando download interrompido" if part.exists() else "Iniciando download", "pacote")
        last = [0.0]

        def cb(have, total):
            if time.time() - last[0] > 0.3 or have == total:
                last[0] = time.time()
                self.prog.step("download", have / total, f"{have / 2**20:.1f} de {total / 2**20:.1f} MB")
        url = self.job["release"]["assets"]["package"]
        err = None
        for attempt in range(4):  # novas tentativas com espera crescente; o .part é retomado (HTTP Range)
            try:
                U.download(url, dest, size, sha, self.cfg["test"], cb)
                err = None
                break
            except Exception as e:  # noqa: BLE001
                err = e
                if "SHA-256" in str(e) or "endereço" in str(e) or "maior que" in str(e):
                    break
                self.prog.step("download", 0, f"Conexão falhou ({U.explain_error(e)[0]}); nova tentativa em "
                                              f"{10 * (attempt + 1)} s")
                time.sleep(10 * (attempt + 1))
        if err:
            cause, hint = U.explain_error(err)
            raise U.StepError("download", f"pacote ({urllib.parse.urlsplit(url).hostname})", cause, _hint(hint)) from err
        self.prog.step("download", 1.0, "SHA-256 conferido")
        return dest

    def step_extract(self, m: dict, d: dict, pkg: Path) -> Path:
        apps = self.install / "app"
        apps.mkdir(parents=True, exist_ok=True)
        for st in apps.glob("*.staging"):  # sobras de tentativa interrompida
            U.rmtree(st)
        staging = apps / f"{m['version']}.staging"
        self.prog.step("extract", 0.2, "Conferindo assinatura e SHA-256 de cada arquivo", "pacote")
        U.extract_verified(pkg, staging, d)
        if not (staging / APP_EXE).is_file():
            raise U.StepError("extract", "pacote", "pacote sem o executável principal", "")
        self.prog.step("extract", 1.0, f"{len(d['files'])} arquivos conferidos")
        return staging

    def step_verify(self, staging: Path, version: str):
        """Nova versão validada ANTES de tocar na instalação: dependências embutidas, configuração, interface, banco
        (migrações numa cópia) e modelos de IA (os ausentes são instalados e todos são carregados)."""
        self.prog.step("verify", 0.05, "Executando a validação da nova versão", "nova versão")
        env = {**os.environ, "NEWS_SEARCH_HOME": str(self.home)}
        env.pop("NEWS_SEARCH_DESKTOP_TOKEN", None)
        try:
            r = subprocess.run([str(staging / APP_EXE), "--selftest", "--ensure-models", "--json"], env=env,
                               capture_output=True, timeout=1800, creationflags=NO_WINDOW, cwd=staging)
        except subprocess.TimeoutExpired as e:
            raise U.StepError("verify", "nova versão", "a validação não terminou em 30 min", "") from e
        out = r.stdout.decode("utf-8", "replace")
        self.prog.write_log(f"[verify] código {r.returncode}\n{out[-6000:]}\n{r.stderr.decode('utf-8', 'replace')[-3000:]}")
        try:
            rep = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            rep = {}
        if r.returncode != 0 or not rep.get("ok") or rep.get("version") != version:
            bad = [c for c in rep.get("checks", []) if not c.get("ok")]
            what = "; ".join(f"{c['name']}: {c.get('detail', '')}" for c in bad[:3]) or f"código {r.returncode}"
            raise U.StepError("verify", "nova versão", f"a nova versão não passou na validação ({what})",
                              "Nada foi alterado. Veja o registro da atualização.")
        self.prog.step("verify", 1.0, f"{len(rep.get('checks', []))} verificações ok")

    def step_backup(self):
        db = self.home / "data" / "cache.sqlite3"
        dest = self.work / "backup" / f"{self.current}-{time.strftime('%Y%m%d-%H%M%S')}"
        dest.mkdir(parents=True, exist_ok=True)
        self.prog.step("backup", 0.1, "Copiando o banco de dados (cópia consistente)", "banco de dados")
        if db.is_file():
            try:
                src = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=30)
                out = sqlite3.connect(dest / "cache.sqlite3")
                with out:
                    src.backup(out)
                ok = out.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                src.close()
                out.close()
                if not ok:
                    raise ValueError("cópia do banco reprovada na verificação de integridade")
            except Exception as e:
                cause, _ = U.explain_error(e)
                if not self.repair:
                    raise U.StepError("backup", "banco de dados", cause, "Nada foi alterado.") from e
                self.prog.write_log(f"[backup] banco ilegível no reparo: {cause}")
        for name in ("desktop.json",):
            if (self.home / "data" / name).is_file():
                shutil.copy2(self.home / "data" / name, dest / name)
        if (self.install / "current.json").is_file():
            shutil.copy2(self.install / "current.json", dest / "current.json")
        self.backup_dir = dest
        olds = sorted((p for p in (self.work / "backup").iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
        for p in olds[:-2]:  # mantém os 2 backups mais recentes (cada um com uma cópia do banco)
            U.rmtree(p)
        self.prog.step("backup", 1.0, f"Backup em {dest}")

    def step_stop(self):
        rt = self._runtime()
        pid, port = int(rt.get("pid") or self.job.get("pid") or 0), int(rt.get("port") or self.job.get("port") or 0)
        token = self.job.get("token")
        if pid and U.pid_alive(pid) and port:
            if token:
                self.prog.step("stop", 0.05, "Aguardando pesquisas em andamento", "motor")
                try:
                    t0 = time.time()
                    while self._api(port, "POST", "/api/update/drain", {"X-Update-Token": token}).get("running") \
                            and time.time() - t0 < 600:
                        time.sleep(2)
                except OSError as e:
                    self.prog.write_log(f"[stop] drain: {e}")
            self.prog.step("stop", 0.4, "Fechando janelas, widget e bandeja", "aplicativo")
            try:
                if token:
                    self._api(port, "POST", "/api/update/shutdown", {"X-Update-Token": token})
                else:
                    self._api(port, "POST", "/api/desktop/ipc", {"X-Desktop-Token": rt.get("token", "")},
                              body={"cmd": "quit"})
            except OSError as e:
                self.prog.write_log(f"[stop] pedido de encerramento: {e}")
            t0 = time.time()
            while U.pid_alive(pid) and time.time() - t0 < 30:
                time.sleep(0.3)
        left = processes_under(self.install / "app")
        for p in left:  # janelas órfãs ou processo travado: encerra só executáveis desta instalação
            self.prog.write_log(f"[stop] encerrando processo restante {p} ({_image(p)})")
            kill(p)
        time.sleep(0.5 if left else 0)
        if processes_under(self.install / "app"):
            raise U.StepError("stop", "aplicativo", "o aplicativo não encerrou", "Feche o News Search e tente de novo.")
        self.prog.step("stop", 1.0, "Aplicativo encerrado")

    def _write_current(self, version: str, previous: str | None):
        U.write_json(self.install / "current.json", {"version": version, "previous": previous,
                                                     "updated": time.strftime("%Y-%m-%dT%H:%M:%S")})

    def step_apply(self, m: dict, staging: Path):
        v = m["version"]
        target = self.install / "app" / v
        self.prog.step("apply", 0.2, f"Ativando a versão {v}", "instalação")
        if target.exists():
            if v == self.current:  # reparo da mesma versão: a pasta atual fica guardada até a validação
                self.old_same = target.with_name(f"{v}.old")
                U.rmtree(self.old_same)
                os.replace(target, self.old_same)
            elif not U.rmtree(target):
                raise OSError(f"não foi possível limpar {target}")
        os.replace(staging, target)
        (self.install / "pending.txt").write_text("0", encoding="ascii")
        self._write_current(v, self.current if self.current != v and self.current != "0.0.0" else
                            read_current(self.install).get("previous"))
        self.swapped = True
        for name, src_name in (("NewsSearch.exe", "NewsSearch.exe"), ("NewsSearch-Repair.exe", "NewsSearchUpdate.exe")):
            src, dst = target / src_name, self.install / name
            if not src.is_file() or (dst.is_file() and U.sha256_file(src) == U.sha256_file(dst)):
                continue
            try:
                tmp = dst.with_name(dst.name + ".new")
                shutil.copy2(src, tmp)
                if dst.is_file():
                    bak = dst.with_name(dst.name + ".bak")
                    shutil.copy2(dst, bak)
                    self.replaced.append((dst, bak))
                os.replace(tmp, dst)
            except OSError as e:  # o reparo em execução não pode se substituir: fica para a próxima
                self.prog.write_log(f"[apply] {name} não atualizado agora: {e}")
        self.prog.step("apply", 1.0, f"Versão {v} ativada (a anterior foi mantida para retorno)")

    def _launch(self) -> None:
        launcher = self.install / "NewsSearch.exe"
        exe = [str(launcher)] if launcher.is_file() else [str(self.install / "app" / installed_version(self.install) / APP_EXE)]
        env = {k: v for k, v in os.environ.items() if not k.startswith("NEWS_SEARCH_UPDATE") or self.cfg["test"]}
        if self.home != default_home() or os.environ.get("NEWS_SEARCH_HOME"):
            env["NEWS_SEARCH_HOME"] = str(self.home)
        subprocess.Popen(exe + ["--after-update"], env=env, close_fds=True, creationflags=0x00000008 | 0x00000200,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _wait_healthy(self, version: str, limit: float = 180) -> bool:
        t0 = time.time()
        rt_file = self.home / "data" / "desktop-runtime.json"
        while time.time() - t0 < limit:
            rt = U.read_json(rt_file) or {}
            if rt.get("port") and U.pid_alive(int(rt.get("pid") or 0)):
                try:
                    h = self._api(int(rt["port"]), "GET", "/api/health", timeout=3)
                    if h.get("version") == version:
                        cat = self._api(int(rt["port"]), "GET", "/api/catalog", timeout=15)
                        return bool(cat.get("sources"))
                    self.prog.write_log(f"[restart] versão em execução {h.get('version')} ≠ {version}")
                    return False
                except OSError:
                    pass
            time.sleep(0.5)
        return False

    def step_migrate(self, version: str):
        """Migrações do banco real pela nova versão, antes de abri-la (o backup da etapa 5 permite desfazer)."""
        self.prog.step("migrate", 0.1, "Aplicando as migrações da nova versão", "banco de dados")
        env = {**os.environ, "NEWS_SEARCH_HOME": str(self.home)}
        env.pop("NEWS_SEARCH_DESKTOP_TOKEN", None)
        exe = self.install / "app" / version / APP_EXE
        try:
            r = subprocess.run([str(exe), "--migrate", "--json"], env=env, capture_output=True, timeout=900,
                               creationflags=NO_WINDOW, cwd=exe.parent)
        except subprocess.TimeoutExpired as e:
            raise U.StepError("migrate", "banco de dados", "a migração não terminou em 15 min", "") from e
        out = r.stdout.decode("utf-8", "replace")
        self.prog.write_log(f"[migrate] código {r.returncode}\n{out[-2000:]}\n{r.stderr.decode('utf-8', 'replace')[-3000:]}")
        try:
            rep = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            rep = {}
        if r.returncode != 0 or not rep.get("ok"):
            raise U.StepError("migrate", "banco de dados", f"a migração do banco falhou ({rep.get('error') or r.returncode})",
                              "A versão anterior e o banco foram restaurados automaticamente.")
        self.prog.step("migrate", 1.0, f"Banco no esquema {rep.get('schema')} ({rep.get('articles')} notícias preservadas)")

    def step_restart(self, version: str):
        self.prog.step("restart", 0.1, "Iniciando a nova versão", "aplicativo")
        self._launch()
        if not self._wait_healthy(version):
            raise U.StepError("restart", "aplicativo", "a nova versão não respondeu corretamente ao ser iniciada",
                              "A versão anterior foi restaurada automaticamente. Veja o registro da atualização.")
        self.prog.step("restart", 1.0, f"Versão {version} em execução")

    def step_validate(self, version: str):
        self.prog.step("validate", 0.3, "Conferindo versão, catálogo e banco", "aplicativo")
        if not self._wait_healthy(version, 60):
            raise U.StepError("validate", "aplicativo", "a nova versão parou de responder logo após iniciar",
                              "A versão anterior foi restaurada automaticamente. Veja o registro da atualização.")
        (self.install / "pending.txt").unlink(missing_ok=True)  # confirmação: o lançador não volta mais
        self.prog.step("validate", 1.0, f"Versão {version} em execução e validada")

    def _cleanup(self, version: str):
        U.rmtree(self.work / "downloads")
        keep = {version, self.current}
        for d in (self.install / "app").iterdir():
            if d.is_dir() and d.name not in keep:  # mantém só a atual e a anterior (retorno manual)
                U.rmtree(d)
        for _, bak in self.replaced:
            bak.unlink(missing_ok=True)

    def _rollback(self, f: U.StepError, version: str):
        self.prog.step("rollback", 0, "Restaurando a versão anterior", "rollback")
        self.prog.write_log(f"[rollback] motivo: {f.component}: {f.cause}")
        for p in processes_under(self.install / "app"):
            kill(p)
        time.sleep(0.5)
        if self.swapped:
            if self.old_same:
                U.rmtree(self.install / "app" / version)
                os.replace(self.old_same, self.install / "app" / version)
            if self.current != "0.0.0" and (self.install / "app" / self.current / APP_EXE).is_file():
                prev = (U.read_json(self.backup_dir / "current.json") if self.backup_dir else None) or {}
                self._write_current(self.current, prev.get("previous"))
            (self.install / "pending.txt").unlink(missing_ok=True)
            for dst, bak in self.replaced:
                try:
                    os.replace(bak, dst)
                except OSError as e:
                    self.prog.write_log(f"[rollback] {dst.name}: {e}")
            db = self.home / "data" / "cache.sqlite3"
            if self.backup_dir and (self.backup_dir / "cache.sqlite3").is_file():
                for ext in ("-wal", "-shm"):
                    Path(str(db) + ext).unlink(missing_ok=True)
                shutil.copy2(self.backup_dir / "cache.sqlite3", db)  # a nova versão pode ter migrado o banco
            if version != self.current and not self.old_same:
                U.rmtree(self.install / "app" / version)
        if self.current != "0.0.0":
            self._launch()
            ok = self._wait_healthy(self.current, 120)
            self.prog.write_log(f"[rollback] versão {self.current} {'em execução' if ok else 'NÃO respondeu'}")
        self.prog.finish("rolled_back", error=f"{f.component}: {f.cause}", failure=f)

    def run(self) -> bool:
        stage = "manifest"
        version = (self.job.get("release") or {}).get("version") or "?"
        try:
            m, d = self.step_manifest()
            version = m["version"]
            stage = "download"
            pkg = self.step_download(m, d)
            stage = "extract"
            staging = self.step_extract(m, d, pkg)
            stage = "verify"
            self.step_verify(staging, version)
            stage = "backup"
            self.step_backup()
            stage = "stop"
            self.step_stop()
        except Exception as e:  # nada foi alterado na instalação
            f = self._fail(stage, e)
            for st in (self.install / "app").glob("*.staging"):  # pasta temporária da versão recusada (~200 MB)
                U.rmtree(st)
            if stage in ("extract", "verify"):  # pacote íntegro, mas recusado: não vale a pena guardar
                U.rmtree(self.work / "downloads")
            try:
                p = self._runtime()
                if p.get("port") and self.job.get("token"):
                    self._api(int(p["port"]), "POST", "/api/update/undrain", {"X-Update-Token": self.job["token"]})
            except OSError:
                pass
            if stage == "stop" and not processes_under(self.install / "app") and self.current != "0.0.0":
                self._launch()
            self.prog.finish("failed", error=f"{f.component}: {f.cause}", failure=f)
            return False
        try:
            stage = "apply"
            self.step_apply(m, staging)
            stage = "migrate"
            self.step_migrate(version)
            stage = "restart"
            self.step_restart(version)
            stage = "validate"
            self.step_validate(version)
        except Exception as e:
            self._rollback(self._fail(stage, e), version)
            return False
        if self.old_same:
            U.rmtree(self.old_same)
        self._cleanup(version)
        self.prog.finish("success", detail=f"Versão {version} instalada e validada.")
        return True


# ── reparo: release mais recente do GitHub (ou pacote local) ──
def repair_job(a, install: Path, home: Path) -> dict:
    cur = installed_version(install)
    if a.package:
        m = json.loads(Path(a.manifest).read_bytes())
        rel = {"version": m["version"], "notes": "", "assets": {"package": a.package, "manifest": a.manifest,
                                                               "signature": a.sig}}
        return {"mode": "repair", "local": True, "install": str(install), "home": str(home), "current": cur,
                "release": rel, "force": a.force}
    cfg = U.settings()
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=U.ssl_context()))
    req = urllib.request.Request(cfg["latest_url"], headers={"Accept": "application/vnd.github+json", "User-Agent": U.UA})
    try:
        with opener.open(req, timeout=20) as r:
            data = json.loads(r.read(4 * 2**20))
    except Exception as e:
        cause, hint = U.explain_error(e)
        raise U.StepError("manifest", "GitHub Releases", cause, _hint(hint)) from e
    rel = U.release_info(data, desktop=True)
    if not rel:
        raise U.StepError("manifest", "GitHub Releases", "a versão publicada mais recente não tem o pacote do aplicativo",
                          "Baixe o NewsSearch-Setup.exe na página de Releases.")
    return {"mode": "repair", "install": str(install), "home": str(home), "current": cur, "release": rel,
            "force": a.force}


# ── janela de progresso: Win32 puro (desktop/progress_win.py), sem tkinter ──
def _window(title: str, gui: bool):
    if not gui:
        return None
    try:
        from desktop.progress_win import Window
        return Window(title)
    except Exception:  # noqa: BLE001  sem janela, a atualização continua (progresso em progress.json e no registro)
        traceback.print_exc()
        return None


def _run_with_ui(make, title: str, gui: bool, done=None) -> int:
    """`done` roda assim que o trabalho termina (libera a trava), sem esperar o usuário fechar a janela."""
    result = {"ok": False}
    win = _window(title, gui)

    def work():
        try:
            _work()
        finally:
            if done:
                done()

    def _work():
        try:
            u = make()
            if win:
                u.prog.listeners.append(win.push)
                win.push(dict(u.prog.state))
            result["ok"] = u.run()
        except U.StepError as e:
            if win:
                win.push({"state": "failed", "percent": 0, "label": "Não foi possível concluir", "component": e.component,
                          "cause": e.cause, "hint": e.hint, "log_file": ""})
            print(f"ERRO: {e.component}: {e.cause} — {e.hint}", file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            if win:
                win.push({"state": "failed", "percent": 0, "label": "Erro inesperado", "component": type(e).__name__,
                          "cause": str(e), "hint": "", "log_file": ""})
            traceback.print_exc()
    t = threading.Thread(target=work, daemon=True)
    t.start()
    if win:
        win.loop()
    t.join()
    return 0 if result["ok"] else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="NewsSearch-Repair")
    ap.add_argument("--run")
    ap.add_argument("--repair", action="store_true")
    ap.add_argument("--install")
    ap.add_argument("--home")
    ap.add_argument("--package")
    ap.add_argument("--manifest")
    ap.add_argument("--sig")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-gui", action="store_true")
    a, _ = ap.parse_known_args(argv)
    vendor = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    if (vendor / "cacert.pem").is_file():
        U.configure_tls(cafile=vendor / "cacert.pem")
    gui = not a.no_gui
    if a.run:
        job = json.loads(Path(a.run).read_text(encoding="utf-8"))
        lock = Path(job["home"]) / "data" / "update" / "update.lock"
        try:
            return _run_with_ui(lambda: DesktopUpdater(job, echo=not gui), "Atualizando o News Search", gui,
                                done=lambda: lock.unlink(missing_ok=True))
        finally:
            lock.unlink(missing_ok=True)
            Path(a.run).unlink(missing_ok=True)
    # reparo (padrão do NewsSearch-Repair.exe)
    home = Path(a.home) if a.home else default_home()
    install = Path(a.install) if a.install else find_install()
    if not install:
        msg = "Nenhuma instalação do News Search encontrada. Baixe e execute o NewsSearch-Setup.exe."
        if gui:
            ctypes.windll.user32.MessageBoxW(None, msg, "News Search — reparo", 0x30)
        print(msg, file=sys.stderr)
        return 2
    lock = home / "data" / "update" / "update.lock"
    if not U.acquire_lock(lock):
        msg = "Já existe uma atualização ou reparo em andamento."
        if gui:
            ctypes.windll.user32.MessageBoxW(None, msg, "News Search — reparo", 0x30)
        print(msg, file=sys.stderr)
        return 3
    try:
        return _run_with_ui(lambda: DesktopUpdater(repair_job(a, install, home), echo=not gui),
                            "Reparando o News Search", gui, done=lambda: lock.unlink(missing_ok=True))
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
