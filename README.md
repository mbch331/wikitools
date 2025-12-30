# IMDb cast parser voor Wikipedia / Wikidata

![CI](https://bitbucket.org/mbch331/imdb_cast/addon/pipelines/home.svg)

Parses IMDb cast lists and generates:

- CSV output
- Wikipedia-ready tables

Dit script parseert een lokaal opgeslagen IMDb-castpagina (HTML) en genereert:

- een **CSV-bestand** voor import in OpenRefine / Wikidata
- een **Wikipedia-compatibele casttabel** (`{{tabel cast}}`)

De volgorde van de cast blijft gelijk aan IMDb.

---

## Functionaliteit

- Extractie van:
  - naam
  - IMDb-ID
  - rol
  - alias (`(as …)`)
  - *uncredited*
- Ondersteuning voor:
  - aliassen zonder overschrijven van Wikidata-labels
  - noten voor *uncredited* en *voice*
  - hergebruik van dezelfde noot via `<ref name="…" />`
- Wikipedia-output:
  - `{{SortNaam}}` met heuristische sortkeys
  - correcte afhandeling van Nederlandse tussenvoegsels
  - `{{references|group=noot}}` indien nodig
- CSV-output:
  - geschikt voor OpenRefine
  - geen stem-/nootinformatie (bewust)

---

## Vereisten

- Python ≥ 3.10
- beautifulsoup4

Installatie:

```bash
pip install beautifulsoup4 pytest
