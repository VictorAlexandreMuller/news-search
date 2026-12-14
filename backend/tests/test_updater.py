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


if __name__ == "__main__":
    unittest.main()
