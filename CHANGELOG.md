# Changelog

Alle noemenswaardige wijzigingen aan dit project worden hier gedocumenteerd.

Dit project volgt geen strikt SemVer, maar houdt functionele wijzigingen overzichtelijk bij.

---

## [Unreleased]

### Added

- CSV-output geschikt voor OpenRefine
- Wikipedia-output met `{{tabel cast}}`-compatibele rijen
- Ondersteuning voor:
  - aliassen (`(as …)`)
  - uncredited-noten
  - voice-noten (alleen wiki)
- Hergebruik van noten via `<ref name="…" />`
- Automatische toevoeging van `{{references|group=noot}}`

### Changed

- IMDb-cast wordt in originele IMDb-volgorde behouden
- SortNaam-heuristiek voor Nederlandse tussenvoegsels
- Sortkeys alleen toegevoegd indien noodzakelijk

### Fixed

- Correcte parsing van IMDb nieuwe HTML-structuur
- Alias staat los van roltekst
- Cleo-achtige gevallen (één naam) zonder SortNaam
- Correcte afhandeling van:
  - `de la`
  - `van der`
  - samengestelde achternamen

---

## [0.1.0] – Eerste bruikbare versie

- HTML parsing vanuit lokaal opgeslagen IMDb-pagina
- CSV + Wikipedia-output
- Geschikt voor Wikidata/OpenRefine workflow
