#!/usr/bin/env python3
"""Overzicht van de infobox-afbeeldingen van alle pagina's in een nlwiki-categorie.

Per pagina: titel, Wikidata-item, infobox en de waarden van image en mainimage.
Hebben meerdere infoboxen een afbeelding, dan krijgt elke infobox een eigen regel.

Infoboxen gebruiken allerlei eigen parameternamen (afbeelding, afbeelding1, logo, ...)
en geven die als image/mainimage door aan {{Infobox generiek}}. In plaats van die namen
te raden, laat dit script MediaWiki de infobox uitwerken met een tijdelijke
zandbakversie van {{Infobox generiek}} die alleen de afbeeldingen teruggeeft.
Er wordt niets op de wiki bewerkt.

Werkwijze:
  1. infobox_afbeeldingen.py      maakt infobox_afbeeldingen.csv
  2. vul in de CSV de kolom type in met Video, Foto, Logo of Overig
     (of het P-nummer: P10, P18, P154, P6802)
  3. infobox_afbeeldingen.py -q   maakt daarvan quickstatements.txt

Benodigd: pip install requests mwparserfromhell
"""

from __future__ import annotations

import argparse
import csv
import html
import re
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple

import mwparserfromhell
import requests

API = "https://nl.wikipedia.org/w/api.php"
CATEGORIE = "Categorie:Wikipedia:Wel afbeelding lokaal en geen op Wikidata"
USER_AGENT = (
    "InfoboxAfbeeldingen/1.0 (https://nl.wikipedia.org/wiki/Gebruiker:Mbch331) "
    f"python-requests/{requests.__version__}"
)
MAX_POGINGEN = 6
CSV_BESTAND = "infobox_afbeeldingen.csv"
QS_BESTAND = "quickstatements.txt"
# Toegestaan in de kolom type: deze namen (hoofdletterongevoelig) of het P-nummer.
TYPES = {
    "video": "P10",
    "foto": "P18",
    "logo": "P154",
    "chem": "P117",
    "graf": "P1442",
    "overig": "P6802",
}

INFOBOX_RE = re.compile(r"^(infobox|taxobox|zijbalk)", re.IGNORECASE)
# {{Infobox generiek}} plaatst een pagina ook in de categorie op grond van deze
# parameters; die komen in de kolom "overig".
OVERIG = ("image0", "image1", "otherimage", "afbeelding")
PARAMETERS = ("image", "mainimage", *OVERIG)
ZANDBAK = (
    "@@BEGIN@@" + "@@VELD@@".join(f"{{{{{{{p}|}}}}}}" for p in PARAMETERS) + "@@EIND@@"
)
ZANDBAK_RE = re.compile(r"@@BEGIN@@(.*?)@@EIND@@", re.DOTALL)
BOX_RE = re.compile(r"@@BOX(\d+)@@")


class Afbeelding(NamedTuple):
    infobox: str
    image: str
    mainimage: str
    overig: str


def api(sessie: requests.Session, **params: Any) -> dict[str, Any]:
    """Doe een API-verzoek; wacht en probeer opnieuw bij drukte of storing."""
    data = {"format": "json", "formatversion": 2, "maxlag": 5, **params}
    fout = ""
    for poging in range(MAX_POGINGEN):
        wacht = float(2**poging)
        try:
            antwoord = sessie.post(API, data=data, timeout=60)
        except (requests.ConnectionError, requests.Timeout) as exc:
            fout = str(exc)
        else:
            retry_after = antwoord.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wacht = max(wacht, float(retry_after))
            if antwoord.status_code == 429 or antwoord.status_code >= 500:
                fout = f"HTTP {antwoord.status_code}"
            else:
                antwoord.raise_for_status()
                resultaat: dict[str, Any] = antwoord.json()
                if "error" not in resultaat:
                    return resultaat
                fout = f"{resultaat['error']['code']}: {resultaat['error']['info']}"
                if resultaat["error"]["code"] not in ("maxlag", "ratelimited"):
                    break
        if poging < MAX_POGINGEN - 1:
            time.sleep(wacht)
    raise RuntimeError(f"API-verzoek mislukt: {fout}")


def paginas(sessie: requests.Session, categorie: str) -> Iterator[dict[str, Any]]:
    """Geef titel, Wikidata-item en wikitekst van elke pagina in de categorie."""
    vervolg: dict[str, Any] = {}
    batch: dict[int, dict[str, Any]] = {}
    while True:
        resultaat = api(
            sessie,
            action="query",
            generator="categorymembers",
            gcmtitle=categorie,
            gcmtype="page",
            gcmlimit=50,
            prop="revisions|pageprops",
            ppprop="wikibase_item",
            rvprop="content",
            rvslots="main",
            **vervolg,
        )
        # Een batch kan over meerdere antwoorden verdeeld zijn: samenvoegen.
        for pagina in resultaat.get("query", {}).get("pages", []):
            batch.setdefault(pagina["pageid"], {}).update(pagina)
        if resultaat.get("batchcomplete"):
            for pagina in batch.values():
                revisies = pagina.get("revisions") or [{}]
                yield {
                    "titel": pagina["title"],
                    "item": pagina.get("pageprops", {}).get("wikibase_item", ""),
                    "tekst": revisies[0]
                    .get("slots", {})
                    .get("main", {})
                    .get("content", ""),
                }
            batch = {}
        if "continue" not in resultaat:
            return
        vervolg = resultaat["continue"]


def sjabloonnaam(sjabloon: Any) -> str:
    naam = str(sjabloon.name.strip_code()).replace("_", " ").strip()
    return re.sub(r"^(sjabloon|template):\s*", "", naam, flags=re.IGNORECASE)


def zoek_afbeeldingen(
    sessie: requests.Session, titel: str, tekst: str
) -> list[Afbeelding]:
    """Geef elke infobox op de pagina die een afbeelding heeft."""
    code = mwparserfromhell.parse(tekst)
    alle = [(sjabloonnaam(s), str(s)) for s in code.filter_templates(recursive=True)]
    boxen = [(naam, bron) for naam, bron in alle if INFOBOX_RE.match(naam)]
    if not boxen:
        # Infobox onder een afwijkende naam: probeer alle buitenste sjablonen.
        boxen = [
            (sjabloonnaam(s), str(s))
            for s in code.filter_templates(recursive=code.RECURSE_OTHERS)
        ]
    if not boxen:
        return []

    uitgewerkt = api(
        sessie,
        action="expandtemplates",
        prop="wikitext",
        title=titel,
        text="\n".join(f"@@BOX{i}@@{bron}" for i, (_, bron) in enumerate(boxen)),
        templatesandboxtitle="Sjabloon:Infobox generiek",
        templatesandboxtext=ZANDBAK,
    )["expandtemplates"]["wikitext"]

    gevonden: list[Afbeelding] = []
    delen = BOX_RE.split(uitgewerkt)  # ['', '0', tekst, '1', tekst, ...]
    for nummer, deel in zip(delen[1::2], delen[2::2], strict=True):
        for velden in ZANDBAK_RE.findall(deel):
            waarden = [waarde.strip() for waarde in velden.split("@@VELD@@")]
            if any(waarden):
                image, mainimage, *rest = waarden
                overig = "; ".join(
                    f"{p}={w}" for p, w in zip(OVERIG, rest, strict=True) if w
                )
                naam = boxen[int(nummer)][0]
                gevonden.append(Afbeelding(naam, image, mainimage, overig))
    return gevonden


def lees_csv(pad: str) -> list[dict[str, str]]:
    """Lees de CSV; ook als een spreadsheet die met ; of tab heeft opgeslagen."""
    with open(pad, newline="", encoding="utf-8-sig") as bestand:
        kop = bestand.readline()
        bestand.seek(0)
        scheiding = max(",;\t", key=kop.count)
        return [
            {k: (v or "").strip() for k, v in rij.items() if k is not None}
            for rij in csv.DictReader(bestand, delimiter=scheiding)
        ]


def bestandsnaam(waarde: str) -> str:
    """Zet een bestandsnaam in de vorm die Wikidata gebruikt."""
    naam = " ".join(html.unescape(waarde).replace("_", " ").split())
    naam = re.sub(
        r"^(bestand|file|afbeelding|image)\s*:\s*", "", naam, flags=re.IGNORECASE
    )
    return naam[:1].upper() + naam[1:]


def maak_quickstatements(invoer: str, uitvoer: str) -> int:
    rijen = lees_csv(invoer)
    if rijen and not {"wikidata", "type", "image"} <= rijen[0].keys():
        print(f"{invoer} mist kolom wikidata, type of image", file=sys.stderr)
        return 1

    verwacht = ", ".join(f"{naam.capitalize()}/{p}" for naam, p in TYPES.items())
    regels: list[str] = []
    problemen: list[str] = []
    for nummer, rij in enumerate(rijen, start=2):
        item, soort, image = rij["wikidata"], rij["type"], rij["image"]
        if not (item and soort and image):
            continue
        eigenschap = TYPES.get(soort.lower(), soort.upper())
        if eigenschap not in TYPES.values():
            problemen.append(
                f"rij {nummer} ({rij.get('pagina', item)}): ongeldig type "
                f"{soort!r}, verwacht {verwacht}"
            )
            continue
        regels.append(f'{item}\t{eigenschap}\t"{bestandsnaam(image)}"\n')

    Path(uitvoer).write_text("".join(regels), encoding="utf-8")
    print(f"Klaar: {uitvoer}, {len(regels)} van {len(rijen)} rijen", file=sys.stderr)
    for probleem in problemen:
        print(f"  LET OP  {probleem}", file=sys.stderr)
    return 1 if problemen else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Maak een CSV met de infobox-afbeeldingen van een categorie."
    )
    parser.add_argument("-c", "--categorie", default=CATEGORIE)
    parser.add_argument(
        "-o", "--uitvoer", help=f"standaard {CSV_BESTAND}, of met -q {QS_BESTAND}"
    )
    parser.add_argument("-n", "--limiet", type=int, help="stop na dit aantal pagina's")
    parser.add_argument(
        "-q",
        "--quickstatements",
        nargs="?",
        const=CSV_BESTAND,
        metavar="CSV",
        help=f"maak een QuickStatements-lijst uit de CSV (standaard {CSV_BESTAND})",
    )
    args = parser.parse_args()

    if args.quickstatements:
        if not Path(args.quickstatements).is_file():
            parser.error(f"{args.quickstatements} bestaat niet")
        return maak_quickstatements(args.quickstatements, args.uitvoer or QS_BESTAND)

    uitvoer = args.uitvoer or CSV_BESTAND
    if Path(uitvoer).is_file() and any(rij.get("type") for rij in lees_csv(uitvoer)):
        parser.error(
            f"in {uitvoer} is de kolom type al ingevuld; "
            "hernoem dat bestand of kies een andere naam met -o"
        )

    sessie = requests.Session()
    sessie.headers["User-Agent"] = USER_AGENT

    aantal = 0
    problemen: list[str] = []
    with open(uitvoer, "w", newline="", encoding="utf-8") as bestand:
        schrijver = csv.writer(bestand)
        schrijver.writerow(["pagina", "type", "wikidata", *Afbeelding._fields])
        for pagina in paginas(sessie, args.categorie):
            if args.limiet is not None and aantal >= args.limiet:
                break
            titel = pagina["titel"]
            afbeeldingen: list[Afbeelding] = []
            try:
                afbeeldingen = zoek_afbeeldingen(sessie, titel, pagina["tekst"])
                if not afbeeldingen:
                    problemen.append(f"{titel}: geen infobox met afbeelding gevonden")
            except (RuntimeError, requests.RequestException) as exc:
                problemen.append(f"{titel}: {exc}")
            for afb in afbeeldingen or [Afbeelding("", "", "", "")]:
                schrijver.writerow([titel, "", pagina["item"], *afb])
            aantal += 1
            print(f"\r{aantal} pagina's verwerkt", end="", file=sys.stderr, flush=True)

    print(f"\nKlaar: {uitvoer}", file=sys.stderr)
    for probleem in problemen:
        print(f"  LET OP  {probleem}", file=sys.stderr)
    return 1 if problemen else 0


if __name__ == "__main__":
    sys.exit(main())
