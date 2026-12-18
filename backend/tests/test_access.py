"""Indicador de acesso: sinais públicos da matéria, padrão do veículo e cache no SQLite."""
import tempfile
import unittest
from pathlib import Path

from app.config import get_config
from app.engine.access import ORDER, detect, needs_page, resolve
from app.store import Store

LD = '<script type="application/ld+json">{}</script>'


def page(ld: str = "", meta: str = "") -> str:
    return f"<html><head>{meta}{LD.format(ld) if ld else ''}</head><body>x</body></html>"


class Detect(unittest.TestCase):
    def test_json_ld_flags(self):
        self.assertEqual(detect(page('{"@type":"NewsArticle","isAccessibleForFree":true}'))[0], "free")
        self.assertEqual(detect(page('{"@type":"NewsArticle","isAccessibleForFree":"False"}'))[0], "notfree")
        # marcação de paywall do Google: parte fechada no hasPart
        ld = '{"@graph":[{"@type":"NewsArticle","hasPart":{"@type":"WebPageElement","isAccessibleForFree":false}}]}'
        self.assertEqual(detect(page(ld))[0], "notfree")

    def test_content_tier_wins(self):
        meta = '<meta property="article:content_tier" content="metered">'
        self.assertEqual(detect(page('{"@type":"NewsArticle","isAccessibleForFree":false}', meta))[0], "metered")
        self.assertEqual(detect(page(meta='<meta name="content_tier" content="locked">'))[0], "locked")
        self.assertEqual(detect(page(meta='<meta property="article:content_tier" content="registration">'))[0],
                         "registration")

    def test_no_markup_vs_not_an_article(self):
        self.assertEqual(detect(page('{"@type":"NewsArticle","headline":"x"}'))[0], "nomarkup")
        # página de desafio/CAPTCHA/erro: sem dados de artigo ⇒ nenhum sinal (nunca paywall)
        self.assertEqual(detect("<html><title>Just a moment...</title></html>")[0], "")
        self.assertEqual(detect(page('{"@type":"Organization","name":"x"}'))[0], "")


class Resolve(unittest.TestCase):
    def test_page_evidence_first(self):
        hard = {"model": "hybrid", "paywall": "hard"}
        self.assertEqual(resolve(hard, "free")["status"], "gratuita")
        self.assertEqual(resolve(hard, "notfree")["status"], "assinatura")
        self.assertEqual(resolve({"model": "hybrid", "paywall": "metered"}, "notfree")["status"], "limitado")
        self.assertEqual(resolve({"model": "paid", "paywall": "registration"}, "notfree")["status"], "cadastro")
        self.assertEqual(resolve(hard, "registration")["basis"], "matéria")

    def test_fallbacks(self):
        self.assertEqual(resolve({"model": "free"}, "")["status"], "gratuita")
        self.assertEqual(resolve({"model": "paid", "paywall": "hard"}, "")["status"], "assinatura")
        # 403/CAPTCHA/sem marcação em veículo híbrido: sem evidência ⇒ indeterminado
        self.assertEqual(resolve({"model": "hybrid", "paywall": "hard"}, "")["status"], "indeterminado")
        self.assertEqual(resolve({"model": "hybrid", "paywall": "hard"}, "nomarkup")["status"], "indeterminado")
        marks = {"model": "hybrid", "paywall": "hard", "marks_paywall": True}
        self.assertEqual(resolve(marks, "nomarkup")["status"], "gratuita")
        self.assertEqual(resolve(None, "")["status"], "indeterminado")
        self.assertFalse(needs_page({"model": "free"}))

    def test_registry(self):
        for s in get_config().sources.values():
            self.assertIn(s.access.get("model"), ("free", "paid", "hybrid"), s.id)
            self.assertIn(resolve(s.access, "")["status"], ORDER, s.id)


class Cache(unittest.TestCase):
    def test_access_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            st = Store(Path(d) / "t.sqlite3")
            st.access_put("a.com/x", "notfree", "isAccessibleForFree=false")
            st.access_put("a.com/y", "", "", "página não lida (HTTP 403; não é paywall)")
            got = st.access_get_many(["a.com/x", "a.com/y", "a.com/z"])
            self.assertEqual(got["a.com/x"][0], "notfree")
            self.assertEqual(got["a.com/y"][2][:14], "página não lid")
            self.assertNotIn("a.com/z", got)
            self.assertEqual(st.access_get_many(["a.com/y"], ttl_fail=0), {})
            st.close()


if __name__ == "__main__":
    unittest.main()
