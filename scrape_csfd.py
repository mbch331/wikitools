#!/usr/bin/env python3
"""
CSFD scraper → Wikidata-vriendelijke CSV voor OpenRefine

Installatie:
    pip install playwright
    playwright install chromium

Gebruik:
    python scrape_csfd.py https://www.csfd.cz/film/1813525-truly-naked/prehled/
    python scrape_csfd.py --file urls.txt --output mijn_export.csv
    python scrape_csfd.py <url> --debug       # toont HTML-structuur voor troubleshooting
    python scrape_csfd.py <url> --skip-gender # sla profielpagina's over
"""

import argparse
import csv
import re
import sys

from playwright.sync_api import sync_playwright

# CSFD Tsjechische rolnamen → Engelse Wikidata-labels
ROL_MAP = {
    "Režie": "director",
    "Scénář": "screenwriter",
    "Kamera": "cinematographer",
    "Hudba": "composer",
    "Střih": "editor",
    "Hrají": "cast member",
    "Produkce": "producer",
    "Výkonný producent": "executive producer",
    "Kostýmy": "costume designer",
    "Výprava": "production designer",
    "Zvuk": "sound designer",
    "Masky": "makeup artist",
    "Triky": "special effects",
    "Choreografie": "choreographer",
}

# Tsjechische beroepstitels op profielpagina → geslacht
# Vrouwelijke titels eindigen doorgaans op -ka of -kyně
GESLACHT_MAP = {
    # vrouwelijk
    "Režisérka": "female",
    "Herečka": "female",
    "Scenáristka": "female",
    "Producentka": "female",
    "Střihačka": "female",
    "Skladatelka": "female",
    "Kostýmní výtvarnice": "female",
    "Výtvarnice": "female",
    "Choreografka": "female",
    "Maskérka": "female",
    # mannelijk
    "Režisér": "male",
    "Herec": "male",
    "Scenárista": "male",
    "Producent": "male",
    "Střihač": "male",
    "Skladatel": "male",
    "Kostýmní výtvarník": "male",
    "Výtvarník": "male",
    "Choreograf": "male",
    "Maskér": "male",
}


def maak_browser_context(playwright):
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        locale="cs-CZ",
    )
    return browser, context


def scrape_geslacht(page, person_url: str) -> str:
    """
    Bezoekt de profielpagina en leest de beroepstitel af.
    Geeft 'male', 'female' of '' terug.
    """
    page.goto(person_url, wait_until="networkidle", timeout=30000)

    # De beroepstitel staat in een <p class="type"> of vergelijkbaar element
    for selector in ["p.type", "[class*='type']", "h2 + p", ".creator-type"]:
        el = page.query_selector(selector)
        if el:
            tekst = el.inner_text().strip()
            for titel, geslacht in GESLACHT_MAP.items():
                if titel in tekst:
                    return geslacht

    # Fallback: zoek in de volledige paginatekst
    tekst = page.inner_text("body")
    for titel, geslacht in GESLACHT_MAP.items():
        if titel in tekst:
            return geslacht

    return ""


def scrape_film(page, url: str, skip_gender: bool = False, debug: bool = False) -> list:
    page.goto(url, wait_until="networkidle", timeout=45000)

    if "anubis" in page.content().lower() or "access denied" in page.title().lower():
        raise RuntimeError("Bot-bescherming gedetecteerd. Probeer later opnieuw.")

    film_id_match = re.search(r"/film/(\d+)", url)
    film_id = film_id_match.group(1) if film_id_match else ""
    film_title = page.title().split("|")[0].strip()

    if debug:
        with open(f"debug_{film_id}.html", "w", encoding="utf-8") as f:
            f.write(page.content())
        print(f"[DEBUG] HTML opgeslagen als debug_{film_id}.html", file=sys.stderr)

    rows = []

    # Strategie 1: section.film-creators (nieuwere CSFD layout)
    creators_section = page.query_selector("section.film-creators")
    # Strategie 2: div/section met 'creators' in class
    if not creators_section:
        creators_section = page.query_selector("[class*='creators']")

    if creators_section:
        huidige_rol = "unknown"
        for el in creators_section.query_selector_all("h4, a[href*='/tvurce/']"):
            tag = el.evaluate("e => e.tagName.toLowerCase()")
            if tag == "h4":
                label = el.inner_text().strip().rstrip(":")
                huidige_rol = ROL_MAP.get(label, label)
            elif tag == "a":
                href = el.get_attribute("href") or ""
                naam = el.inner_text().strip()
                m = re.search(r"/tvurce/(\d+)", href)
                if m and naam:
                    rows.append(
                        _maak_rij(
                            film_id,
                            film_title,
                            url,
                            m.group(1),
                            naam,
                            href,
                            huidige_rol,
                        )
                    )
    else:
        # Fallback: alle /tvurce/ links
        print(
            "  [WAARSCHUWING] Geen creators-sectie gevonden, zoek alle /tvurce/ links",
            file=sys.stderr,
        )
        for el in page.query_selector_all("a[href*='/tvurce/']"):
            href = el.get_attribute("href") or ""
            naam = el.inner_text().strip()
            m = re.search(r"/tvurce/(\d+)", href)
            if m and naam:
                rows.append(
                    _maak_rij(
                        film_id, film_title, url, m.group(1), naam, href, "unknown"
                    )
                )

    # Dedupliceer op persoon + rol
    seen = set()
    uniek = []
    for r in rows:
        key = (r["person_id"], r["role"])
        if key not in seen:
            seen.add(key)
            uniek.append(r)

    # Geslacht ophalen via profielpagina (tenzij overgeslagen)
    if not skip_gender:
        gezien = {}  # person_id → geslacht, om dubbele requests te vermijden
        for r in uniek:
            pid = r["person_id"]
            if pid not in gezien:
                print(f"    → geslacht ophalen: {r['person_name']}", file=sys.stderr)
                gezien[pid] = scrape_geslacht(page, r["person_url"])
            r["gender"] = gezien[pid]
    else:
        for r in uniek:
            r["gender"] = ""

    return uniek


def _maak_rij(film_id, film_title, film_url, person_id, person_name, href, role):
    person_url = ("https://www.csfd.cz" + href) if href.startswith("/") else href
    return {
        "film_id": film_id,
        "film_title": film_title,
        "film_url": film_url,
        "person_id": person_id,
        "person_name": person_name,
        "person_url": person_url,
        "role": role,
        "gender": "",  # wordt ingevuld door scrape_film
        "csfd_person_id": person_id,
        "csfd_film_id": film_id,
    }


def main():
    parser = argparse.ArgumentParser(description="CSFD → Wikidata CSV scraper")
    parser.add_argument("urls", nargs="*", help="Eén of meer CSFD film-URLs")
    parser.add_argument("--file", help="Tekstbestand met één URL per regel")
    parser.add_argument(
        "--output",
        default="csfd_export.csv",
        help="CSV-uitvoer (default: csfd_export.csv)",
    )
    parser.add_argument(
        "--skip-gender",
        action="store_true",
        help="Sla profielpagina's over (sneller, gender blijft 'unknown')",
    )
    parser.add_argument(
        "--debug", action="store_true", help="Sla HTML op voor troubleshooting"
    )
    args = parser.parse_args()

    urls = list(args.urls)
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            urls += [
                line.strip() for line in f if line.strip() and not line.startswith("#")
            ]

    if not urls:
        parser.print_help()
        sys.exit(1)

    velden = [
        "film_id",
        "film_title",
        "film_url",
        "person_id",
        "person_name",
        "person_url",
        "role",
        "gender",
        "csfd_person_id",
        "csfd_film_id",
    ]

    alle_rijen = []

    with sync_playwright() as p:
        browser, context = maak_browser_context(p)
        page = context.new_page()

        for url in urls:
            print(f"Scraping: {url}", file=sys.stderr)
            try:
                rijen = scrape_film(
                    page, url, skip_gender=args.skip_gender, debug=args.debug
                )
                alle_rijen.extend(rijen)
                print(f"  ✓ {len(rijen)} personen gevonden", file=sys.stderr)
            except Exception as e:
                print(f"  ✗ Fout: {e}", file=sys.stderr)

        browser.close()

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=velden)
        writer.writeheader()
        writer.writerows(alle_rijen)

    print(
        f"\n✓ Opgeslagen: {args.output}  ({len(alle_rijen)} rijen, {len(urls)} film(s))",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
