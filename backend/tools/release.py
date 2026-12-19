"""Ferramentas de release (usadas pelo GitHub Actions e em testes locais). Somente biblioteca padrão.

  python -m tools.release validate --version 1.2.3   # semver estável, igual a VERSION, tag ainda inexistente
  python -m tools.release audit                       # arquivos + histórico Git: credenciais/dados sensíveis
  python -m tools.release package --version 1.2.3 --out DIR [--dist ../frontend/dist]
  python -m tools.release desktop --out DIR --app-dir APP   # + pacote do aplicativo executável (app\\<versão>)
  python -m tools.release sign DIR                    # chave em RELEASE_SIGNING_KEY (base64 de 32 bytes)
  python -m tools.release verify DIR                  # confere com a chave pública embutida no atualizador
(executar a partir de backend/)
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import updater as U

ROOT = Path(__file__).resolve().parents[2]
EXCLUDE = (".github/", ".claude/", ".gitattributes", ".gitignore", "CLAUDE.md", "frontend/dist/")


def git(*args: str, binary: bool = False):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def fail(msg: str) -> None:
    print(f"ERRO: {msg}", file=sys.stderr)
    sys.exit(1)


# ── validação ──
def cmd_validate(a):
    v = a.version
    if not U.parse_version(v) or v.startswith("v"):
        fail(f"versão {v!r} não é MAJOR.MINOR.PATCH estável")
    if U.read_version(ROOT) != v:
        fail(f"arquivo VERSION ({U.read_version(ROOT)}) difere da versão pedida ({v})")
    tags = [t for t in git("tag", "--list", "v*").split() if U.parse_version(t)]
    if f"v{v}" in tags:
        fail(f"a tag v{v} já existe")
    newest = max(tags, key=U.parse_version, default=None)
    if newest and not U.is_newer(v, newest):
        fail(f"{v} não é maior que a última versão publicada ({newest})")
    print(f"ok: {v} (anterior: {newest or 'nenhuma'})")


# ── auditoria ──
SECRET_PATTERNS = {
    "chave privada": r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED |PGP )?PRIVATE KEY",
    "token GitHub": r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})",
    "chave AWS": r"\bAKIA[0-9A-Z]{16}\b",
    "chave Google": r"\bAIza[0-9A-Za-z_\-]{35}\b",
    "token Slack": r"\bxox[abprs]-[0-9A-Za-z-]{10,}",
    "chave OpenAI/Anthropic": r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{24,}",
    "JWT": r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",
    "senha em URL": r"\b[a-z][a-z0-9+.-]*://[^/\s:@\"']{1,64}:[^/\s@\"']{3,64}@[\w.-]+",
    "credencial atribuída": r"(?i)\b(?:password|passwd|senha|secret|api[_-]?key|access[_-]?token|client[_-]?secret)"
                            r"\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']",
}
FORBIDDEN_PATHS = r"(?i)(^|/)(\.env(\..*)?|.*\.(sqlite3?|db|pem|key|p12|pfx|keystore|jks)|id_(rsa|ed25519|ecdsa)|" \
                  r"settings\.local\.json|credentials\.json|.*RELEASE_SIGNING_KEY.*)$|^backend/(data|models|\.venv)/"


def _scan(text: str, where: str, out: list):
    for name, pat in SECRET_PATTERNS.items():
        for m in re.finditer(pat, text):
            out.append(f"{where}: {name}: {m.group(0)[:12]}…")


def cmd_audit(a):
    problems: list[str] = []
    files = git("ls-files", "-z").split("\0")
    for f in filter(None, files):
        if re.search(FORBIDDEN_PATHS, f):
            problems.append(f"arquivo sensível versionado: {f}")
        p = ROOT / f
        if p.is_file() and p.stat().st_size < 5 * 2**20:
            _scan(p.read_text("utf-8", "replace"), f, problems)
    history_paths = set(git("log", "--all", "--format=", "--name-only").split("\n"))
    for f in sorted(filter(None, history_paths)):
        if re.search(FORBIDDEN_PATHS, f):
            problems.append(f"arquivo sensível no histórico: {f}")
    added = [ln[1:] for ln in git("log", "--all", "-p", "--no-color", "--format=commit %H").split("\n")
             if ln.startswith("+") and not ln.startswith("+++")]
    _scan("\n".join(added), "histórico", problems)
    emails = set(git("log", "--all", "--format=%ae%n%ce").split())
    for e in sorted(emails - {"noreply@github.com"}):
        print(f"aviso: e-mail de autor público no histórico: {e}")
    if problems:
        for p in sorted(set(problems)):
            print("BLOQUEADO:", p, file=sys.stderr)
        fail(f"{len(set(problems))} ocorrência(s) sensível(is): publicação interrompida")
    print(f"ok: {len([f for f in files if f])} arquivos e {len(added)} linhas do histórico sem credenciais")


# ── pacote ──
def cmd_package(a):
    v = a.version
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    dist = Path(a.dist) if a.dist else ROOT / "frontend" / "dist"
    if not (dist / "index.html").exists():
        fail(f"interface compilada não encontrada em {dist}")
    entries: dict[str, bytes] = {}
    for f in filter(None, git("ls-files", "-z").split("\0")):
        if f.startswith(EXCLUDE) or f in EXCLUDE:
            continue
        entries[f] = git("show", f"HEAD:{f}", binary=True)
    for p in sorted(dist.rglob("*")):
        if p.is_file():
            entries["frontend/dist/" + p.relative_to(dist).as_posix()] = p.read_bytes()
    if entries.get("VERSION", b"").decode().strip() != v:
        fail("VERSION do commit difere da versão do pacote")
    for name in entries:
        U.safe_relpath(name)
    pkg_name = f"{U.PACKAGE_NAME}-{v}.zip"
    pkg = out / pkg_name
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, entries[name])
    commit = git("rev-parse", "HEAD").strip()
    manifest = {"format": 1, "name": U.PACKAGE_NAME, "repo": U.REPO, "version": v, "tag": f"v{v}", "commit": commit,
                "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "package": {"name": pkg_name, "size": pkg.stat().st_size, "sha256": U.sha256_file(pkg)},
                "files": {n: hashlib.sha256(b).hexdigest() for n, b in sorted(entries.items())}}
    (out / "manifest.json").write_bytes(json.dumps(manifest, indent=1, sort_keys=True).encode())
    (out / "CHANGELOG.txt").write_text(changelog(v), encoding="utf-8")
    print(f"ok: {pkg_name} ({pkg.stat().st_size / 2**20:.1f} MB, {len(entries)} arquivos)")


def cmd_desktop(a):
    """Acrescenta ao manifesto (antes de assinar) o pacote do aplicativo executável: conteúdo de app\\<versão>."""
    out = Path(a.out)
    app = Path(a.app_dir)
    m = json.loads((out / "manifest.json").read_text("utf-8"))
    v = m["version"]
    if not (app / "NewsSearchApp.exe").is_file() or not (app / "NewsSearchUpdate.exe").is_file():
        fail(f"aplicativo montado não encontrado em {app}")
    files = sorted(p for p in app.rglob("*") if p.is_file())
    names = {p.relative_to(app).as_posix(): p for p in files}
    for n in names:
        U.safe_relpath(n)
    pkg_name = f"{U.DESKTOP_PACKAGE}-{v}.zip"
    pkg = out / pkg_name
    with zipfile.ZipFile(pkg, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(names):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            with names[name].open("rb") as src, z.open(info, "w", force_zip64=True) as dst:
                while chunk := src.read(1 << 20):
                    dst.write(chunk)
    m["desktop"] = {"package": {"name": pkg_name, "size": pkg.stat().st_size, "sha256": U.sha256_file(pkg)},
                    "files": {n: U.sha256_file(p) for n, p in sorted(names.items())},
                    "min_from": a.min_from}
    U.verify_desktop(m)
    (out / "manifest.json").write_bytes(json.dumps(m, indent=1, sort_keys=True).encode())
    print(f"ok: {pkg_name} ({pkg.stat().st_size / 2**20:.1f} MB, {len(names)} arquivos)")


def changelog(v: str) -> str:
    """Seção da versão em CHANGELOG.md; senão, commits desde a tag anterior."""
    md = ROOT / "CHANGELOG.md"
    if md.exists():
        m = re.search(rf"^## \[?{re.escape(v)}\]?[^\n]*\n(.*?)(?=^## |\Z)", md.read_text("utf-8"), re.S | re.M)
        if m and m.group(1).strip():
            return m.group(1).strip() + "\n"
    tags = sorted((t for t in git("tag", "--list", "v*").split() if U.parse_version(t)), key=U.parse_version)
    rng = f"{tags[-1]}..HEAD" if tags else "HEAD"
    lines = [f"- {s}" for s in git("log", rng, "--no-merges", "--format=%s").splitlines() if s.strip()]
    return "\n".join(lines[:60]) + "\n" if lines else "Correções e melhorias.\n"


def _sums(out: Path):
    names = sorted(p.name for p in out.iterdir() if p.is_file() and p.name != "SHA256SUMS.txt")
    (out / "SHA256SUMS.txt").write_text("".join(f"{U.sha256_file(out / n)}  {n}\n" for n in names), encoding="utf-8")


def cmd_sign(a):
    out = Path(a.dir)
    key = os.environ.get("RELEASE_SIGNING_KEY", "").strip()
    if not key:
        fail("segredo RELEASE_SIGNING_KEY ausente: publicação não autorizada")
    seed = base64.b64decode(key)
    if base64.b64encode(U.ed25519_public(seed)).decode() != U.PUBLIC_KEY:
        fail("RELEASE_SIGNING_KEY não corresponde à chave pública embutida no atualizador")
    raw = (out / "manifest.json").read_bytes()
    (out / "manifest.json.sig").write_text(base64.b64encode(U.ed25519_sign(seed, raw)).decode() + "\n")
    _sums(out)
    print("ok: manifesto assinado")


def cmd_verify(a):
    out = Path(a.dir)
    pub = base64.b64decode(os.environ.get("NEWS_SEARCH_UPDATE_PUBKEY") or U.PUBLIC_KEY)
    m = U.verify_manifest((out / "manifest.json").read_bytes(), (out / "manifest.json.sig").read_bytes(), pub)
    pkg = out / m["package"]["name"]
    if U.sha256_file(pkg) != m["package"]["sha256"] or pkg.stat().st_size != m["package"]["size"]:
        fail("pacote não confere com o manifesto")
    U.extract_verified(pkg, out / "_verify", m)
    import shutil
    shutil.rmtree(out / "_verify")
    print(f"ok: {m['package']['name']} íntegro e assinado ({len(m['files'])} arquivos)")
    if "desktop" in m:
        d = U.verify_desktop(m)
        dp = out / d["package"]["name"]
        if U.sha256_file(dp) != d["package"]["sha256"] or dp.stat().st_size != d["package"]["size"]:
            fail("pacote do aplicativo não confere com o manifesto")
        U.extract_verified(dp, out / "_verify", d)
        shutil.rmtree(out / "_verify")
        print(f"ok: {d['package']['name']} íntegro e assinado ({len(d['files'])} arquivos)")


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("validate")
    p.add_argument("--version", required=True)
    sp.add_parser("audit")
    p = sp.add_parser("package")
    p.add_argument("--version", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--dist")
    p = sp.add_parser("desktop")
    p.add_argument("--out", required=True)
    p.add_argument("--app-dir", required=True)
    p.add_argument("--min-from", default="0.0.0")
    for name in ("sign", "verify"):
        sp.add_parser(name).add_argument("dir")
    a = ap.parse_args()
    {"validate": cmd_validate, "audit": cmd_audit, "package": cmd_package, "sign": cmd_sign,
     "verify": cmd_verify, "desktop": cmd_desktop}[a.cmd](a)


if __name__ == "__main__":
    main()
