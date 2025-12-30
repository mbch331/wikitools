# IMDb cast parser voor Wikipedia / Wikidata

Dit project parseert IMDb-castlijsten en genereert:

* CSV-uitvoer
* Wikipedia-klare tabellen

Het script verwerkt een lokaal opgeslagen IMDb-castpagina (HTML) en genereert:

* een CSV-bestand voor gebruik in OpenRefine / Wikidata
* een Wikipedia-compatibele casttabel voor gebruik met `{{tabel cast}}`

De volgorde van de cast blijft identiek aan die van IMDb.

## Functionaliteit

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

## Vereisten

* Python ≥ 3.10
* beautifulsoup4

## Installatie

Clone de repository en installeer de afhankelijkheden:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Gebruik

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

## Tests

Dit project bevat unit tests voor de naamverwerkingslogica.

Tests uitvoeren:

```bash
pytest
```

## Codekwaliteit

Voor consistente codekwaliteit worden de volgende tools gebruikt:

* black – automatische code-opmaak
* ruff – linting
* pytest – tests

Deze tools worden lokaal gebruikt via pre-commit en automatisch uitgevoerd in CI.

## Continuous Integration

Dit project gebruikt Bitbucket Pipelines voor continuous integration.

Bij elke commit worden automatisch:

* unit tests uitgevoerd (`pytest`)
* codekwaliteit gecontroleerd (`ruff`, `black`)

CI-statusbadges zijn niet beschikbaar voor private Bitbucket-repositories.

## Ontwerpkeuzes

* De CSV-uitvoer bevat geen stem- of nootinformatie, omdat deze niet geschikt is voor Wikidata-import.
* Sortering gebeurt via heuristiek, gebaseerd op naamstructuur en hoofdlettergebruik.
* Redactionele keuzes (zoals hoofdcast vs. bijrollen) worden bewust niet geautomatiseerd.

## Licentie

Dit project is bedoeld als hulpmiddel voor bewerking van Wikipedia en Wikidata.
Er wordt geen officiële relatie met IMDb geclaimd.
