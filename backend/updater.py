"""Atualizador do News Search (somente biblioteca padrão).

Dois usos:
- importado pelo backend e por tools/release.py: versão, assinatura Ed25519, manifesto, extração segura;
- processo independente (`python -I updater.py --run <job.json>`), iniciado pelo backend quando o usuário clica em
  "Atualizar agora". Ele baixa e valida o pacote, prepara as dependências, aguarda as pesquisas, encerra o motor, faz
  backup (arquivos, ambiente Python e SQLite), aplica, reinicia e valida. Qualquer falha depois de parar o motor
  restaura a versão anterior. O progresso fica em backend/data/update/progress.json; com o motor parado, o próprio
  atualizador o serve na mesma porta, de modo que a página continua mostrando a barra.
- reparo (`python -I updater.py --repair ...`), chamado por reparar.ps1 com pacote já baixado e verificado: mesmo
  fluxo (validação, dependências, backup, aplicação, reinício e rollback), sem depender do atualizador instalado.
- diagnóstico (`python -I updater.py --diagnose <raiz>`): Python, ambiente, dependências, modelos e TLS com o GitHub.

TLS: a validação de certificados nunca é desligada. O contexto usa o verificador do próprio Windows (truststore:
mesma cadeia do navegador, raízes baixadas sob demanda, certificados corporativos e proxy de inspeção) e, se ele não
fechar a cadeia, o pacote de raízes do certifi. O `ssl` padrão do Python só enxerga as raízes já gravadas no
repositório do Windows; num Windows recém-instalado as raízes do GitHub (Sectigo E46, ISRG) ainda não estão lá ⇒
"CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate" (causa da falha corrigida na versão 1.0.3).
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

REPO = "VictorAlexandreMuller/news-search"
API = "https://api.github.com"
# Chave pública da assinatura dos releases (a privada fica só no segredo RELEASE_SIGNING_KEY do GitHub Actions).
PUBLIC_KEY = "sBE55uTH3J61HlEmJFr2soIUyTNmIotQlIq8xAeuN6Y="
PACKAGE_NAME = "news-search"
INSTALLED_MANIFEST = "release-manifest.json"
# Nunca tocados por uma atualização (histórico, cache, modelos, ambiente, repositório Git).
PROTECTED = ("backend/data/", "backend/models/", "backend/.venv", ".git/", "frontend/node_modules/", ".github/")
PRESERVE_IF_EDITED = ("backend/config/",)  # configurações editadas localmente
MAX_PACKAGE = 300 * 2**20
MAX_UNPACKED = 900 * 2**20
UA = "NewsSearch-Updater"
ARGOS_URL = "https://argos-net.com/v1/translate-{pair}.argosmodel"  # índice oficial Argos (o mesmo do instalador)
PY_MIN, PY_MAX = (3, 11), (3, 13)


# ── versão ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def parse_version(s: str | None) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})\.(0|[1-9]\d{0,5})", (s or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def read_version(root: Path) -> str:
    v = (root / "VERSION").read_text(encoding="utf-8").strip()
    if not parse_version(v):
        raise ValueError(f"VERSION inválido: {v!r}")
    return v


def is_newer(candidate: str, current: str) -> bool:
    a, b = parse_version(candidate), parse_version(current)
    return bool(a and b and a > b)


# ── Ed25519 (RFC 8032), verificação e assinatura em Python puro ─────────────────────────────────────────────────────
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y: int, sign: int) -> int | None:
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    if (x * x - xx) % _P:
        return None
    if x == 0 and sign:
        return None
    return _P - x if (x & 1) != sign else x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _xrecover(_BY, 0)
_G = (_BX, _BY, 1, _BX * _BY % _P)


def _add(p, q):
    a = (p[1] - p[0]) * (q[1] - q[0]) % _P
    b = (p[1] + p[0]) * (q[1] + q[0]) % _P
    c = 2 * p[3] * q[3] * _D % _P
    d = 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(s: int, p):
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _add(q, p)
        p = _add(p, p)
        s >>= 1
    return q


def _eq(p, q) -> bool:
    return (p[0] * q[2] - q[0] * p[2]) % _P == 0 and (p[1] * q[2] - q[1] * p[2]) % _P == 0


def _compress(p) -> bytes:
    zi = pow(p[2], _P - 2, _P)
    x, y = p[0] * zi % _P, p[1] * zi % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _decompress(s: bytes):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign, y = y >> 255, y & ((1 << 255) - 1)
    if y >= _P:
        return None
    x = _xrecover(y, sign)
    return None if x is None else (x, y, 1, x * y % _P)


def _hint(b: bytes) -> int:
    return int.from_bytes(hashlib.sha512(b).digest(), "little") % _L


def _expand(seed: bytes):
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a = (a & ((1 << 254) - 8)) | (1 << 254)
    return a, h[32:]


def ed25519_public(seed: bytes) -> bytes:
    return _compress(_mul(_expand(seed)[0], _G))


def ed25519_sign(seed: bytes, msg: bytes) -> bytes:
    if len(seed) != 32:
        raise ValueError("chave privada Ed25519 deve ter 32 bytes")
    a, prefix = _expand(seed)
    pub = _compress(_mul(a, _G))
    r = _hint(prefix + msg)
    rs = _compress(_mul(r, _G))
    s = (r + _hint(rs + pub + msg) * a) % _L
    return rs + s.to_bytes(32, "little")


def ed25519_verify(pub: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pub) != 32 or len(sig) != 64:
        return False
    a, r = _decompress(pub), _decompress(sig[:32])
    s = int.from_bytes(sig[32:], "little")
    if a is None or r is None or s >= _L:
        return False
    h = _hint(sig[:32] + pub + msg)
    return _eq(_mul(s, _G), _add(r, _mul(h, a)))


# ── configuração (com substituição só para testes locais) ───────────────────────────────────────────────────────────
def _loopback(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost")


def settings() -> dict:
    """API e chave oficiais. NEWS_SEARCH_UPDATE_API/NEWS_SEARCH_UPDATE_PUBKEY só valem apontando para 127.0.0.1 (testes)."""
    api, key, test = API, PUBLIC_KEY, False
    alt = os.environ.get("NEWS_SEARCH_UPDATE_API", "")
    if alt and _loopback(alt):
        api, key, test = alt.rstrip("/"), os.environ.get("NEWS_SEARCH_UPDATE_PUBKEY", PUBLIC_KEY), True
    return {"api": api, "pubkey": base64.b64decode(key), "test": test,
            "latest_url": f"{api}/repos/{REPO}/releases/latest"}


def allowed_download(url: str, test: bool = False) -> bool:
    u = urllib.parse.urlsplit(url)
    if test and _loopback(url):
        return True
    if u.scheme != "https" or u.username or u.password or (u.port not in (None, 443)):
        return False
    host = (u.hostname or "").lower()
    if host == "github.com":
        return u.path.startswith(f"/{REPO}/releases/download/")
    return host.endswith(".githubusercontent.com")


DESKTOP_PACKAGE = "news-search-desktop"  # aplicativo executável (PyInstaller), no mesmo manifesto assinado


def release_info(data: dict, desktop: bool = False) -> dict | None:
    """Release estável e completo (zip + manifesto + assinatura) ou None. desktop: exige o pacote do executável."""
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name", ""))
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag) or not parse_version(tag):
        return None
    version = tag[1:]
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets") or [] if isinstance(a, dict)}
    pkg = f"{DESKTOP_PACKAGE if desktop else PACKAGE_NAME}-{version}.zip"
    if not all(isinstance(assets.get(n), str) for n in (pkg, "manifest.json", "manifest.json.sig")):
        return None
    return {"version": version, "tag": tag, "notes": str(data.get("body") or "")[:20000],
            "published_at": data.get("published_at"), "html_url": data.get("html_url"),
            "assets": {"package": assets[pkg], "manifest": assets["manifest.json"],
                       "signature": assets["manifest.json.sig"]}}


# ── manifesto e pacote ──────────────────────────────────────────────────────────────────────────────────────────────
def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_relpath(name: str) -> str:
    """Caminho relativo seguro dentro da instalação (proteção contra Zip Slip e áreas protegidas)."""
    if not name or "\\" in name or name.startswith("/") or ":" in name or "\x00" in name or len(name) > 240:
        raise ValueError(f"caminho inválido no pacote: {name!r}")
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts) or any(p.endswith((" ", ".")) for p in parts):
        raise ValueError(f"caminho inválido no pacote: {name!r}")
    low = name.lower()
    if low == INSTALLED_MANIFEST or any(low == p.rstrip("/") or low.startswith(p.rstrip("/") + "/") for p in PROTECTED):
        raise ValueError(f"o pacote tenta alterar área protegida: {name!r}")
    return name


def verify_manifest(raw: bytes, sig_text: bytes | str, pubkey: bytes) -> dict:
    try:
        sig = base64.b64decode(sig_text.strip() if isinstance(sig_text, (bytes, str)) else b"", validate=True)
    except ValueError as e:
        raise ValueError("assinatura do manifesto ilegível") from e
    if not ed25519_verify(pubkey, raw, sig):
        raise ValueError("assinatura do manifesto inválida: pacote não é oficial ou foi adulterado")
    m = json.loads(raw.decode("utf-8"))
    ok = (m.get("format") == 1 and m.get("repo") == REPO and m.get("name") == PACKAGE_NAME
          and parse_version(m.get("version")) and m.get("tag") == f"v{m.get('version')}"
          and isinstance(m.get("package"), dict) and re.fullmatch(r"[0-9a-f]{64}", str(m["package"].get("sha256")))
          and isinstance(m["package"].get("size"), int) and 0 < m["package"]["size"] <= MAX_PACKAGE
          and m["package"].get("name") == f"{PACKAGE_NAME}-{m.get('version')}.zip"
          and isinstance(m.get("files"), dict) and m["files"])
    if not ok:
        raise ValueError("manifesto em formato inesperado")
    for p, h in m["files"].items():
        safe_relpath(p)
        if not re.fullmatch(r"[0-9a-f]{64}", str(h)):
            raise ValueError("manifesto com hash inválido")
    return m


def verify_desktop(m: dict) -> dict:
    """Seção "desktop" do manifesto (já verificado): pacote do executável e hash de cada arquivo."""
    d = m.get("desktop")
    v = m.get("version")
    ok = (isinstance(d, dict) and isinstance(d.get("package"), dict) and isinstance(d.get("files"), dict) and d["files"]
          and d["package"].get("name") == f"{DESKTOP_PACKAGE}-{v}.zip"
          and re.fullmatch(r"[0-9a-f]{64}", str(d["package"].get("sha256")))
          and isinstance(d["package"].get("size"), int) and 0 < d["package"]["size"] <= MAX_PACKAGE
          and isinstance(d.get("min_from", "0.0.0"), str))
    if not ok:
        raise ValueError("manifesto sem o pacote do aplicativo executável")
    for p, h in d["files"].items():
        safe_relpath(p)
        if not re.fullmatch(r"[0-9a-f]{64}", str(h)):
            raise ValueError("manifesto com hash inválido")
    return d


def extract_verified(zip_path: Path, dest: Path, manifest: dict) -> None:
    """Extrai só o que o manifesto assinado lista, conferindo SHA-256 de cada arquivo."""
    if dest.exists() and not rmtree(dest):
        raise OSError(f"não foi possível limpar {dest}")
    dest.mkdir(parents=True)
    base = dest.resolve()
    expected = manifest["files"]
    seen: set[str] = set()
    total = 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"link simbólico no pacote: {info.filename}")
            rel = safe_relpath(info.filename)
            if rel in seen or rel not in expected:
                raise ValueError(f"arquivo inesperado ou duplicado no pacote: {rel}")
            total += info.file_size
            if total > MAX_UNPACKED:
                raise ValueError("pacote descompactado grande demais")
            target = (base / rel).resolve()
            if base not in target.parents:
                raise ValueError(f"caminho fora da instalação: {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            with z.open(info) as src, open(target, "wb") as out:
                for chunk in iter(lambda: src.read(1 << 20), b""):
                    h.update(chunk)
                    out.write(chunk)
            if h.hexdigest() != expected[rel]:
                raise ValueError(f"arquivo corrompido no pacote: {rel}")
            seen.add(rel)
    if seen != set(expected):
        raise ValueError(f"pacote incompleto: faltam {len(set(expected) - seen)} arquivos")


# ── TLS ────────────────────────────────────────────────────────────────────────────────────────────────────────────
_TLS: dict = {"vendor": None, "cafile": None}


def configure_tls(vendor: str | Path | None = None, cafile: str | Path | None = None) -> None:
    """Pasta com cópia do truststore e do cacert.pem (certifi): o processo independente roda com -I, fora do .venv."""
    _TLS.update(vendor=str(vendor) if vendor else None, cafile=str(cafile) if cafile else None)


def _cafile() -> str | None:
    if _TLS["cafile"] and os.path.isfile(_TLS["cafile"]):
        return _TLS["cafile"]
    try:
        import certifi
        return certifi.where()
    except ImportError:
        return None


def ssl_context() -> ssl.SSLContext:
    """Contexto com verificação obrigatória (certificado + nome do host, TLS ≥ 1.2): Windows (truststore) + certifi."""
    vendor = _TLS["vendor"]
    if vendor and os.path.isdir(os.path.join(vendor, "truststore")) and vendor not in sys.path:
        sys.path.insert(0, vendor)
    try:
        import truststore
        ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        kind = "truststore"
    except Exception:  # noqa: BLE001  sem truststore: repositório do Windows + certifi no ssl padrão
        ctx = ssl.create_default_context()
        kind = "ssl"
    ca = _cafile()
    if ca:
        ctx.load_verify_locations(cafile=ca)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.news_search_tls = f"{kind}{' + certifi' if ca else ''}"  # para o log
    return ctx


def explain_error(e: BaseException) -> tuple[str, str]:
    """(causa, como resolver) em linguagem simples, a partir da exceção real."""
    r = getattr(e, "reason", None)
    inner = r if isinstance(r, BaseException) else e
    if isinstance(inner, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e):
        return (f"certificado TLS não verificado ({getattr(inner, 'verify_message', '') or inner})",
                "A conexão segura não pôde ser confirmada. Verifique data e hora do Windows; em rede corporativa com "
                "inspeção de HTTPS, o certificado da empresa precisa estar instalado no Windows. Depois rode reparar.cmd.")
    if isinstance(inner, ssl.SSLError):
        return f"falha na conexão segura ({inner})", "Verifique proxy/antivírus que inspecionam HTTPS e tente de novo."
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 407:
            return "proxy exige autenticação (HTTP 407)", "Configure o proxy do Windows ou fale com o suporte de TI."
        if e.code in (403, 429):
            return f"GitHub recusou temporariamente (HTTP {e.code})", "Limite de acessos: tente de novo mais tarde."
        return f"servidor respondeu HTTP {e.code}", "Tente de novo mais tarde."
    if isinstance(inner, socket.gaierror):
        return "endereço não encontrado (DNS)", "Verifique a conexão com a internet."
    name = type(inner).__name__  # httpx (consulta do aplicativo) sem importar httpx aqui: só biblioteca padrão
    if isinstance(inner, (TimeoutError, socket.timeout)) or name.endswith("Timeout"):
        return "tempo de conexão esgotado", "Verifique a conexão com a internet ou o proxy."
    if name in ("ConnectError", "NetworkError", "RemoteProtocolError", "ReadError"):
        return f"não foi possível conectar ({name})", "Verifique a conexão com a internet e tente de novo."
    if isinstance(inner, ConnectionError):
        return f"conexão interrompida ({type(inner).__name__})", "Verifique a conexão com a internet e tente de novo."
    if isinstance(e, subprocess.CalledProcessError):
        return f"comando falhou (código {e.returncode})", "Veja o registro da atualização."
    return (f"{type(e).__name__}: {e}" if str(e) else type(e).__name__,
            "Veja o registro da atualização; se persistir, rode reparar.cmd.")


# ── HTTP ────────────────────────────────────────────────────────────────────────────────────────────────────────────
class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, test: bool):
        self.test = test

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not (allowed_download(newurl, self.test) or allowed_model(newurl)):
            raise urllib.error.URLError(f"redirecionamento recusado: {urllib.parse.urlsplit(newurl).hostname}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def allowed_model(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    return (u.scheme == "https" and u.hostname == "argos-net.com" and u.port in (None, 443)
            and re.fullmatch(r"/v1/translate-[a-z]{2}_[a-z]{2}-\d+_\d+\.argosmodel", u.path) is not None)


def _open(url: str, test: bool, headers: dict | None = None, timeout: float = 30):
    if not (allowed_download(url, test) or allowed_model(url)):
        raise ValueError(f"endereço de download não oficial: {url}")
    # ProxyHandler padrão: variáveis HTTP(S)_PROXY e proxy configurado no Windows
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl_context()), _Redirects(test))
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    return opener.open(req, timeout=timeout)


def fetch_small(url: str, test: bool, limit: int = 2 * 2**20) -> bytes:
    with _open(url, test, {"Accept": "application/octet-stream"}) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError("arquivo maior que o esperado")
    return data


def download(url: str, dest: Path, size: int, sha256: str, test: bool, on_progress=None) -> None:
    """Download retomável (.part + Range); confere tamanho e SHA-256. Reaproveita arquivo já completo e correto."""
    if dest.exists() and dest.stat().st_size == size and sha256_file(dest) == sha256:
        return
    part = dest.with_name(dest.name + ".part")
    for attempt in range(4):
        have = part.stat().st_size if part.exists() else 0
        if have > size:
            part.unlink()
            have = 0
        try:
            if have < size:
                hdr = {"Accept": "application/octet-stream"}
                if have:
                    hdr["Range"] = f"bytes={have}-"
                with _open(url, test, hdr, timeout=60) as r:
                    if have and r.status != 206:
                        have = 0
                    with open(part, "ab" if have else "wb") as f:
                        while True:
                            chunk = r.read(256 * 1024)
                            if not chunk:
                                break
                            have += len(chunk)
                            if have > size:
                                raise ValueError("download maior que o tamanho assinado")
                            f.write(chunk)
                            if on_progress:
                                on_progress(have, size)
            got = part.stat().st_size
            if got < size:  # conexão encerrada antes do fim sem erro: mantém o .part e retoma com Range
                raise ConnectionError(f"download interrompido em {got} de {size} bytes")
            if sha256_file(part) == sha256:
                os.replace(part, dest)
                return
            part.unlink()
            raise ValueError("pacote com SHA-256 diferente do manifesto assinado")
        except (OSError, urllib.error.URLError, ValueError) as e:
            if attempt == 3 or (isinstance(e, ValueError) and "endereço" in str(e)):
                raise
            time.sleep(2 * (attempt + 1))


# ── ambiente Python e modelos ───────────────────────────────────────────────────────────────────────────────────────
_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*==\s*([^\s;#]+)")
_PROBE = (
    "import json,sys,struct,importlib.metadata as md\n"
    "req=json.loads(sys.argv[1]);bad={}\n"
    "for n,v in req.items():\n"
    "    try: h=md.version(n)\n"
    "    except md.PackageNotFoundError: h=None\n"
    "    if h!=v: bad[n]=h\n"
    "print(json.dumps({'python':list(sys.version_info[:3]),'bits':struct.calcsize('P')*8,'bad':bad}))\n")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def parse_requirements(path: Path) -> dict[str, str]:
    """Dependências fixadas (nome normalizado → versão) de um requirements.txt."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = _REQ.match(line)
        if m:
            out[re.sub(r"[-_.]+", "-", m.group(1)).lower()] = m.group(2)
    return out


def clean_env() -> dict:
    """Ambiente previsível para os processos Python filhos (sem PYTHONPATH/PYTHONHOME herdados)."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP",
                                                                      "VIRTUAL_ENV", "PIP_REQUIRE_VIRTUALENV")}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1")
    return env


def venv_python(venv: Path) -> Path:
    return venv / "Scripts" / "python.exe" if os.name == "nt" else venv / "bin" / "python"


def probe_env(py: Path, req: dict[str, str]) -> dict | None:
    """Python do ambiente responde? Versão, 64 bits e dependências ausentes/divergentes ({nome: versão instalada})."""
    if not py.exists():
        return None
    try:
        r = subprocess.run([str(py), "-I", "-c", _PROBE, json.dumps(req)], capture_output=True, text=True,
                           timeout=180, env=clean_env(), creationflags=NO_WINDOW)
        info = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else None
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None
    if info:
        info["compatible"] = info["bits"] == 64 and PY_MIN <= tuple(info["python"][:2]) <= PY_MAX
    return info


def argos_pairs(settings_yaml: Path) -> list[str]:
    """Pares de tradução de settings.yaml > models.translation_pairs (leitura simples, sem PyYAML)."""
    pairs, inside = [], False
    for line in settings_yaml.read_text(encoding="utf-8").splitlines():
        if re.match(r"^\s+translation_pairs:\s*$", line):
            inside, indent = True, len(line) - len(line.lstrip())
            continue
        if inside:
            if line.strip() and len(line) - len(line.lstrip()) <= indent:
                break
            m = re.match(r"^\s+[a-z]{2}:\s*([a-z]{2}_[a-z]{2}-\d+_\d+)\s*(#.*)?$", line)
            if m:
                pairs.append(m.group(1))
    return pairs


def argos_marker(models: Path, pair: str) -> Path:
    return models / "argos" / pair / f"translate-{pair}" / "model" / "model.bin"


# ── estado em disco ─────────────────────────────────────────────────────────────────────────────────────────────────
def install_argos(models: Path, pair: str, downloads: Path) -> None:
    """Modelo de tradução do índice oficial Argos: download, extração validada em pasta temporária e troca atômica."""
    downloads.mkdir(parents=True, exist_ok=True)
    zp = downloads / f"translate-{pair}.zip"
    try:
        with _open(ARGOS_URL.format(pair=pair), False, timeout=60) as r, open(zp, "wb") as f:
            total = 0
            while chunk := r.read(1 << 20):
                total += len(chunk)
                if total > 600 * 2**20:
                    raise ValueError("modelo maior que o esperado")
                f.write(chunk)
        tmp = models / "argos" / f".tmp-{pair}"
        rmtree(tmp)
        with zipfile.ZipFile(zp) as z:
            for info in z.infolist():
                # entradas de diretório ("pasta/") são legítimas: valida o caminho sem a barra final
                safe_relpath(info.filename[:-1] if info.is_dir() else info.filename)
            z.extractall(tmp)
        if not (tmp / f"translate-{pair}" / "model" / "model.bin").is_file():
            raise ValueError("pacote do modelo em formato inesperado")
        dest = models / "argos" / pair
        rmtree(dest)
        os.replace(tmp, dest)
    finally:
        zp.unlink(missing_ok=True)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    for _ in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # leitor concorrente no Windows
            time.sleep(0.05)
    os.replace(tmp, path)


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def rmtree(path: Path, tries: int = 5) -> bool:
    """Remoção tolerante: no Windows, antivírus/indexador às vezes seguram arquivos por instantes."""
    for i in range(tries):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return True
        time.sleep(1 + i)
    return False


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_lock(lock: Path) -> bool:
    """Trava exclusiva (uma atualização por vez); trava de processo morto é descartada."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                pid = int(lock.read_text().strip() or 0)
            except (OSError, ValueError):
                pid = 0
            if pid_alive(pid) or time.time() - lock.stat().st_mtime < 5:
                return False
            lock.unlink(missing_ok=True)
    return False


# ── processo independente ───────────────────────────────────────────────────────────────────────────────────────────
STEPS = {"manifest": (0, 3), "download": (3, 30), "extract": (30, 35), "deps": (35, 60), "models": (60, 65),
         "drain": (65, 70), "stop": (70, 73), "backup": (73, 80), "apply": (80, 88), "restart": (88, 99)}
LABELS = {"manifest": "Verificando a autenticidade da atualização", "download": "Baixando o pacote oficial",
          "extract": "Validando e preparando os arquivos", "deps": "Preparando as dependências",
          "models": "Conferindo os modelos de IA locais",
          "drain": "Aguardando pesquisas em andamento", "stop": "Encerrando o motor",
          "backup": "Fazendo backup da instalação e do banco", "apply": "Aplicando a atualização",
          "restart": "Reiniciando e validando o sistema", "rollback": "Restaurando a versão anterior"}


class StepError(Exception):
    """Falha com etapa, componente, causa e orientação (vai para progress.json e para o registro)."""

    def __init__(self, step: str, component: str, cause: str, hint: str = ""):
        super().__init__(f"{component}: {cause}")
        self.step, self.component, self.cause, self.hint = step, component, cause, hint


class Progress:
    def __init__(self, path: Path, base: dict, echo: bool = False, steps: dict | None = None,
                 labels: dict | None = None):
        self.path, self.echo = path, echo
        self.steps, self.labels = steps or STEPS, labels or LABELS
        self.listeners: list = []  # janela de progresso do executável
        self.log_path = path.with_name("update.log")
        self.state = {**base, "state": "running", "percent": 0, "step": "manifest", "label": self.labels["manifest"],
                      "component": "", "detail": "", "error": None, "cause": None, "hint": None,
                      "failed_step": None, "log_file": str(self.log_path), "started": time.time(), "log": []}
        self.last_poll = 0.0
        try:  # registro persistente (o anterior fica como update.log.1)
            if self.log_path.exists() and self.log_path.stat().st_size > 512 * 1024:
                os.replace(self.log_path, self.log_path.with_name("update.log.1"))
        except OSError:
            pass
        self.save()

    def write_log(self, msg: str):
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        if self.echo:
            try:
                print(line, flush=True)
            except (OSError, ValueError):  # console fechado: o registro em arquivo continua
                self.echo = False
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass

    def save(self):
        self.state["updated"] = time.time()
        write_json(self.path, self.state)
        for fn in self.listeners:
            fn(dict(self.state))

    def step(self, name: str, frac: float = 0.0, detail: str = "", component: str | None = None):
        a, b = self.steps.get(name, (self.state["percent"], self.state["percent"]))
        pct = round(a + (b - a) * max(0.0, min(1.0, frac)), 1)
        if name != self.state["step"] or not self.state["log"]:
            self.state["log"].append(f"{time.strftime('%H:%M:%S')} {self.labels.get(name, name)}")
            self.write_log(f"[{name}] {self.labels.get(name, name)}")
        if component is not None:
            self.state["component"] = component
        if detail and detail != self.state.get("detail") and (frac in (0.0, 1.0) or component is not None):
            self.write_log(f"[{name}] {self.state['component'] + ': ' if self.state['component'] else ''}{detail}")
        self.state.update(step=name, label=self.labels.get(name, name), detail=detail,
                          percent=max(pct, self.state["percent"]) if name != "rollback" else self.state["percent"])
        self.save()

    def finish(self, state: str, error: str | None = None, detail: str = "", failure: StepError | None = None):
        if failure:
            self.state.update(failed_step=failure.step, component=failure.component, cause=failure.cause,
                              hint=failure.hint)
        self.state.update(state=state, error=error, detail=detail, finished=time.time(),
                          percent=100 if state == "success" else self.state["percent"],
                          label={"success": "Atualização concluída", "failed": "A atualização não foi aplicada",
                                 "rolled_back": "Atualização desfeita: versão anterior restaurada"}[state])
        self.state["log"].append(f"{time.strftime('%H:%M:%S')} {self.state['label']}" + (f": {error}" if error else ""))
        self.write_log(f"[fim] {self.state['label']}" + (f": {error}" if error else "") + (f" | {detail}" if detail else ""))
        if failure and failure.hint:
            self.write_log(f"[fim] como resolver: {failure.hint}")
        self.save()


_PAGE = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>News Search — atualizando</title>
<style>body{margin:0;background:#f8f5ee;color:#141414;font-family:Montserrat,Arial,sans-serif}
main{max-width:520px;margin:18vh auto;padding:28px;border:1px solid #141414;background:#fff}
h1{font-family:'Playfair Display',Georgia,serif;font-size:28px;margin:0 0 14px}
.bar{height:10px;border:1px solid #141414}.bar i{display:block;height:100%;background:#141414;width:0}
p{font-size:13px}</style><main><h1>Atualizando o News Search</h1><div class="bar"><i id="b"></i></div>
<p id="t">Aguarde…</p></main><script>
async function tick(){try{const s=await (await fetch('/api/update/progress',{cache:'no-store'})).json();
document.getElementById('b').style.width=s.percent+'%';document.getElementById('t').textContent=
s.percent+'% · '+s.label+(s.error?' — '+s.error:'');if(s.state!=='running'){setTimeout(()=>location.replace('/'),1500);return}}
catch(e){}setTimeout(tick,800)}tick()</script></html>"""


class _StatusServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True


def _status_handler(prog: Progress):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body: bytes, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/update/progress":
                prog.last_poll = time.time()
                self._send(200, json.dumps(prog.state, ensure_ascii=False).encode(), "application/json")
            elif path == "/api/health":
                self._send(200, b'{"ok": true, "updating": true}', "application/json")
            elif path.startswith("/api/"):
                self._send(503, "Atualização em andamento.".encode(), "text/plain; charset=utf-8")
            else:
                self._send(200, _PAGE.encode(), "text/html; charset=utf-8")
    return H


class Updater:
    def __init__(self, job: dict, echo: bool = False):
        self.job = job
        self.root = Path(job["root"]).resolve()
        self.backend = self.root / "backend"
        self.data = self.backend / "data"
        self.work = self.data / "update"
        self.port = int(job["port"])
        self.base = f"http://127.0.0.1:{self.port}"
        self.cfg = settings()
        self.local = bool(job.get("local"))  # reparo: pacote já baixado por reparar.ps1, motor já parado
        self.current = read_version(self.root)
        self.prog = Progress(self.work / "progress.json", {"from": self.current, "to": job["release"]["version"],
                                                           "notes": job["release"].get("notes", "")[:4000],
                                                           "mode": "repair" if self.local else "update"}, echo)
        self.server = None
        self.backup: Path | None = None
        self.record: dict = {"replaced": [], "created": [], "venv_swapped": False, "db": None}
        self.stopped = False
        self.base_python = Path(sys.executable)
        self.prog.write_log(f"[início] {self.prog.state['mode']} {self.current} → {job['release']['version']} | "
                            f"instalação: {self.root} | Python base: {sys.executable} "
                            f"({'.'.join(map(str, sys.version_info[:3]))}) | TLS: {ssl_context().news_search_tls}")

    # utilitários
    def _api(self, method: str, path: str, timeout: float = 10) -> dict:
        req = urllib.request.Request(self.base + path, method=method, data=b"" if method == "POST" else None,
                                     headers={"X-Update-Token": self.job["token"], "X-News-Search": "1"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")

    def _health(self, timeout=2) -> dict | None:
        try:
            with urllib.request.urlopen(self.base + "/api/health", timeout=timeout) as r:
                return json.loads(r.read())
        except (OSError, ValueError):
            return None

    def _port_free(self) -> bool:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", self.port))
                return True
            except OSError:
                return False

    def _serve_status(self):
        for _ in range(100):
            try:
                self.server = _StatusServer(("127.0.0.1", self.port), _status_handler(self.prog))
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
                return
            except OSError:
                time.sleep(0.3)

    def _stop_status(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def _start_backend(self) -> subprocess.Popen:
        py = venv_python(self.backend / ".venv")
        self.data.mkdir(parents=True, exist_ok=True)
        out = open(self.data / "server.log", "ab")
        err = open(self.data / "server-erros.log", "ab")
        p = subprocess.Popen([str(py), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
                             cwd=self.backend, stdout=out, stderr=err, stdin=subprocess.DEVNULL, env=clean_env(),
                             creationflags=NO_WINDOW)
        (self.data / "server.pid").write_text(str(p.pid), encoding="ascii")
        return p

    def _wait_backend(self, p: subprocess.Popen, version: str, limit: float = 180) -> bool:
        t0 = time.time()
        while time.time() - t0 < limit:
            if p.poll() is not None:
                self.prog.write_log(f"[restart] o motor encerrou com código {p.returncode} (ver server-erros.log)")
                return False
            h = self._health()
            if h and h.get("version") == version and not h.get("updating"):
                try:
                    with urllib.request.urlopen(self.base + "/api/catalog", timeout=10) as r:
                        cat = json.loads(r.read())
                    return r.status == 200 and bool(cat.get("sources"))
                except (OSError, ValueError) as e:
                    self.prog.write_log(f"[restart] /api/catalog falhou: {e}")
                    return False
            time.sleep(0.5)
        self.prog.write_log(f"[restart] versão {version} não respondeu em {limit:.0f} s")
        return False

    def _kill(self, p: subprocess.Popen):
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                p.kill()

    def _run(self, step: str, component: str, cmd: list, cwd: Path | None = None, timeout: float = 3600) -> str:
        """Executa um comando, guarda a saída no registro e converte falha em StepError."""
        self.prog.write_log(f"[{step}] {component}: $ {' '.join(map(str, cmd))}")
        try:
            r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout, env=clean_env(), creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise StepError(step, component, f"{type(e).__name__}: {e}", "Veja o registro da atualização.") from e
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        for line in out.splitlines()[-40:]:
            self.prog.write_log(f"[{step}]   {line}")
        if r.returncode:
            last = next((ln for ln in reversed(out.splitlines()) if ln.strip()), "")
            cause = f"código {r.returncode}: {last[-300:]}"
            hint = "Verifique a conexão com a internet (e o proxy, se houver) e tente de novo; ou rode reparar.cmd."
            if "CERTIFICATE_VERIFY_FAILED" in out or "SSLError" in out:
                hint = explain_error(ssl.SSLCertVerificationError())[1]
            raise StepError(step, component, cause, hint)
        return out

    # etapas
    def run(self):
        stage = "manifest"
        try:
            m = self.step_manifest()
            stage = "download"
            pkg = self.step_download(m)
            stage = "extract"
            staging = self.work / "staging"
            self.prog.step("extract", 0.2, "Conferindo assinatura e SHA-256 de cada arquivo", "pacote")
            extract_verified(pkg, staging, m)
            self.prog.step("extract", 1.0, f"{len(m['files'])} arquivos conferidos")
            stage = "deps"
            new_venv = self.step_deps(staging)
            stage = "models"
            self.step_models(staging, new_venv)
            stage = "drain"
            self.step_drain()
            stage = "stop"
            self.step_stop()
        except Exception as e:  # nada foi alterado na instalação
            self._abort(self._failure(stage, e))
            return
        try:
            stage = "backup"
            self.step_backup(m, staging, new_venv)
            stage = "apply"
            self.step_apply(m, staging, new_venv)
            stage = "restart"
            self.prog.step("restart", 0.1, "Iniciando a nova versão", "motor")
            self._stop_status()
            p = self._start_backend()
            if not self._wait_backend(p, m["version"]):
                self._kill(p)
                raise StepError("restart", "motor", "a nova versão não respondeu corretamente ao ser iniciada",
                                "A versão anterior foi restaurada. Veja backend/data/server-erros.log.")
        except Exception as e:
            self._rollback(self._failure(stage, e))
            return
        self.prog.finish("success", detail=f"Versão {m['version']} instalada.")
        self._cleanup(success=True)
        self._reopen()

    def _failure(self, stage: str, e: BaseException) -> StepError:
        self.prog.write_log(f"[{stage}] ERRO {type(e).__name__}: {e}\n" + traceback.format_exc().rstrip())
        if isinstance(e, StepError):
            return e
        cause, hint = explain_error(e)
        return StepError(stage, self.prog.state.get("component") or stage, cause, hint)

    def _fetch(self, kind: str, limit: int) -> bytes:
        src = self.job["release"]["assets"][kind]
        if self.local:
            return Path(src).read_bytes()[: limit + 1]
        try:
            return fetch_small(src, self.cfg["test"], limit)
        except Exception as e:
            cause, hint = explain_error(e)
            host = urllib.parse.urlsplit(src).hostname
            raise StepError("manifest", f"{kind} ({host})", cause, hint) from e

    def step_manifest(self) -> dict:
        self.prog.step("manifest", 0.1, "Baixando manifesto e assinatura", "manifesto")
        rel = self.job["release"]
        raw = self._fetch("manifest", 2 * 2**20)
        sig = self._fetch("signature", 4096)
        m = verify_manifest(raw, sig, self.cfg["pubkey"])
        if m["version"] != rel["version"]:
            raise ValueError("manifesto não corresponde ao release")
        same = m["version"] == self.current and self.job.get("allow_same")
        if not (is_newer(m["version"], self.current) or same):
            raise ValueError(f"versão {m['version']} não é mais nova que a instalada ({self.current}): downgrade recusado")
        self.work.mkdir(parents=True, exist_ok=True)
        (self.work / "manifest.json").write_bytes(raw)
        self.prog.step("manifest", 1.0, "Manifesto assinado conferido (Ed25519)")
        return m

    def step_download(self, m: dict) -> Path:
        size, sha = m["package"]["size"], m["package"]["sha256"]
        if self.local:
            pkg = Path(self.job["release"]["assets"]["package"])
            self.prog.step("download", 0.5, "Conferindo o pacote baixado pelo reparo", "pacote")
            if not pkg.is_file() or pkg.stat().st_size != size or sha256_file(pkg) != sha:
                raise StepError("download", "pacote", "pacote local diferente do manifesto assinado",
                                "Rode reparar.cmd de novo para baixar o pacote outra vez.")
            self.prog.step("download", 1.0, "SHA-256 conferido")
            return pkg
        dl = self.work / "downloads"
        dl.mkdir(parents=True, exist_ok=True)
        for old in dl.iterdir():  # pacotes de outras versões
            if not old.name.startswith(m["package"]["name"]):
                old.unlink(missing_ok=True)
        dest = dl / m["package"]["name"]
        last = [0.0]

        def cb(have, total):
            if time.time() - last[0] > 0.4 or have == total:
                last[0] = time.time()
                self.prog.step("download", have / total, f"{have / 2**20:.1f} de {total / 2**20:.1f} MB")
        part = dest.with_name(dest.name + ".part")
        self.prog.step("download", part.stat().st_size / size if part.exists() else 0,
                       "Retomando download interrompido" if part.exists() else "Iniciando download", "pacote")
        url = self.job["release"]["assets"]["package"]
        try:
            download(url, dest, size, sha, self.cfg["test"], cb)
        except Exception as e:
            cause, hint = explain_error(e)
            raise StepError("download", f"pacote ({urllib.parse.urlsplit(url).hostname})", cause, hint) from e
        self.prog.step("download", 1.0, "SHA-256 conferido")
        return dest

    def step_deps(self, staging: Path) -> Path | None:
        """Ambiente da nova versão, preparado e validado ANTES de tocar na instalação. Reaproveita o atual quando
        atende; senão copia o atual e instala só o que é novo/ausente/incompatível; ambiente quebrado ⇒ recria."""
        new_req = staging / "backend" / "requirements.txt"
        req = parse_requirements(new_req)
        cur = self.backend / ".venv"
        self.prog.step("deps", 0.05, f"Conferindo o ambiente Python atual ({len(req)} dependências)", "ambiente Python")
        info = probe_env(venv_python(cur), req)
        if info and info["compatible"] and not info["bad"]:
            self._smoke(venv_python(cur), staging)
            self.prog.step("deps", 1.0, "Ambiente atual já atende à nova versão; nada a instalar", "ambiente Python")
            return None
        venv = self.backend / ".venv.new"
        if venv.exists() and not rmtree(venv):
            raise StepError("deps", "ambiente Python", f"não foi possível limpar {venv}", "Feche programas que usem a "
                            "pasta do News Search e tente de novo.")
        if info and info["compatible"]:
            bad = ", ".join(f"{n} {v or 'ausente'}→{req[n]}" for n, v in sorted(info["bad"].items()))
            self.prog.step("deps", 0.1, f"Necessário: {bad}", "ambiente Python")
            self.prog.step("deps", 0.15, "Copiando o ambiente atual para preparar a nova versão", "ambiente Python")
            try:
                shutil.copytree(cur, venv, symlinks=True)
            except OSError as e:
                raise StepError("deps", "ambiente Python", f"cópia do ambiente falhou: {e}",
                                "Verifique o espaço livre em disco.") from e
        else:
            why = "não responde" if not info else f"Python {'.'.join(map(str, info['python']))} incompatível"
            pyb = probe_env(self.base_python, {})
            if not pyb or not pyb["compatible"]:
                raise StepError("deps", "Python base", f"{self.base_python} indisponível ou incompatível",
                                "Rode instalar.cmd (ou reparar.cmd) para instalar o Python compatível.")
            self.prog.step("deps", 0.15, f"Ambiente atual {why}: criando um novo", "ambiente Python")
            self._run("deps", "ambiente Python", [self.base_python, "-m", "venv", venv], timeout=600)
        py = venv_python(venv)
        try:
            self.prog.step("deps", 0.3, "Instalando dependências novas ou ausentes (pode levar alguns minutos)",
                           "pip")
            self._run("deps", "pip", [py, "-m", "pip", "install", "--no-input", "--disable-pip-version-check",
                                      "--progress-bar", "off", "-r", new_req])
            self.prog.step("deps", 0.85, "Validando o novo ambiente", "ambiente Python")
            after = probe_env(py, req)
            if not after or not after["compatible"] or after["bad"]:
                raise StepError("deps", "ambiente Python", "dependências continuam ausentes após a instalação: "
                                + ", ".join(sorted((after or {}).get("bad", {}) or ["Python não responde"])),
                                "Rode reparar.cmd.")
            self._run("deps", "pip check", [py, "-m", "pip", "check"], timeout=300)
            self._smoke(py, staging)
        except Exception:
            rmtree(venv)
            raise
        self.prog.step("deps", 1.0, "Dependências prontas e validadas", "ambiente Python")
        return venv

    def _smoke(self, py: Path, staging: Path):
        """A nova versão importa com o ambiente escolhido (sem iniciar o servidor)."""
        self.prog.step("deps", 0.9, "Testando a nova versão com o ambiente escolhido", "nova versão")
        self._run("deps", "nova versão", [py, "-I", "-c", "import sys; sys.path.insert(0, '.'); import app.main"],
                  cwd=staging / "backend", timeout=600)

    def step_models(self, staging: Path, new_venv: Path | None):
        """Modelos de IA locais (área protegida): instala só os ausentes, antes de parar o motor."""
        models = self.backend / "models"
        pairs = argos_pairs(staging / "backend" / "config" / "settings.yaml")
        missing = [p for p in pairs if not argos_marker(models, p).is_file()]
        self.prog.step("models", 0.05, f"Tradução: {len(pairs) - len(missing)}/{len(pairs)} presentes", "modelos")
        for i, pair in enumerate(missing):
            comp = f"modelo de tradução {pair}"
            self.prog.step("models", 0.1 + 0.6 * i / len(missing), "Baixando (índice oficial Argos)", comp)
            try:
                install_argos(models, pair, self.work / "downloads")
            except Exception as e:
                cause, hint = explain_error(e)
                raise StepError("models", comp, cause, hint) from e
        if not any((models / "fastembed").rglob("*.onnx")):
            py = venv_python(new_venv or self.backend / ".venv")
            self.prog.step("models", 0.8, "Baixando o modelo de classificação (~240 MB)", "modelo de classificação")
            self._run("models", "modelo de classificação", [py, "-W", "ignore", "-c",
                      "from app.engine.nlp import Embedder; Embedder.get().embed(['teste'])"], cwd=self.backend)
        self.prog.step("models", 1.0, "Modelos presentes", "modelos")

    def step_drain(self):
        if self.local:
            if self._port_free():
                self.prog.step("drain", 1.0, "Motor parado pelo reparo")
                return
            raise StepError("drain", "motor", f"a porta {self.port} está em uso",
                            "Feche o News Search com parar.cmd e rode reparar.cmd de novo.")
        t0 = time.time()
        while True:
            try:
                running = int(self._api("POST", "/api/update/drain").get("running", 0))
            except (OSError, ValueError) as e:
                if self._health() is None:
                    return  # motor já parado
                raise RuntimeError(f"o motor não aceitou a pausa: {e}") from e
            if running == 0:
                self.prog.step("drain", 1.0)
                return
            if time.time() - t0 > 20 * 60:
                raise RuntimeError("pesquisas em andamento não terminaram em 20 minutos")
            self.prog.step("drain", min(0.9, (time.time() - t0) / 600), f"{running} pesquisa(s) em andamento", "motor")
            time.sleep(2)

    def step_stop(self):
        if self.local:
            self.prog.step("stop", 1.0, "Motor já parado")
            return
        self.prog.step("stop", 0.2, "", "motor")
        try:
            self._api("POST", "/api/update/shutdown")
        except (OSError, ValueError):
            pass
        t0 = time.time()
        pid = int(self.job.get("pid", 0))
        while (pid_alive(pid) or not self._port_free()) and time.time() - t0 < 60:
            time.sleep(0.3)
        if pid_alive(pid):
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW)
            time.sleep(2)
        if not self._port_free():
            raise StepError("stop", "motor", "o motor não encerrou", "Feche o News Search com parar.cmd e tente de novo.")
        self.stopped = True
        self._serve_status()
        self.prog.step("stop", 1.0)
    def step_backup(self, m: dict, staging: Path, new_venv: Path | None):
        self.prog.step("backup", 0.1, "Copiando os arquivos que serão substituídos", "arquivos")
        self.backup = self.work / "backups" / f"{self.current}-{time.strftime('%Y%m%d-%H%M%S')}"
        files = self.backup / "files"
        files.mkdir(parents=True)
        old = read_json(self.root / INSTALLED_MANIFEST) or {}
        targets = set(m["files"]) | ({p for p in old.get("files", {}) if p not in m["files"]})
        for rel in sorted(targets):
            src = self.root / rel
            if src.is_file():
                (files / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, files / rel)
        for extra in (INSTALLED_MANIFEST,):
            if (self.root / extra).exists():
                shutil.copy2(self.root / extra, files / extra)
        self.prog.step("backup", 0.6, "Copiando o banco de dados (SQLite)", "banco de dados")
        db = Path(self.job["db"])
        if db.exists():
            src = sqlite3.connect(db)
            dst = sqlite3.connect(self.backup / "db.sqlite3")
            with dst:
                src.backup(dst)
            src.close()
            dst.close()
            self.record["db"] = str(self.backup / "db.sqlite3")
        write_json(self.backup / "record.json", self.record)
        self.prog.step("backup", 1.0, f"Backup em {self.backup}")

    def step_apply(self, m: dict, staging: Path, new_venv: Path | None):
        rec = self.record
        if new_venv:
            self.prog.step("apply", 0.05, "Trocando o ambiente Python", "ambiente Python")
            cur = self.backend / ".venv"
            for i in range(60):  # o executável do motor pode demorar a liberar o arquivo
                try:
                    if cur.exists():
                        os.replace(cur, self.backup / "venv")
                    rec["venv_swapped"] = True
                    write_json(self.backup / "record.json", rec)
                    os.replace(new_venv, cur)
                    break
                except PermissionError:
                    if i == 59:
                        raise
                    time.sleep(1)
        old = read_json(self.root / INSTALLED_MANIFEST) or {}
        old_files = old.get("files", {})
        notes = []
        names = sorted(m["files"])
        for n, rel in enumerate(names):
            dst = self.root / rel
            new_hash = m["files"][rel]
            if dst.is_file():
                cur_hash = sha256_file(dst)
                if cur_hash == new_hash:
                    continue
                if rel.startswith(PRESERVE_IF_EDITED) and rel in old_files and cur_hash != old_files[rel]:
                    if old_files[rel] == new_hash:
                        notes.append(f"mantida a configuração editada: {rel}")
                        continue
                    shutil.copy2(dst, dst.with_name(dst.name + f".editado-{self.current}"))
                    notes.append(f"configuração editada substituída (cópia em {rel}.editado-{self.current})")
                rec["replaced"].append(rel)
            else:
                rec["created"].append(rel)
            write_json(self.backup / "record.json", rec)
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".upd-tmp")
            shutil.copy2(staging / rel, tmp)
            os.replace(tmp, dst)
            if n % 25 == 0:
                self.prog.step("apply", 0.1 + 0.8 * n / len(names), rel)
        for rel in old_files:
            if rel not in m["files"] and (self.root / rel).is_file():
                rec.setdefault("deleted", []).append(rel)
                write_json(self.backup / "record.json", rec)
                (self.root / rel).unlink()
        (self.root / INSTALLED_MANIFEST).write_bytes((self.work / "manifest.json").read_bytes())
        self.prog.state["notes_local"] = notes
        self.prog.step("apply", 1.0, f"{len(rec['replaced'])} substituídos, {len(rec['created'])} novos, "
                                     f"{len(rec.get('deleted', []))} removidos", "arquivos")

    # falhas
    def _abort(self, f: StepError):
        err = f"{LABELS.get(f.step, f.step)} — {f.component}: {f.cause}"
        try:
            if not self.stopped and self._health():
                self._api("POST", "/api/update/undrain")
        except (OSError, ValueError):
            pass
        rmtree(self.backend / ".venv.new")
        if self.stopped:  # parou o motor mas não alterou nada: religa a versão atual
            self._stop_status()
            p = self._start_backend()
            self._wait_backend(p, self.current, 120)
        self.prog.finish("failed", err, "Nada foi alterado na instalação.", f)
        self._cleanup(success=False)
        if self.stopped:
            self._reopen()

    def _rollback(self, f: StepError):
        err = f"{LABELS.get(f.step, f.step)} — {f.component}: {f.cause}"
        self.prog.step("rollback", 0, "Restaurando arquivos, ambiente e banco", "backup")
        if not self.server:
            self._serve_status()
        problems = []
        rec, b = self.record, self.backup
        try:
            if b:
                for rel in rec.get("replaced", []) + rec.get("deleted", []):
                    src = b / "files" / rel
                    if src.exists():
                        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, self.root / rel)
                for rel in rec.get("created", []):
                    (self.root / rel).unlink(missing_ok=True)
                saved = b / "files" / INSTALLED_MANIFEST
                if saved.exists():
                    shutil.copy2(saved, self.root / INSTALLED_MANIFEST)
                else:
                    (self.root / INSTALLED_MANIFEST).unlink(missing_ok=True)
                if rec.get("venv_swapped") and (b / "venv").exists():
                    cur = self.backend / ".venv"
                    for i in range(30):
                        try:
                            if cur.exists():
                                os.replace(cur, b / "venv-falhou")
                            os.replace(b / "venv", cur)
                            break
                        except PermissionError:
                            time.sleep(1)
                    rmtree(b / "venv-falhou")
                if rec.get("db"):
                    db = Path(self.job["db"])
                    for suf in ("-wal", "-shm"):
                        Path(str(db) + suf).unlink(missing_ok=True)
                    shutil.copy2(rec["db"], db)
        except Exception as e:  # noqa: BLE001
            problems.append(f"restauração incompleta: {e}")
        self._stop_status()
        p = self._start_backend()
        if not self._wait_backend(p, self.current, 180):
            problems.append("a versão anterior não reiniciou; use o atalho para abrir novamente")
        self.prog.finish("rolled_back", err + (" | " + "; ".join(problems) if problems else ""),
                         f"Versão {self.current} restaurada. Backup em {b}" if b else "", f)
        self._cleanup(success=False)
        self._reopen()

    def _cleanup(self, success: bool):
        rmtree(self.work / "staging")
        if success:
            if self.backup and (self.backup / "venv").exists():
                rmtree(self.backup / "venv")
            for f in (self.work / "downloads").glob("*"):
                f.unlink(missing_ok=True)
        backups = sorted((self.work / "backups").glob("*"), key=lambda p: p.stat().st_mtime) \
            if (self.work / "backups").exists() else []
        for old in backups[:-2]:  # guarda os dois backups mais recentes
            rmtree(old)

    def _reopen(self):
        """Se nenhuma página acompanhou o fim da atualização, reabre o sistema no navegador."""
        time.sleep(6)
        if time.time() - self.prog.last_poll > 20 and self.prog.state["state"] in ("success", "rolled_back"):
            seen = read_json(self.work / "progress.json") or {}
            if not seen.get("seen") and os.name == "nt" and not self.cfg["test"] and not self.local:
                os.startfile(self.base + "/")  # noqa: S606




def diagnose(root: Path) -> int:
    """Verificação somente leitura usada por instalar.ps1/reparar.ps1: Python, ambiente, dependências, modelos e TLS."""
    backend = root / "backend"
    ok = True

    def line(good: bool, what: str, info: str):
        nonlocal ok
        ok &= good
        print(f"{'OK ' if good else 'ERRO'} {what}: {info}", flush=True)
    req = parse_requirements(backend / "requirements.txt")
    info = probe_env(venv_python(backend / ".venv"), req)
    if not info:
        line(False, "ambiente Python", "backend/.venv ausente ou não responde")
    else:
        line(info["compatible"], "Python", ".".join(map(str, info["python"])) + f" ({info['bits']} bits)")
        line(not info["bad"], "dependências", "todas instaladas" if not info["bad"] else ", ".join(
            f"{n} {v or 'ausente'} (requer {req[n]})" for n, v in sorted(info["bad"].items())))
    models = backend / "models"
    miss = [p for p in argos_pairs(backend / "config" / "settings.yaml") if not argos_marker(models, p).is_file()]
    line(not miss, "modelos de tradução", "presentes" if not miss else "ausentes: " + ", ".join(miss))
    line(any((models / "fastembed").rglob("*.onnx")), "modelo de classificação", str(models / "fastembed"))
    ctx = ssl_context()
    for host in ("api.github.com", "github.com", "release-assets.githubusercontent.com"):
        try:
            with socket.create_connection((host, 443), timeout=15) as s, ctx.wrap_socket(s, server_hostname=host):
                line(True, f"TLS {host}", f"certificado verificado ({ctx.news_search_tls})")
        except Exception as e:  # noqa: BLE001
            cause, hint = explain_error(e)
            line(False, f"TLS {host}", f"{cause}. {hint}")
    return 0 if ok else 1


def _repair_job(a: list[str]) -> dict:
    import argparse
    ap = argparse.ArgumentParser(prog="updater.py --repair")
    for k in ("--root", "--package", "--manifest", "--signature"):
        ap.add_argument(k, required=True)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--allow-same", action="store_true")
    o = ap.parse_args(a)
    root = Path(o.root).resolve()
    raw = Path(o.manifest).read_bytes()
    m = verify_manifest(raw, Path(o.signature).read_bytes(), settings()["pubkey"])
    db = root / "backend" / "data" / "cache.sqlite3"
    return {"root": str(root), "port": o.port, "token": "", "pid": 0, "db": str(db), "local": True,
            "allow_same": o.allow_same,
            "release": {"version": m["version"], "notes": "",
                        "assets": {"package": o.package, "manifest": o.manifest, "signature": o.signature}}}


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # -I ignora PYTHONIOENCODING; saída redirecionada seria cp1252
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    here = Path(__file__).resolve().parent
    vendor = here / "vendor"
    if vendor.is_dir():
        configure_tls(vendor, vendor / "cacert.pem")
    if argv[:1] == ["--diagnose"] and len(argv) == 2:
        return diagnose(Path(argv[1]).resolve())
    if argv[:1] == ["--repair"]:
        job, echo = _repair_job(argv[1:]), True
    elif len(argv) == 2 and argv[0] == "--run":
        job_path = Path(argv[1])
        job = json.loads(job_path.read_text(encoding="utf-8"))
        job_path.unlink(missing_ok=True)  # contém o token de uso único
        echo = False
    else:
        print("uso: updater.py --run job.json | --repair --root R --package Z --manifest M --signature S [--port N]"
              " | --diagnose R")
        return 2
    if job.get("tls"):
        configure_tls(job["tls"].get("vendor"), job["tls"].get("cafile"))
    work = Path(job["root"]) / "backend" / "data" / "update"
    lock = work / "update.lock"
    if job.get("local") and not acquire_lock(lock):
        print("Já existe uma atualização em andamento.")
        return 1
    up = None
    try:
        lock.write_text(str(os.getpid()))
        up = Updater(job, echo)
        up.run()
        return 0 if up.prog.state["state"] == "success" else 1
    except Exception as e:  # noqa: BLE001  falha inesperada: registra e informa, nunca some em silêncio
        cause, hint = explain_error(e)
        msg = f"{type(e).__name__}: {e}"
        with open(work / "update.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [erro inesperado] {msg}\n{traceback.format_exc()}")
        prog = read_json(work / "progress.json") or {}
        if not up or prog.get("state") == "running":
            prog.update(state="failed", error=f"falha inesperada: {cause}", cause=cause, hint=hint,
                        label="A atualização não foi aplicada", log_file=str(work / "update.log"),
                        finished=time.time())
            write_json(work / "progress.json", prog)
        print(msg)
        return 1
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
