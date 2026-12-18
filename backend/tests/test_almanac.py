"""Painéis editoriais: regras de datas (Páscoa, móveis, ponte, folga observada) e leitura das páginas oficiais."""
import unittest
from datetime import date

from app import almanac as A


def _ev(start, days=7, country=None):
    return [e for e in A.national_events(date.fromisoformat(start), days) if country in (None, e["country"])]


class DatesTest(unittest.TestCase):
    def test_easter(self):
        self.assertEqual(A.easter(2025), date(2025, 4, 20))
        self.assertEqual(A.easter(2026), date(2026, 4, 5))
        self.assertEqual(A.easter(2027), date(2027, 3, 28))

    def test_weekday_rules(self):
        self.assertEqual(A.nth_weekday(2027, 3, "mon", 1), date(2027, 1, 18))   # Martin Luther King Jr.
        self.assertEqual(A.nth_weekday(2026, 4, "thu", 11), date(2026, 11, 26))  # Thanksgiving
        self.assertEqual(A.last_weekday(2026, "mon", 5), date(2026, 5, 25))     # Memorial Day
        self.assertEqual(A.last_weekday(2026, "mon", 12), date(2026, 12, 28))

    def test_brazil_carnival_and_holidays(self):
        names = {(e["date"], e["name"], e["kind"]) for e in _ev("2027-02-07", 4, "BR")}
        self.assertIn(("2027-02-08", "Carnaval", "ponto_facultativo"), names)
        self.assertIn(("2027-02-09", "Carnaval", "ponto_facultativo"), names)
        self.assertIn(("2026-11-20", "Dia Nacional de Zumbi e da Consciência Negra", "feriado"),
                      {(e["date"], e["name"], e["kind"]) for e in _ev("2026-11-20", 1, "BR")})

    def test_angola_bridge(self):
        ev = _ev("2027-02-04", 2, "AO")   # 4/2/2027 é quinta-feira ⇒ ponte na sexta
        self.assertTrue(any(e["date"] == "2027-02-05" and e["kind"] == "ponte" for e in ev))
        self.assertFalse(any(e["kind"] == "ponte" for e in _ev("2026-11-10", 3, "AO")))  # 11/11/2026: quarta

    def test_us_observed_holiday(self):
        ev = _ev("2026-07-03", 2, "US")    # 4/7/2026 é sábado ⇒ folga federal na sexta, 3/7
        self.assertTrue(any(e["date"] == "2026-07-03" and e["kind"] == "folga" for e in ev))
        self.assertTrue(any(e["date"] == "2026-07-04" and e["note"] == "folga federal em 03/07" for e in ev))

    def test_window_crosses_year(self):
        ev = _ev("2026-12-30", 7)
        self.assertTrue(any(e["date"] == "2027-01-01" and e["country"] == "AO" for e in ev))
        self.assertTrue(any(e["date"] == "2027-01-04" and e["kind"] == "celebracao" for e in ev))


UN_PAGE = """
<div class="views-row views-row-1"><span class="views-field views-field-title"><span class="field-content">
<a href="https://www.un.org/en/observances/migrants-day">International Migrants Day </a></span>  </span>
<div class="field-content"><span content="2021-12-18T00:00:00+00:00">18 Dec</span></div></div>
<div class="views-row views-row-2"><span class="views-field views-field-title"><span class="field-content">
Arabic Language Day</span>  </span><span content="2021-12-18T00:00:00+00:00">18 Dec</span></div>
<div class="views-row views-row-3"><span class="views-field views-field-title"><span class="field-content">
<a href="https://www.un.org/en/observances/cooperatives-day">International Day of Cooperatives </a></span>  </span>
<span content="2025-07-05T00:00:00+00:00">05 Jul</span></div>
<div class="views-row views-row-4"><span class="views-field views-field-title"><span class="field-content">
<a href="https://www.un.org/en/observances/vesak-day">Vesak, the Day of the Full Moon</a></span>  </span>
<span content="2024-05-01T00:00:00+00:00">01 May</span></div>
<div class="views-row views-row-5"><span class="views-field views-field-title"><span class="field-content">
<a href="https://www.un.org/en/observances/antimicrobial-week">World Antimicrobial Resistance Awareness Week [WHO]</a>
</span>  </span><span content="2024-11-18T00:00:00+00:00">18 Nov</span></div>
"""
UNRIC_PAGE = """
<article class="pid-card" data-day="18" data-month="12"><h3 class="pid-card-title">Dia Internacional dos Migrantes</h3>
<a class="pid-source-link" href="https://www.un.org/en/observances/migrants-day">Fonte oficial</a></article>
<article class="pid-card" data-day="18" data-month="12"><h3 class="pid-card-title">Dia da Língua Árabe</h3>
<a class="pid-source-link" href="https://www.un.org/ar/observances/arabic-language-day">Fonte oficial</a></article>
<article class="pid-card" data-day="1" data-month="12"><h3 class="pid-card-title">Dia Mundial de Luta contra a Sida</h3>
<a class="pid-source-link" href="https://www.un.org/en/observances/world-aids-day/">Fonte oficial</a></article>
"""


class UnTest(unittest.TestCase):
    def test_parse_and_names(self):
        items = A.parse_un(UN_PAGE)
        self.assertEqual([i["ref"] for i in items], ["2021-12-18", "2021-12-18", "2025-07-05", "2024-05-01", "2024-11-18"])
        self.assertEqual(items[4]["org"], "WHO")
        self.assertTrue(items[4]["week"])
        names = A.parse_unric(UNRIC_PAGE)
        used = {A._norm_url(i["url"]) for i in items if i["url"]}
        self.assertEqual(A.unric_name(names, items[0], used), "Dia Internacional dos Migrantes")
        self.assertEqual(A.unric_name(names, items[1], used), "Dia da Língua Árabe")  # sem link: casa pela data
        self.assertEqual(A.pt_br("Dia Mundial de Luta contra a Sida"), "Dia Mundial de Luta contra a Aids")

    def test_movable_year_only_and_weeks(self):
        items = A.parse_un(UN_PAGE)
        coop = A.un_events(items, date(2027, 7, 1), 7)
        self.assertEqual([e["date"] for e in coop if "Cooperatives" in e["title"]], ["2027-07-03"])
        self.assertEqual([e for e in A.un_events(items, date(2026, 4, 28), 7) if "Vesak" in e["title"]], [])
        week = [e for e in A.un_events(items, date(2026, 11, 20), 7) if e["week"]]
        self.assertEqual((week[0]["date"], week[0]["start"], week[0]["end"]), ("2026-11-20", "2026-11-18", "2026-11-24"))


DOODLE_HOME = """<h2>Latest Doodles from around the world </h2>
<a class="doodle-card-cta" href="/doodle/hari-nusantara/"><p class="doodle-card-content__date">Dec 13, 2026</p>
<p class="doodle-card-content__event">Hari Nusantara</p></a>
<a class="doodle-card-cta" href="/doodle/year-in-search-2026/"><p class="doodle-card-content__date">Dec 11, 2026</p>
<p class="doodle-card-content__event">Year in Search 2026</p></a><h2>Find your Doodle</h2>
<a href="/doodle/outra/"><p class="doodle-card-content__date">Jan 01, 2020</p><p class="doodle-card-content__event">X</p></a>"""
DOODLE_PAGE = """<h1 class="title">Year in Search 2026</h1>
<div countries="[{&#34;country_code&#34;: &#34;BR&#34;, &#34;id&#34;: &#34;Brazil&#34;}, {&#34;country_code&#34;: &#34;AO&#34;}]">
Where this Doodle appeared</div><p>The Doodle Year in Search 2026 launched Dec 11, 2026</p>"""


class DoodleTest(unittest.TestCase):
    def test_home_and_page(self):
        cards = A.parse_doodle_home(DOODLE_HOME, "https://doodles.google/")
        self.assertEqual([(c["date"], c["title"]) for c in cards],
                         [("2026-12-13", "Hari Nusantara"), ("2026-12-11", "Year in Search 2026")])
        self.assertEqual(cards[0]["url"], "https://doodles.google/doodle/hari-nusantara/")
        self.assertEqual(A.parse_doodle_page(DOODLE_PAGE),
                         {"title": "Year in Search 2026", "date": "2026-12-11", "countries": ["AO", "BR"]})

    def test_allowlist_includes_panel_hosts(self):
        self.assertTrue({"api.open-meteo.com", "doodles.google", "www.un.org", "unric.org"} <= A.hosts())


class PanelTest(unittest.TestCase):
    def test_failure_keeps_last_good_data(self):
        import asyncio
        panel = A._Panel(0)
        calls = []

        async def ok():
            calls.append(1)
            return {"v": 1}

        async def boom():
            raise RuntimeError("fonte fora do ar")

        async def run():
            first = await panel.get(ok)
            second = await panel.get(boom, force=True)
            cold = await A._Panel(0).get(boom)
            return first, second, cold

        first, second, cold = asyncio.run(run())
        self.assertEqual((first["v"], first["stale"]), (1, False))
        self.assertEqual((second["v"], second["stale"], second["error"]), (1, True, "fonte fora do ar"))
        self.assertTrue(cold["stale"])
        self.assertNotIn("v", cold)


if __name__ == "__main__":
    unittest.main()
