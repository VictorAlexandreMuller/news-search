"""Origem determinística por veículo (cadastro) e câmbio (parsing BCB, catálogo de moedas)."""
import tempfile
import unittest
from pathlib import Path

from app import fx
from app.config import Source, _link_domains, get_config
from app.store import Store


def _src(sid, country, *domains):
    return Source(id=sid, name=sid, country=country, lang="pt", domains=list(domains), site=domains[0])


class OriginTest(unittest.TestCase):
    def test_every_source_has_known_fixed_origin(self):
        cfg = get_config()
        for s in cfg.sources.values():
            self.assertIn(s.country, cfg.countries, s.id)
            for d in s.domains:  # cada domínio próprio resolve para o próprio veículo
                self.assertEqual(cfg.source_for_url(f"https://{d}/x"), s.id, d)

    def test_subsidiaries_and_editions(self):
        cfg = get_config()
        cases = {
            "https://edition.cnn.com/2026/12/10/business/x": ("cnn", "US"),
            "https://www.cnnbrasil.com.br/economia/x/": ("cnnbrasil", "BR"),
            "https://cincodias.elpais.com/mercados/2026-12-10/x.html": ("cincodias", "ES"),
            "https://elpais.com/economia/2026-12-10/x.html": ("elpais", "ES"),
            "https://g1.globo.com/economia/x.ghtml": ("g1", "BR"),
            "https://valor.globo.com/financas/x.ghtml": ("valor", "BR"),
            "https://www.jornaldeangola.ao/ao/noticias/x": ("jornaldeangola", "AO"),
            "https://www.bloomberg.com/news/articles/x": ("bloomberg", "US"),
        }
        for url, (sid, cc) in cases.items():
            self.assertEqual(cfg.source_for_url(url), sid, url)
            self.assertEqual(cfg.sources[sid].country, cc, url)
        self.assertIsNone(cfg.source_for_url("https://exemplo.invalid/x"))
        self.assertFalse(cfg.sources["elpais"].owns_host("cincodias.elpais.com"))

    def test_duplicate_domain_rejected(self):
        with self.assertRaises(ValueError):
            _link_domains({"a": _src("a", "BR", "x.com"), "b": _src("b", "US", "x.com")})

    def test_archive_reassign_keeps_everything_else(self):
        with tempfile.TemporaryDirectory() as d:
            st = Store(Path(d) / "t.sqlite3")
            st.archive_put([("k1", "https://cincodias.elpais.com/a", "elpais", "T", "2026-12-10T10:00:00-03:00",
                             "2026-12-10", "published", "rss")])
            n = st.archive_reassign(get_config().source_for_url)
            self.assertEqual(n, 1)
            self.assertEqual(st.archive_range("cincodias", "2026-12-10", "2026-12-10"),
                             [("https://cincodias.elpais.com/a", "T", "2026-12-10T10:00:00-03:00", "published")])
            self.assertEqual(st.archive_reassign(get_config().source_for_url), 0)  # idempotente
            st.close()


class FxTest(unittest.TestCase):
    def test_catalog(self):
        codes = [c[0] for c in fx.CURRENCIES]
        self.assertEqual(len(codes), 29)
        self.assertEqual(len(set(codes)), 29)
        self.assertEqual(codes[:4], ["USD", "EUR", "GBP", "AOA"])
        for iso, _, flag, region, srcs in fx.CURRENCIES:
            self.assertIn(region, fx.REGIONS)
            self.assertTrue(srcs and all(s in fx.SOURCES for s, _ in srcs), iso)
            self.assertEqual(len(flag), 2)

    def test_bcb_parse(self):
        day, tab = fx._bcb_parse("11/12/2026;930;A;KRW;0,00432700;0,00432800;1326,5;1326,7\n"
                                 "11/12/2026;220;A;USD;5,74010000;5,74070000;1,0;1,0\nlixo;;\n")
        self.assertEqual(day, "2026-12-11")
        self.assertEqual(tab, {"KRW": 0.004328, "USD": 5.7407})


if __name__ == "__main__":
    unittest.main()
