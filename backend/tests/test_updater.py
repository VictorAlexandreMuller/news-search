"""Testes essenciais do atualizador (somente biblioteca padrão): python -m unittest discover -s tests"""
import base64
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import updater as U  # noqa: E402

SEED = bytes(range(32))
PUB = U.ed25519_public(SEED)


def make_release(files: dict, version="9.9.9"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n, b in files.items():
            z.writestr(n, b)
    pkg = buf.getvalue()
    m = {"format": 1, "name": U.PACKAGE_NAME, "repo": U.REPO, "version": version, "tag": f"v{version}",
         "package": {"name": f"{U.PACKAGE_NAME}-{version}.zip", "size": len(pkg), "sha256": hashlib.sha256(pkg).hexdigest()},
         "files": {n: hashlib.sha256(b).hexdigest() for n, b in files.items()}}
    raw = json.dumps(m).encode()
    return pkg, raw, base64.b64encode(U.ed25519_sign(SEED, raw))


class T(unittest.TestCase):
    def test_rfc8032_vector(self):
        seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        self.assertEqual(U.ed25519_public(seed).hex(), "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = U.ed25519_sign(seed, b"")
        self.assertTrue(sig.hex().startswith("e5564300c360ac729086e2cc806e828a"))
        self.assertTrue(U.ed25519_verify(U.ed25519_public(seed), b"", sig))
        self.assertFalse(U.ed25519_verify(U.ed25519_public(seed), b"x", sig))

    def test_versions(self):
        self.assertTrue(U.is_newer("1.10.0", "1.9.9"))
        self.assertFalse(U.is_newer("1.0.0", "1.0.0"))
        self.assertFalse(U.is_newer("0.9.0", "1.0.0"))
        for bad in ("1.0", "1.0.0-rc1", "01.0.0", "1.0.0.0", ""):
            self.assertIsNone(U.parse_version(bad))

    def test_release_info_ignores_prerelease_and_draft(self):
        assets = [{"name": n, "browser_download_url": "https://github.com/x"} for n in
                  (f"{U.PACKAGE_NAME}-1.2.3.zip", "manifest.json", "manifest.json.sig")]
        base = {"tag_name": "v1.2.3", "assets": assets}
        self.assertEqual(U.release_info(base)["version"], "1.2.3")
        self.assertIsNone(U.release_info({**base, "prerelease": True}))
        self.assertIsNone(U.release_info({**base, "draft": True}))
        self.assertIsNone(U.release_info({**base, "tag_name": "v1.2.3-beta"}))
        self.assertIsNone(U.release_info({**base, "assets": assets[:2]}))

    def test_download_hosts(self):
        self.assertTrue(U.allowed_download(f"https://github.com/{U.REPO}/releases/download/v1.0.0/a.zip"))
        self.assertTrue(U.allowed_download("https://release-assets.githubusercontent.com/x"))
        self.assertFalse(U.allowed_download("https://github.com/outro/repo/releases/download/v1/a.zip"))
        self.assertFalse(U.allowed_download("http://github.com/" + U.REPO + "/releases/download/v1/a.zip"))
        self.assertFalse(U.allowed_download("https://evil.com/githubusercontent.com"))
        self.assertFalse(U.allowed_download("http://127.0.0.1:9/x"))

    def test_download_resumes_after_dropped_connection(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        data = bytes(range(256)) * 4096  # 1 MiB
        seen = []

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                rng = self.headers.get("Range", "")
                start = int(rng[6:].split("-")[0]) if rng.startswith("bytes=") else 0
                seen.append(start)
                body = data[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                if start:
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                self.end_headers()
                if len(seen) == 1:  # 1ª conexão cai no meio, sem erro HTTP
                    self.wfile.write(body[:300_000])
                    self.close_connection = True
                    return
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old = U.time.sleep
        U.time.sleep = lambda s: None
        try:
            with tempfile.TemporaryDirectory() as d:
                dest = Path(d) / "p.zip"
                U.download(f"http://127.0.0.1:{srv.server_address[1]}/p.zip", dest, len(data),
                           hashlib.sha256(data).hexdigest(), True)
                self.assertEqual(dest.read_bytes(), data)
        finally:
            U.time.sleep = old
            srv.shutdown()
        self.assertEqual(seen[0], 0)
        self.assertGreater(seen[1], 0, "a 2ª tentativa deve retomar com Range, sem baixar de novo")

    def test_manifest_signature_and_tamper(self):
        _, raw, sig = make_release({"VERSION": b"9.9.9\n"})
        self.assertEqual(U.verify_manifest(raw, sig, PUB)["version"], "9.9.9")
        with self.assertRaises(ValueError):
            U.verify_manifest(raw.replace(b"9.9.9", b"9.9.8"), sig, PUB)
        with self.assertRaises(ValueError):
            U.verify_manifest(raw, sig, U.ed25519_public(b"\x01" * 32))

    def test_zip_slip_and_protected(self):
        for bad in ("../x", "a/../../x", "/abs", "C:/x", "a\\b", "backend/data/cache.sqlite3", "backend/.venv/x",
                    ".git/config", "backend/models/m.bin", "release-manifest.json", "a/./b"):
            with self.assertRaises(ValueError, msg=bad):
                U.safe_relpath(bad)
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            pkg, raw, sig = make_release({"ok.txt": b"1", "../evil.txt": b"2"})
            (d / "p.zip").write_bytes(pkg)
            with self.assertRaises(ValueError):
                U.extract_verified(d / "p.zip", d / "out", json.loads(raw))
            self.assertFalse((d / "evil.txt").exists())

    def test_extract_detects_corruption_and_extra_files(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            pkg, raw, _ = make_release({"a.txt": b"A", "b/c.txt": b"C"})
            m = json.loads(raw)
            (d / "p.zip").write_bytes(pkg)
            U.extract_verified(d / "p.zip", d / "out", m)
            self.assertEqual((d / "out/b/c.txt").read_bytes(), b"C")
            m2 = {**m, "files": {**m["files"], "a.txt": "0" * 64}}
            with self.assertRaises(ValueError):
                U.extract_verified(d / "p.zip", d / "out", m2)
            m3 = {**m, "files": {"a.txt": m["files"]["a.txt"]}}
            with self.assertRaises(ValueError):
                U.extract_verified(d / "p.zip", d / "out", m3)

    def test_lock_is_exclusive(self):
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / "update.lock"
            self.assertTrue(U.acquire_lock(lock))
            self.assertFalse(U.acquire_lock(lock))

    def test_tls_context_always_verifies(self):
        ctx = U.ssl_context()
        import ssl
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertGreaterEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertIn("certifi", ctx.news_search_tls)  # raízes públicas além das já gravadas no Windows
        cause, hint = U.explain_error(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] unable to get "
                                                                       "local issuer certificate"))
        self.assertIn("certificado", cause)
        self.assertTrue(hint)

    def test_tls_vendor_copy_is_used(self):
        import certifi
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "cacert.pem").write_bytes(Path(certifi.where()).read_bytes())
            U.configure_tls(d, Path(d) / "cacert.pem")
            try:
                self.assertEqual(U._cafile(), str(Path(d) / "cacert.pem"))
            finally:
                U.configure_tls(None, None)

    def test_requirements_and_models_parsing(self):
        with tempfile.TemporaryDirectory() as d:
            r = Path(d) / "requirements.txt"
            r.write_text("# c\nuvicorn[standard]==0.56.0\nPyYAML==6.0.4  # x\npython_dateutil==4.0.0\n\n", "utf-8")
            self.assertEqual(U.parse_requirements(r), {"uvicorn": "0.56.0", "pyyaml": "6.0.4",
                                                       "python-dateutil": "4.0.0"})
        cfg = Path(__file__).resolve().parents[1] / "config" / "settings.yaml"
        self.assertEqual(U.argos_pairs(cfg), ["en_pb-1_9", "es_pt-1_0"])
        self.assertTrue(U.allowed_model("https://argos-net.com/v1/translate-en_pb-1_9.argosmodel"))
        self.assertFalse(U.allowed_model("https://argos-net.com.evil.io/v1/translate-en_pb-1_9.argosmodel"))
        self.assertFalse(U.allowed_model("http://argos-net.com/v1/translate-en_pb-1_9.argosmodel"))

    def test_probe_reports_missing_dependency(self):
        info = U.probe_env(Path(sys.executable), {"certifi": "0.0.0", "pacote-inexistente-xyz": "1.0"})
        self.assertIsNotNone(info)
        self.assertTrue(info["compatible"])
        self.assertIn("pacote-inexistente-xyz", info["bad"])
        self.assertIsNone(info["bad"]["pacote-inexistente-xyz"])
        self.assertIsNone(U.probe_env(Path("C:/nao/existe/python.exe"), {}))


if __name__ == "__main__":
    unittest.main()


class ArgosZipTest(unittest.TestCase):
    """Pacotes Argos reais trazem entradas de diretório ("translate-x/"); Zip Slip continua recusado."""

    def _install(self, entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, data in entries:
                z.writestr(name, data)
        orig = U._open
        U._open = lambda *a, **k: io.BytesIO(buf.getvalue())
        try:
            with tempfile.TemporaryDirectory() as d:
                U.install_argos(Path(d) / "models", "en_pb-1_9", Path(d) / "dl")
                return U.argos_marker(Path(d) / "models", "en_pb-1_9").is_file()
        finally:
            U._open = orig

    def test_directory_entries_accepted(self):
        ok = self._install([("translate-en_pb-1_9/", b""), ("translate-en_pb-1_9/model/", b""),
                            ("translate-en_pb-1_9/model/model.bin", b"x")])
        self.assertTrue(ok)

    def test_zip_slip_still_refused(self):
        for bad in ("../evil/", "translate-en_pb-1_9/../../x", "/abs/", "a/./b/", "c:/x"):
            with self.assertRaises(ValueError, msg=bad):
                self._install([(bad, b""), ("translate-en_pb-1_9/model/model.bin", b"x")])
