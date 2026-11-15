"""
pytest test suite voor scrape_csfd.py

Draai met:
    pytest test_scrape_csfd.py -v
    pytest test_scrape_csfd.py -v -m "not live"   # sla live requests over
    pytest test_scrape_csfd.py -v -m live          # alleen live test
"""

import csv
import re
import sys
import textwrap
from pathlib import Path

import pytest

# Zorg dat scrape_csfd.py vindbaar is (zelfde map als dit testbestand)
sys.path.insert(0, str(Path(__file__).parent))

import scrape_csfd as csfd

# ---------------------------------------------------------------------------
# Helpers: neppe HTML + lichtgewicht parser (geen browser nodig)
# ---------------------------------------------------------------------------

NEPPE_HTML = textwrap.dedent("""\
    <html>
    <head><title>Truly Naked (2024) | ČSFD.cz</title></head>
    <body>
    <section class="film-creators">
        <h4>Režie:</h4>
        <a href="/tvurce/12345-jan-novak/">Jan Novák</a>

        <h4>Scénář:</h4>
        <a href="/tvurce/22222-marie-svoboda/">Marie Svoboda</a>

        <h4>Hrají:</h4>
        <a href="/tvurce/33333-petr-kral/">Petr Král</a>
        <a href="/tvurce/44444-eva-bila/">Eva Bílá</a>
        <a href="/tvurce/33333-petr-kral/">Petr Král</a>

        <h4>Hudba:</h4>
        <a href="/tvurce/55555-tomas-vesely/">Tomáš Veselý</a>
    </section>
    </body>
    </html>
""")
# Verwachte unieke personen: Jan Novák, Marie Svoboda, Petr Král (1x), Eva Bílá, Tomáš Veselý = 5
# Petr Král staat 2x in de HTML maar wordt gededupliceerd → nog steeds 5 unieke rijen
VERWACHT_AANTAL = 5

NEPPE_PROFIEL_VROUW = textwrap.dedent("""\
    <html>
    <head><title>Marie Svoboda | ČSFD.cz</title></head>
    <body>
    <p class="type">Scenáristka, Režisérka</p>
    </body>
    </html>
""")

NEPPE_PROFIEL_MAN = textwrap.dedent("""\
    <html>
    <head><title>Jan Novák | ČSFD.cz</title></head>
    <body>
    <p class="type">Režisér</p>
    </body>
    </html>
""")

NEPPE_PROFIEL_ONBEKEND = textwrap.dedent("""\
    <html>
    <head><title>Onbekend | ČSFD.cz</title></head>
    <body>
    <p class="type">Kameraman</p>
    </body>
    </html>
""")


def _parseer_html_naar_rijen(
    html: str,
    url: str = "https://www.csfd.cz/film/1813525-truly-naked/prehled/",
) -> list:
    """
    Lichtgewichte HTML-parser als Playwright-vervanger voor unit tests.
    Gebruikt dezelfde hulpfuncties als het echte script.
    """
    film_id_match = re.search(r"/film/(\d+)", url)
    film_id = film_id_match.group(1) if film_id_match else ""
    title_match = re.search(r"<title>(.*?)</title>", html)
    film_title = title_match.group(1).split("|")[0].strip() if title_match else ""

    rows = []
    huidige_rol = "unknown"

    section_match = re.search(
        r'<section[^>]*class="film-creators"[^>]*>(.*?)</section>',
        html,
        re.DOTALL,
    )
    content = section_match.group(1) if section_match else html

    for token in re.split(
        r"(<h4>.*?</h4>|<a\s[^>]*>.*?</a>)", content, flags=re.DOTALL
    ):
        h4 = re.match(r"<h4>(.*?)</h4>", token, re.DOTALL)
        a = re.match(r'<a\s+href="([^"]*)"[^>]*>(.*?)</a>', token, re.DOTALL)
        if h4:
            label = re.sub(r"<[^>]+>", "", h4.group(1)).strip().rstrip(":")
            huidige_rol = csfd.ROL_MAP.get(label, label)
        elif a:
            href = a.group(1)
            naam = re.sub(r"<[^>]+>", "", a.group(2)).strip()
            m = re.search(r"/tvurce/(\d+)", href)
            if m and naam:
                rows.append(
                    csfd._maak_rij(
                        film_id, film_title, url, m.group(1), naam, href, huidige_rol
                    )
                )

    # Dedupliceer op (person_id, role) — zelfde logica als het echte script
    seen = set()
    uniek = []
    for r in rows:
        key = (r["person_id"], r["role"])
        if key not in seen:
            seen.add(key)
            uniek.append(r)
    return uniek


def _geslacht_uit_html(html: str) -> str:
    """Lichtgewichte versie van scrape_geslacht zonder browser."""
    for titel, geslacht in csfd.GESLACHT_MAP.items():
        if titel in html:
            return geslacht
    return ""


# ---------------------------------------------------------------------------
# Unit tests: ROL_MAP
# ---------------------------------------------------------------------------


class TestRolMap:
    def test_bekende_rollen_aanwezig(self):
        verplicht = [
            "Režie",
            "Scénář",
            "Hrají",
            "Kamera",
            "Hudba",
            "Střih",
            "Produkce",
        ]
        for rol in verplicht:
            assert rol in csfd.ROL_MAP, f"ROL_MAP mist sleutel: {rol}"

    def test_waarden_zijn_engelstalig(self):
        tsjechisch = {"Režie", "Scénář", "Kamera", "Hudba"}
        for waarde in csfd.ROL_MAP.values():
            assert waarde not in tsjechisch, f"Waarde lijkt Tsjechisch: {waarde}"

    def test_geen_lege_waarden(self):
        for k, v in csfd.ROL_MAP.items():
            assert v.strip(), f"Lege waarde voor rol: {k}"


# ---------------------------------------------------------------------------
# Unit tests: GESLACHT_MAP
# ---------------------------------------------------------------------------


class TestGeslachtMap:
    def test_waarden_zijn_male_of_female(self):
        for titel, geslacht in csfd.GESLACHT_MAP.items():
            assert geslacht in {
                "male",
                "female",
            }, f"Ongeldige waarde voor {titel}: {geslacht}"

    def test_vrouwelijke_titels_eindigen_op_ka_of_ice(self):
        vrouwelijk = [t for t, g in csfd.GESLACHT_MAP.items() if g == "female"]
        for titel in vrouwelijk:
            assert titel.endswith(
                ("ka", "ice")
            ), f"Onverwacht vrouwelijk suffix: {titel}"

    def test_mannelijke_en_vrouwelijke_tegenhanger(self):
        # Voor elke vrouwelijke titel moet er een mannelijke equivalent zijn
        vrouwelijk = {t for t, g in csfd.GESLACHT_MAP.items() if g == "female"}
        mannelijk = {t for t, g in csfd.GESLACHT_MAP.items() if g == "male"}
        assert len(vrouwelijk) == len(
            mannelijk
        ), "Aantal vrouwelijke en mannelijke titels klopt niet overeen"


# ---------------------------------------------------------------------------
# Unit tests: geslacht herkenning
# ---------------------------------------------------------------------------


class TestGeslachtHerkenning:
    def test_vrouw_herkend(self):
        assert _geslacht_uit_html(NEPPE_PROFIEL_VROUW) == "female"

    def test_man_herkend(self):
        assert _geslacht_uit_html(NEPPE_PROFIEL_MAN) == "male"

    def test_onbekend_bij_ontbrekende_titel(self):
        assert _geslacht_uit_html(NEPPE_PROFIEL_ONBEKEND) == ""

    def test_eerste_titel_wint_bij_meerdere(self):
        # "Scenáristka, Režisérka" → female (beide vrouwelijk, maar eerste telt)
        assert _geslacht_uit_html(NEPPE_PROFIEL_VROUW) == "female"


# ---------------------------------------------------------------------------
# Unit tests: _maak_rij
# ---------------------------------------------------------------------------


class TestMaakRij:
    def test_relatieve_href_wordt_absoluut(self):
        rij = csfd._maak_rij(
            "111",
            "Testfilm",
            "http://csfd.cz/film/111/",
            "999",
            "Jan",
            "/tvurce/999-jan/",
            "director",
        )
        assert rij["person_url"] == "https://www.csfd.cz/tvurce/999-jan/"

    def test_al_absolute_href_ongewijzigd(self):
        rij = csfd._maak_rij(
            "111",
            "Testfilm",
            "http://csfd.cz/film/111/",
            "999",
            "Jan",
            "https://www.csfd.cz/tvurce/999-jan/",
            "director",
        )
        assert rij["person_url"] == "https://www.csfd.cz/tvurce/999-jan/"

    def test_gender_begint_als_leeg(self):
        rij = csfd._maak_rij("1", "F", "u", "2", "N", "/tvurce/2/", "director")
        assert rij["gender"] == ""

    def test_geen_wikidata_qid_kolommen(self):
        rij = csfd._maak_rij("1", "F", "u", "2", "N", "/tvurce/2/", "director")
        assert "wikidata_person_qid" not in rij
        assert "wikidata_film_qid" not in rij

    def test_alle_verwachte_velden_aanwezig(self):
        verwacht = [
            "film_id",
            "film_title",
            "film_url",
            "person_id",
            "person_name",
            "person_url",
            "role",
            "gender",
        ]
        rij = csfd._maak_rij("1", "F", "u", "2", "N", "/tvurce/2/", "director")
        for veld in verwacht:
            assert veld in rij, f"Veld ontbreekt in rij: {veld}"


# ---------------------------------------------------------------------------
# Integratie tests: parse-logica met neppe HTML
# ---------------------------------------------------------------------------


class TestScrapeLogica:
    def setup_method(self):
        self.rijen = _parseer_html_naar_rijen(NEPPE_HTML)

    def test_correct_aantal_unieke_personen(self):
        # Petr Král staat 2x in de HTML maar wordt gededupliceerd
        assert len(self.rijen) == VERWACHT_AANTAL

    def test_regisseur_correct_herkend(self):
        directors = [r for r in self.rijen if r["role"] == "director"]
        assert len(directors) == 1
        assert directors[0]["person_name"] == "Jan Novák"
        assert directors[0]["person_id"] == "12345"

    def test_scenarist_correct_herkend(self):
        schrijvers = [r for r in self.rijen if r["role"] == "screenwriter"]
        assert len(schrijvers) == 1
        assert schrijvers[0]["person_name"] == "Marie Svoboda"

    def test_cast_correct_herkend(self):
        cast = [r for r in self.rijen if r["role"] == "cast member"]
        assert len(cast) == 2
        namen = {r["person_name"] for r in cast}
        assert namen == {"Petr Král", "Eva Bílá"}

    def test_componist_via_hudba(self):
        composers = [r for r in self.rijen if r["role"] == "composer"]
        assert len(composers) == 1
        assert composers[0]["person_name"] == "Tomáš Veselý"

    def test_film_id_uit_url_gehaald(self):
        assert all(r["film_id"] == "1813525" for r in self.rijen)

    def test_film_title_pipe_verwijderd(self):
        assert all(r["film_title"] == "Truly Naked (2024)" for r in self.rijen)

    def test_person_url_altijd_absoluut(self):
        for r in self.rijen:
            assert r["person_url"].startswith(
                "https://www.csfd.cz/"
            ), f"Geen absolute URL: {r['person_url']}"

    def test_deduplicatie_dubbele_cast_link(self):
        petr_rijen = [r for r in self.rijen if r["person_id"] == "33333"]
        assert len(petr_rijen) == 1, "Petr Král mag maar één keer in de output staan"


# ---------------------------------------------------------------------------
# CSV output tests
# ---------------------------------------------------------------------------


@pytest.fixture()
def csv_uitvoer(tmp_path):
    """Schrijft de neppe HTML naar een CSV en geeft (pad, inhoud) terug."""
    rijen = _parseer_html_naar_rijen(NEPPE_HTML)
    uitvoer = tmp_path / "test.csv"
    with open(uitvoer, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rijen[0].keys()))
        writer.writeheader()
        writer.writerows(rijen)
    return uitvoer, uitvoer.read_text(encoding="utf-8")


class TestCsvOutput:
    def test_csv_heeft_header_en_data(self, csv_uitvoer):
        _, inhoud = csv_uitvoer
        assert "person_name" in inhoud  # header
        assert "Jan Novák" in inhoud  # dataregel
        assert "director" in inhoud

    def test_csv_behoudt_utf8_diacritiek(self, csv_uitvoer):
        _, inhoud = csv_uitvoer
        assert "Bílá" in inhoud
        assert "Veselý" in inhoud

    def test_csv_heeft_gender_kolom(self, csv_uitvoer):
        _, inhoud = csv_uitvoer
        assert "gender" in inhoud

    def test_csv_heeft_geen_wikidata_kolommen(self, csv_uitvoer):
        _, inhoud = csv_uitvoer
        assert "wikidata_person_qid" not in inhoud
        assert "wikidata_film_qid" not in inhoud

    def test_csv_aantal_regels_klopt(self, csv_uitvoer):
        _, inhoud = csv_uitvoer
        regels = inhoud.strip().splitlines()
        assert len(regels) == VERWACHT_AANTAL + 1  # +1 voor header


# ---------------------------------------------------------------------------
# Live test (standaard overgeslagen, expliciet aanroepen met -m live)
# ---------------------------------------------------------------------------


@pytest.mark.live
def test_live_csfd_pagina():
    """
    Echte live test tegen CSFD.
    Draai met: pytest test_scrape_csfd.py -v -m live
    Vereist:   playwright install chromium
    """
    from playwright.sync_api import sync_playwright

    url = "https://www.csfd.cz/film/1813525-truly-naked/prehled/"
    with sync_playwright() as p:
        browser, context = csfd.maak_browser_context(p)
        page = context.new_page()
        rijen = csfd.scrape_film(page, url)
        browser.close()

    assert len(rijen) > 0, "Geen personen gevonden op live pagina"
    assert all("person_id" in r for r in rijen)
    assert any(r["role"] == "director" for r in rijen), "Geen regisseur gevonden"
    assert all(r["person_id"].isdigit() for r in rijen)
    assert all(r["gender"] in {"male", "female", ""} for r in rijen)
