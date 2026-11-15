# wikitools

Verzameling scripts voor het bewerken van Wikipedia en Wikidata, in één map met
één virtualenv.

| Script | Doel |
|---|---|
| `reffix.py` | Referenties in Wikipedia-artikelen opschonen |
| `cli.py` | Hulpcategorieën / taalcodes in citeersjablonen corrigeren (met `fixer.py`, `date_fixer.py`, `mapping.py`, …) |
| `cast.py` | IMDb-castlijst omzetten naar CSV (OpenRefine) en een `{{tabel cast}}`-tabel |
| `scrape_csfd.py` | Gegevens van CSFD scrapen (Playwright) |
| `sort.py` | Volgorde van statements op een Wikidata-item aanpassen |

## Installatie

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
playwright install chromium   # alleen nodig voor scrape_csfd.py
pre-commit install
```

## Configuratie

Alle scripts lezen `.env` in deze map. Draai de scripts daarom vanuit de hoofdmap.

```
# Wikipedia-login (reffix.py, cli.py) – naam en wachtwoord uit Special:BotPasswords
WIKI_USER=...
WIKI_PASS=...

# Wikidata-login (sort.py); valt terug op WIKI_USER/WIKI_PASS als deze ontbreken
WIKIDATA_USER=...
WIKIDATA_PASS=...

TMDB_API_KEY=...
OMDB_API_KEY=...
```

## Tests en codekwaliteit

```bash
pytest            # alle tests, zonder live HTTP-tests
pytest -m live    # alleen de live CSFD-tests
pre-commit run --all-files
```

Pre-commit draait ruff, black, mypy en pytest; Bitbucket Pipelines doet hetzelfde in CI.

## Geschiedenis

Deze repository is ontstaan uit het samenvoegen van de losse repositories
`reffix`, `hulpcat_fixer` en `imdb_cast`; hun volledige git-geschiedenis is
behouden.

## cast.py (IMDb-cast)

Het script verwerkt een lokaal opgeslagen IMDb-castpagina (HTML) en genereert:

* een CSV-bestand voor gebruik in OpenRefine / Wikidata
* een Wikipedia-compatibele casttabel voor gebruik met `{{tabel cast}}`

De volgorde van de cast blijft identiek aan die van IMDb.

### Functionaliteit

* Extractie van:

  * naam
  * IMDb-ID
  * rol
  * alias (`(as …)`)
  * *uncredited*
* Ondersteuning voor:

  * aliassen zonder overschrijven van Wikidata-labels
  * noten voor *uncredited* en *voice*
  * hergebruik van dezelfde noot via `<ref name="…" />`
* Wikipedia-uitvoer:

  * `{{SortNaam}}` met heuristische sorteersleutels
  * correcte afhandeling van Nederlandse tussenvoegsels
  * automatische toevoeging van `{{references|group=noot}}` indien nodig
* CSV-uitvoer:

  * geschikt voor OpenRefine
  * geen stem- of nootinformatie (bewuste keuze)

### Gebruik

Standaard worden zowel CSV- als Wikipedia-uitvoer gegenereerd:

```bash
python cast.py
```

Alleen CSV genereren:

```bash
python cast.py --csv
```

Alleen Wikipedia-uitvoer genereren:

```bash
python cast.py --wiki
```

Aangepaste invoer- en uitvoerbestanden:

```bash
python cast.py \
  --input snippet.html \
  --csv-out cast.csv \
  --wiki-out cast.wiki
```

### Ontwerpkeuzes

* De CSV-uitvoer bevat geen stem- of nootinformatie, omdat deze niet geschikt is voor Wikidata-import.
* Sortering gebeurt via heuristiek, gebaseerd op naamstructuur en hoofdlettergebruik.
* Redactionele keuzes (zoals hoofdcast vs. bijrollen) worden bewust niet geautomatiseerd.

## Licentie

Dit project is bedoeld als hulpmiddel voor bewerking van Wikipedia en Wikidata.
Er wordt geen officiële relatie met IMDb of CSFD geclaimd.
