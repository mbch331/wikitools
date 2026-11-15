import mwparserfromhell
import pytest

import reffix

CITE = "{{citeer web|url=https://example.org/|titel=Voorbeeld}}"


def article(infobox_ref: str, body: str) -> str:
    return (
        "{{Infobox artiest\n"
        "| naam    = Iemand\n"
        f"| invloed = [[Iemand Anders]]{infobox_ref}\n"
        "}}\n"
        f"'''Iemand''' is een artiest.\n\n{body}\n"
    )


# --- parse_input -----------------------------------------------------------


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        ("Diggy Dex", ("nl.wikipedia.org", "Diggy Dex")),
        ("  Diggy_Dex  ", ("nl.wikipedia.org", "Diggy Dex")),
        (
            "https://nl.wikipedia.org/wiki/Diggy_Dex",
            ("nl.wikipedia.org", "Diggy Dex"),
        ),
        (
            "https://nl.wikipedia.org/wiki/Caf%C3%A9_de_Paris",
            ("nl.wikipedia.org", "Café de Paris"),
        ),
        (
            "https://en.wikipedia.org/w/index.php?title=Diggy_Dex&action=edit",
            ("en.wikipedia.org", "Diggy Dex"),
        ),
    ],
)
def test_parse_input(page, expected):
    assert reffix.parse_input(page, "nl.wikipedia.org") == expected


def test_parse_input_without_title_exits():
    with pytest.raises(SystemExit):
        reffix.parse_input("https://nl.wikipedia.org/", "nl.wikipedia.org")


# --- fix_refs --------------------------------------------------------------


def test_moves_full_ref_to_first_use_in_body():
    old = article(
        f'<ref name="Sterk">{CITE}</ref>',
        'Eerste.<ref name="Sterk"/> Tweede.<ref name="Sterk" />',
    )
    new, messages, _ = reffix.fix_refs(old)

    assert '[[Iemand Anders]]<ref name="Sterk"/>\n' in new
    assert f'Eerste.<ref name="Sterk">{CITE}</ref> Tweede.<ref name="Sterk" />' in new
    assert new.count(CITE) == 1
    assert len(messages) == 1


def test_unquoted_and_spaced_name_is_matched():
    old = article(f"<ref name=Sterk>{CITE}</ref>", 'Tekst.<ref name = "Sterk" />')
    new, _, _ = reffix.fix_refs(old)

    assert f'Tekst.<ref name = "Sterk">{CITE}</ref>' in new
    assert "[[Iemand Anders]]<ref name=Sterk/>" in new


def test_ref_already_full_in_body_is_untouched():
    old = article('<ref name="Sterk"/>', f'Tekst.<ref name="Sterk">{CITE}</ref>')
    new, changes, notes = reffix.fix_refs(old)

    assert new == old
    assert changes == notes == []


def test_ref_defined_twice_is_skipped():
    old = article(
        f'<ref name="Sterk">{CITE}</ref>', f'Tekst.<ref name="Sterk">{CITE}</ref>'
    )
    new, _, notes = reffix.fix_refs(old)

    assert new == old
    assert "al volledig" in notes[0]


def test_ref_not_reused_in_body_is_skipped():
    old = article(f'<ref name="Sterk">{CITE}</ref>', "Tekst zonder bronnen.")
    new, _, notes = reffix.fix_refs(old)

    assert new == old
    assert "niet hergebruikt" in notes[0]


def test_unnamed_ref_in_infobox_is_untouched():
    old = article(f"<ref>{CITE}</ref>", "Tekst.")
    new, changes, notes = reffix.fix_refs(old)

    assert new == old
    assert changes == notes == []


def test_ref_nested_in_template_inside_infobox():
    old = article(
        f'{{{{nowrap|x<ref name="Sterk">{CITE}</ref>}}}}', 'Tekst.<ref name="Sterk"/>'
    )
    new, _, _ = reffix.fix_refs(old)

    assert f'Tekst.<ref name="Sterk">{CITE}</ref>' in new
    assert '{{nowrap|x<ref name="Sterk"/>}}' in new


def test_multiple_refs_are_all_fixed():
    old = article(
        f'<ref name="A">{CITE}</ref><ref name="B">{{{{citeer boek}}}}</ref>',
        'Een.<ref name="B"/> Twee.<ref name="A"/>',
    )
    new, messages, _ = reffix.fix_refs(old)

    assert '<ref name="A"/><ref name="B"/>' in new
    assert 'Een.<ref name="B">{{citeer boek}}</ref>' in new
    assert f'Twee.<ref name="A">{CITE}</ref>' in new
    assert len(messages) == 2


def test_page_without_infobox():
    old = 'Tekst.<ref name="Sterk"/>'
    new, _, notes = reffix.fix_refs(old)

    assert new == old
    assert notes == ["Geen infobox gevonden."]


# --- fix_duplicates ----------------------------------------------------------

V1 = "{{citeer web|url=https://a.example/|titel=A|datum=2023}}"
V2 = "{{citeer web|url=https://b.example/|titel=B|datum=2023}}"
V3 = "{{citeer web|url=https://a.example/x|titel=A|datum=2023}}"

DUPES = (
    "== Inleiding ==\n"
    f'Een.<ref name="X">{V1}</ref> Twee.<ref name="X"/>\n'
    "== Tabel ==\n"
    f'Drie.<ref name="X">{V2}</ref>\n'
    f'Vier.<ref name="X">{V3}</ref> Vijf.<ref name="X">{V1}</ref>\n'
)


def answers(*values):
    """Nep-input: geeft de antwoorden op volgorde, daarna EOF (zoals Ctrl+D)."""
    it = iter(values)

    def ask(prompt):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None

    return ask


def conflicts(text):
    return reffix.find_conflicts(mwparserfromhell.parse(text), text)


def test_find_conflicts_groups_variants():
    (conflict,) = conflicts(DUPES)

    assert conflict.name == "X"
    assert [v.contents for v in conflict.variants] == [V1, V2, V3]
    assert [o.line for o in conflict.variants[0].definitions] == [2, 5]
    assert conflict.variants[1].definitions[0].section == "Tabel"
    assert conflict.variants[1].definitions[0].context == "Drie."
    assert [o.line for o in conflict.reuses] == [2]


@pytest.mark.parametrize(
    "text",
    [
        f'<ref name="X">{V1}</ref><ref name="X">{V1}</ref>',  # identiek
        f'<ref name="X">{V1}</ref><ref name="X"> {V1}\n</ref>',  # alleen witruimte
        f'<ref name="X">{V1}</ref><ref name="X" group="n">{V2}</ref>',  # andere groep
        f'<ref name="X">{V1}</ref><ref name="Y">{V2}</ref>',  # andere naam
    ],
)
def test_no_conflict(text):
    assert conflicts(text) == []


def test_merge_all_into_first_variant():
    new, changes = reffix.fix_duplicates(DUPES, answers("", "", ""))

    assert new == (
        "== Inleiding ==\n"
        f'Een.<ref name="X">{V1}</ref> Twee.<ref name="X"/>\n'
        "== Tabel ==\n"
        'Drie.<ref name="X"/>\n'
        'Vier.<ref name="X"/> Vijf.<ref name="X"/>\n'
    )
    assert changes == ['ref "X" samengevoegd']


def test_keep_other_variant_puts_it_at_first_definition():
    new, _ = reffix.fix_duplicates(DUPES, answers("2", "", ""))

    assert f'Een.<ref name="X">{V2}</ref>' in new
    assert new.count("<ref") == 5
    assert new.count(V2) == 1
    assert V1 not in new and V3 not in new


def test_rename_variant_with_suggested_name():
    # Variant 1 houdt de naam, variant 2 hernoemen (h), variant 3 samenvoegen
    new, changes = reffix.fix_duplicates(DUPES, answers("1", "h", ""))

    assert f'Drie.<ref name="X-2">{V2}</ref>' in new
    assert 'Vier.<ref name="X"/> Vijf.<ref name="X"/>' in new
    assert changes == ['ref "X" samengevoegd', 'ref "X" deels hernoemd naar "X-2"']


def test_rename_variant_with_multiple_definitions():
    # Variant 1 (regel 2 en 5) krijgt een nieuwe naam; variant 2 houdt "X"
    new, _ = reffix.fix_duplicates(DUPES, answers("2", "Nieuw", ""))

    assert f'Een.<ref name="Nieuw">{V1}</ref> Twee.<ref name="X"/>' in new
    assert f'Drie.<ref name="X">{V2}</ref>' in new
    assert 'Vier.<ref name="X"/> Vijf.<ref name="Nieuw"/>' in new


def test_suggested_name_skips_existing_names():
    text = DUPES + 'Zes.<ref name="X-2">{{citeer boek}}</ref>\n'
    new, _ = reffix.fix_duplicates(text, answers("1", "h", ""))

    assert f'Drie.<ref name="X-3">{V2}</ref>' in new


def test_invalid_answers_are_asked_again(capsys):
    new, _ = reffix.fix_duplicates(
        DUPES, answers("9", "abc", "1", 'met"quote', "X", "Goed", "")
    )

    assert f'Drie.<ref name="Goed">{V2}</ref>' in new
    out = capsys.readouterr().out
    assert out.count("Ongeldige keuze") == 2
    assert "mag geen" in out
    assert "al in gebruik" in out


def test_skip_conflict():
    new, changes = reffix.fix_duplicates(DUPES, answers("o"))

    assert new == DUPES
    assert changes == []


def test_describe_shows_variants_and_differences():
    text = reffix.describe(conflicts(DUPES)[0])

    assert "4x gedefinieerd met 3 verschillende inhouden" in text
    assert f"[2] {V2}" in text
    assert "regel 4 (§ Tabel): Drie." in text
    assert "url:" in text and "titel:" in text
    assert "datum:" not in text  # gelijk in alle varianten


def test_template_differences_only_for_single_templates():
    variants = [reffix.Variant("{{a|x=1}}"), reffix.Variant("tekst {{a|x=2}}")]
    assert reffix.template_differences(variants) == []

    variants = [reffix.Variant("{{a|x=1|y=1}}"), reffix.Variant("{{b|x=2|y=1|z=3}}")]
    assert reffix.template_differences(variants) == [
        ("(sjabloon)", ["a", "b"]),
        ("x", ["1", "2"]),
        ("z", ["—", "3"]),
    ]


def test_duplicate_in_infobox_then_moved_to_body():
    old = article(
        f'<ref name="Sterk">{V1}</ref>', f'Tekst.<ref name="Sterk">{V2}</ref>'
    )
    text, _ = reffix.fix_duplicates(old, answers("2", ""))
    new, changes, _ = reffix.fix_refs(text)

    assert '[[Iemand Anders]]<ref name="Sterk"/>' in new
    assert f'Tekst.<ref name="Sterk">{V2}</ref>' in new
    assert changes == ['ref "Sterk" uit infobox naar tekst verplaatst']


def test_build_summary_is_truncated():
    summary = reffix.build_summary([f'ref "{i}" samengevoegd' for i in range(100)])

    assert summary.startswith(reffix.SUMMARY_PREFIX)
    assert len(summary) <= reffix.MAX_SUMMARY


# --- fix_citations -----------------------------------------------------------


def template(markup):
    return mwparserfromhell.parse(markup).filter_templates()[0]


def no_lookup(url, archive):
    raise AssertionError("geen titel opzoeken verwacht")


@pytest.mark.parametrize(
    ("markup", "languages", "expected", "lost"),
    [
        (
            "{{Citeer web|titel=Titel|datum=2020-05-05|werk=Mundo Deportivo|taal=es}}",
            {"es": "es"},
            "{{es}} Titel. ''Mundo Deportivo'' (5 mei 2020).",
            [],
        ),
        (
            "{{Citeer web|titel=Titel|taal=gd}}",
            {"gd": "Taal-gd"},
            "{{Taal-gd}} Titel.",
            [],
        ),
        (
            "{{Citeer web|titel=Titel|werk=W|taal=es-ES}}",
            {},
            "{{es}} Titel. ''W''.",
            [],
        ),
        (
            "{{Citeer web|titel=Titel|taal=nl|uitgever=Uitg|jaar=2005|maand=mei}}",
            {"nl"},
            "Titel. Uitg (mei 2005).",
            [],
        ),
        (
            "{{Citeer web|title=T|last=Jansen|first=Jan|coauthors=Piet|work=W|publisher=U"
            "|date=2 maart 2001|pages=3-4|via=Delpher|quote=Iets|format=PDF}}",
            {},
            "Jansen, Jan; Piet, T (PDF). ''W''. U (2 maart 2001). p. 3-4. Via Delpher. “Iets”",
            [],
        ),
        (
            "{{Citeer web|auteur=Jan Jansen|titel=T|bezochtdatum=2021-01-01"
            "|archiefdatum=2021-01-01|onbekend=x|leeg=}}",
            {},
            "Jan Jansen, T.",
            ["onbekend"],
        ),
        ("{{Citeer web|werk=W|datum=2020}}", {}, "''W'' (2020).", []),
        ("{{Citeer web|bezochtdatum=2020-01-01}}", {}, "", []),
    ],
)
def test_plain_citation(markup, languages, expected, lost):
    assert reffix.plain_citation(template(markup), languages) == (expected, lost)


def test_missing_url_becomes_plain_reference():
    old = (
        'Tekst.<ref name="a">{{Citeer web\n|titel=Titel\n|datum=2020-05-05\n'
        "|werk=Krant\n|taal=en\n}}</ref> Meer.<ref>{{cite web|title=T2}}</ref>"
    )
    asked = []

    def languages(codes):
        asked.append(codes)
        return {"en": "en"}

    new, changes, notes = reffix.fix_citations(
        old, ask=answers(), lookup_title=no_lookup, language_templates=languages
    )

    assert new == (
        "Tekst.<ref name=\"a\">{{en}} Titel. ''Krant'' (5 mei 2020).</ref>"
        " Meer.<ref>T2.</ref>"
    )
    assert asked == [{"en"}]
    assert changes == ["2x Citeer web zonder url omgezet naar gewone bronvermelding"]
    assert notes == []


def test_missing_url_uses_archive_url():
    old = "<ref>{{Citeer web|titel=T|archiefurl=https://web.archive.org/x|archiefdatum=2021}}</ref>"
    new, changes, _ = reffix.fix_citations(old, ask=answers(), lookup_title=no_lookup)

    assert new == (
        "<ref>{{Citeer web|url=https://web.archive.org/x|titel=T"
        "|archiefurl=https://web.archive.org/x|archiefdatum=2021}}</ref>"
    )
    assert changes == ["1x archiefurl als url gebruikt in Citeer web"]


def test_lost_parameters_are_reported():
    old = "<ref>{{Citeer web|titel=T|raar=waarde}}</ref>"
    new, _, notes = reffix.fix_citations(old, ask=answers(), lookup_title=no_lookup)

    assert new == "<ref>T.</ref>"
    assert notes == ["Regel 1: niet overgenomen: raar"]


def test_empty_citation_is_skipped():
    old = "<ref>{{Citeer web|bezochtdatum=2020-01-01}}</ref>"
    new, changes, notes = reffix.fix_citations(
        old, ask=answers(), lookup_title=no_lookup
    )

    assert new == old
    assert changes == []
    assert "Lege Citeer web" in notes[0]


@pytest.mark.parametrize(
    ("old", "expected", "notes"),
    [
        ("Tekst.<ref>{{Citeer web |url= |titel= |bezochtdatum=}}</ref> Meer.",
         "Tekst. Meer.", []),
        ("A<ref>{{Citeer web}}</ref>", "A", []),
        ("A<ref>Zie {{cite web|url=}}.</ref>", "A<ref>Zie .</ref>", []),
        ('A<ref name="x">{{Citeer web|url=}}</ref>', 'A<ref name="x"></ref>',
         ['Regel 1: ref "x" is nu leeg.']),
    ],
)  # fmt: skip
def test_citation_without_any_value_is_removed(old, expected, notes):
    new, changes, got_notes = reffix.fix_citations(
        old, ask=answers(), lookup_title=no_lookup
    )

    assert new == expected
    assert changes == ["1x lege Citeer web verwijderd"]
    assert got_notes == notes


@pytest.mark.parametrize(
    ("old", "expected"),
    [
        (
            "{{Citeer web|https://www.top40.nl/dj-otzi|titel=Top 40 - DJ Ötzi}}",
            "{{Citeer web|url=https://www.top40.nl/dj-otzi|titel=Top 40 - DJ Ötzi}}",
        ),
        (
            "{{Citeer web| //example.org/x |titel=X}}",
            "{{Citeer web|url= //example.org/x |titel=X}}",
        ),
    ],
)
def test_positional_url_gets_name(old, expected):
    new, changes, notes = reffix.fix_citations(
        old, ask=answers(), lookup_title=no_lookup
    )

    assert new == expected
    assert changes == ["1x parameternaam url toegevoegd in Citeer web"]
    assert notes == []


def test_positional_non_url_is_not_named():
    old = "{{Citeer web|Geen url|titel=X|werk=W}}"
    new, changes, _ = reffix.fix_citations(old, ask=answers(), lookup_title=no_lookup)

    assert "url=" not in new
    assert changes == ["1x Citeer web zonder url omgezet naar gewone bronvermelding"]


def test_complete_and_other_citations_are_untouched():
    old = (
        "<ref>{{Citeer web|url=https://a.example/|titel=A}}</ref>"
        "<ref>{{Citeer boek|titel=B}}</ref>"
        "<ref>{{Citeer web|URL=https://b.example/|title=B}}</ref>"
    )
    assert reffix.fix_citations(old, ask=answers(), lookup_title=no_lookup) == (
        old,
        [],
        [],
    )


def test_nested_citation_is_unwrapped():
    inner = (
        "{{Citeer web |url=https://a.example/x |titel=X"
        "|archiefurl=https://web.archive.org/web/2023/https://a.example/x"
        "|archiefdatum=2023-06-01}}"
    )
    old = (
        f"<ref>{{{{Citeer web |url={inner}s://a.example/x"
        "|archiveurl=https://web.archive.org/web/2023/https://a.example/x"
        "|archiefdatum=2023-06-01}}</ref>"
    )
    new, changes, notes = reffix.fix_citations(
        old, ask=answers(), lookup_title=no_lookup
    )

    assert new == f"<ref>{inner}</ref>"
    assert changes == ["1x geneste Citeer web rechtgezet"]
    assert notes == []


def test_nested_citation_takes_missing_and_reports_conflicting_params():
    old = (
        "{{Citeer web|url={{Citeer web|url=https://a.example/|titel=A}}"
        "|titel=B|taal=en}}"
    )
    new, _, notes = reffix.fix_citations(old, ask=answers(), lookup_title=no_lookup)

    assert new == "{{Citeer web|url=https://a.example/|titel=A|taal=en}}"
    assert notes == [
        "Geneste Citeer web: buitenste titel wijkt af, binnenste aangehouden."
    ]


URL = "https://example.org/nieuws/mooi-artikel-over-iets.html"


def found(title, info="van de pagina"):
    calls = []

    def lookup(url, archive):
        calls.append((url, archive))
        return title, info

    lookup.calls = calls
    return lookup


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("", "Gevonden Titel"),
        ("u", "Mooi artikel over iets"),
        ("Eigen | titel", "Eigen - titel"),
    ],
)
def test_missing_title_found(answer, expected):
    old = f"<ref>{{{{Citeer web|url={URL}|werk=W}}}}</ref>"
    lookup = found("Gevonden Titel")
    new, changes, _ = reffix.fix_citations(
        old, ask=answers(answer), lookup_title=lookup
    )

    assert new == f"<ref>{{{{Citeer web|url={URL}|titel={expected}|werk=W}}}}</ref>"
    assert lookup.calls == [(URL, "")]
    assert changes == ["1x ontbrekende titel aangevuld in Citeer web"]


def test_missing_title_not_found_uses_url_title(capsys):
    old = f"<ref>{{{{Citeer web|url={URL}|titel=\n|archiefurl=https://arch/}}}}</ref>"
    lookup = found(None, "HTTP 404")
    new, _, _ = reffix.fix_citations(old, ask=answers(""), lookup_title=lookup)

    assert new == (
        f"<ref>{{{{Citeer web|url={URL}|titel=Mooi artikel over iets\n"
        "|archiefurl=https://arch/}}</ref>"
    )
    assert lookup.calls == [(URL, "https://arch/")]
    out = capsys.readouterr().out
    assert "Niet gevonden: HTTP 404" in out
    assert "Uit de url:    Mooi artikel over iets" in out


def test_missing_title_multiline_template():
    old = f"<ref>{{{{Citeer web\n|url={URL}\n|werk=W\n}}}}</ref>"
    new, _, _ = reffix.fix_citations(old, ask=answers("T"), lookup_title=found(None))

    assert new == f"<ref>{{{{Citeer web\n|url={URL}\n|titel=T\n|werk=W\n}}}}</ref>"


def test_missing_title_skipped():
    old = f"<ref>{{{{Citeer web|url={URL}}}}}</ref>"
    new, changes, notes = reffix.fix_citations(
        old, ask=answers("o"), lookup_title=found("X")
    )

    assert new == old
    assert changes == []
    assert "overgeslagen" in notes[0]


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        (
            '<title>T</title><meta property="og:title" content="OG &amp; titel">',
            "OG & titel",
        ),
        ("<meta content='Omgekeerd' property='og:title'>", "Omgekeerd"),
        (
            '<meta property="og:title" content="Diggy Dex: \'Ik wil mensen verbinden\'">',
            "Diggy Dex: 'Ik wil mensen verbinden'",
        ),
        ('<title>T</title><meta name="title" content="Meta-titel">', "Meta-titel"),
        ("<TITLE>\n  Gewone   titel | Site\n</TITLE>", "Gewone titel - Site"),
        ("<title>[[a]] {{b}}</title>", "((a)) (b)"),
        ('<meta property="og:title" content=" "><title></title>', None),
        ("<html>geen titel</html>", None),
    ],
)
def test_title_from_html(page, expected):
    assert reffix.title_from_html(page) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.parool.nl/kunst/diggy-dex-in-de-voetsporen~b121c99b/",
            "Diggy dex in de voetsporen",
        ),
        ("https://a.nl/nieuws/artikel_over_iets.html", "Artikel over iets"),
        (
            "https://a.nl/doc/27bcc69c-2135-4b4f-a6f8-874651cb0d26/Annual-Report.pdf",
            "Annual Report",
        ),
        ("https://www.example.org/", "example.org"),
        ("https://a.nl/12345/678", "a.nl"),
    ],
)
def test_title_from_url(url, expected):
    assert reffix.title_from_url(url) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2020-05-05", "5 mei 2020"),
        ("2020-13-01", "2020-13-01"),
        ("5 mei 2020", "5 mei 2020"),
    ],
)
def test_dutch_date(value, expected):
    assert reffix.dutch_date(value) == expected


PARTS = "https://myprivacy.dpgmedia.nl/consent?siteKey=x&callbackUrl="


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (  # redirectUri dubbel gecodeerd, met extra parameter erachter
            PARTS
            + "https%3A%2F%2Fwww.bndestem.nl%2Fprivacy-gate%2Faccept-tcf2%3FredirectUri"
            "%3D%252Fbreda%252Fartikel%7Eafffbe7b%252F&isLoggedIn=false",
            "https://www.bndestem.nl/breda/artikel~afffbe7b/",
        ),
        (  # enkel gecodeerd, .net
            "https://myprivacy.dpgmedia.net/?siteKey=x&callbackUrl=https%3A%2F%2F"
            "www.volkskrant.nl%2Fprivacy-wall%2Faccept%3FredirectUri%3D%2Fvk%2Fnl%2F3184",
            "https://www.volkskrant.nl/vk/nl/3184",
        ),
        (  # binnen een Wayback Machine-url
            "https://web.archive.org/web/20240301151811/https://myprivacy.dpgmedia.be/"
            "consent?callbackUrl=https%3A%2F%2Fvtm.be%2Fprivacygate-confirm%3FredirectUri"
            "%3D%252Fdeadline-255%252Fbinnenkort",
            "https://web.archive.org/web/20240301151811/https://vtm.be/deadline-255/binnenkort",
        ),
        (  # trackingparameters weg, andere blijven
            PARTS
            + "https%3A%2F%2Fwww.ad.nl%2Fprivacy-gate%2Faccept%3FredirectUri%3D%252Fa"
            "%253Futm_source%253Dx%2526id%253D1%2526referrer%253Dy",
            "https://www.ad.nl/a?id=1",
        ),
        (
            PARTS + "https%3A%2F%2Fwww.ad.nl%2Fzonder-redirect",
            PARTS + "https%3A%2F%2Fwww.ad.nl%2Fzonder-redirect",
        ),
        (
            "https://myprivacy.dpgmedia.nl/consent?siteKey=x",
            "https://myprivacy.dpgmedia.nl/consent?siteKey=x",
        ),
        ("https://www.ad.nl/a?utm_source=x", "https://www.ad.nl/a?utm_source=x"),
    ],
)
def test_unwrap_myprivacy(url, expected):
    assert reffix.unwrap_myprivacy(url) == expected


def test_strip_tracking_params():
    assert (
        reffix.strip_tracking_params("https://a.nl/x?UTM_Medium=m&p=2&referer=r")
        == "https://a.nl/x?p=2"
    )


def test_missing_title_with_myprivacy_url_is_unwrapped():
    wrapped = (
        PARTS
        + "https%3A%2F%2Fwww.parool.nl%2Fprivacy-gate%3FredirectUri%3D%252Fartikel"
    )
    old = f"<ref>{{{{Citeer web|url={wrapped}|werk=Parool}}}}</ref>"
    lookup = found("Echte titel")
    new, changes, _ = reffix.fix_citations(old, ask=answers(""), lookup_title=lookup)

    assert new == (
        "<ref>{{Citeer web|url=https://www.parool.nl/artikel|titel=Echte titel"
        "|werk=Parool}}</ref>"
    )
    assert lookup.calls == [("https://www.parool.nl/artikel", "")]
    assert changes == [
        "1x myprivacy-url vervangen door artikel-url",
        "1x ontbrekende titel aangevuld in Citeer web",
    ]


def test_find_title_unwraps_myprivacy(monkeypatch):
    tried = []
    monkeypatch.setattr(
        reffix, "fetch_page_title", lambda url: (tried.append(url), ("T", ""))[1]
    )
    reffix.find_title(PARTS + "https%3A%2F%2Fwww.ad.nl%2Fx%3FredirectUri%3D%252Fa", "")

    assert tried == ["https://www.ad.nl/a"]


class FakePage:
    def __init__(self, status=200, body=b"", encoding="utf-8"):
        self.status_code = status
        self.body = body
        self.encoding = encoding

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, size):
        yield self.body


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (FakePage(body="<title>Café</title>".encode()), ("Café", "")),
        (FakePage(status=404), (None, "HTTP 404")),
        (FakePage(body=b"<p>niets</p>"), (None, "geen titel in de pagina")),
        (
            FakePage(body=b"<title>DPG Media Privacy Gate</title>"),
            (None, 'blokkade- of foutpagina "DPG Media Privacy Gate"'),
        ),
    ],
)
def test_fetch_page_title(monkeypatch, response, expected):
    monkeypatch.setattr(reffix.requests, "get", lambda *a, **k: response)
    assert reffix.fetch_page_title("https://a.nl/") == expected


def test_fetch_page_title_network_error(monkeypatch):
    def fail(*a, **k):
        raise reffix.requests.ConnectionError

    monkeypatch.setattr(reffix.requests, "get", fail)
    assert reffix.fetch_page_title("https://a.nl/") == (None, "ConnectionError")


def test_find_title_falls_back_to_archives(monkeypatch):
    tried = []
    titles = {"https://archive.org/oud/https://a.nl/x": "Uit archief"}

    def fetch(url):
        tried.append(url)
        return (titles.get(url), "" if url in titles else "HTTP 403")

    monkeypatch.setattr(reffix, "fetch_page_title", fetch)
    monkeypatch.setattr(
        reffix,
        "wayback_urls",
        lambda url: [
            f"https://archive.org/oud/{url}",
            f"https://archive.org/nieuw/{url}",
        ],
    )

    assert reffix.find_title("https://a.nl/x", "https://arch.example/x") == (
        "Uit archief",
        "via Wayback Machine; pagina zelf: HTTP 403",
    )
    assert tried == [
        "https://a.nl/x",
        "https://arch.example/x",
        "https://archive.org/oud/https://a.nl/x",
    ]


def test_find_title_nothing_found(monkeypatch):
    monkeypatch.setattr(reffix, "fetch_page_title", lambda url: (None, f"fout {url}"))
    assert reffix.find_title("https://a.nl/x", "") == (None, "fout https://a.nl/x")


# --- WikiClient / main (zonder netwerk) -------------------------------------


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    """Bootst de MediaWiki-API na en onthoudt alle aanroepen."""

    def __init__(self, content="tekst", title="Iemand", login_result="Success"):
        self.headers = {}
        self.calls = []
        self.content = content
        self.title = title
        self.login_result = login_result

    def get(self, url, params, timeout):
        self.calls.append(("GET", params))
        if params.get("meta") == "tokens":
            kind = params["type"]
            return FakeResponse({"query": {"tokens": {f"{kind}token": f"{kind}-tok"}}})
        if params.get("titles", "").startswith("Sjabloon:"):
            # En -> Taal-en; Xx bestaat niet; De is een ander sjabloon; Nl -> Iets
            redirects = {
                "Sjabloon:En": "Sjabloon:Taal-en",
                "Sjabloon:Nl": "Sjabloon:Iets",
            }
            existing = {"Sjabloon:Taal-en", "Sjabloon:De", "Sjabloon:Iets"}
            titles = [redirects.get(t, t) for t in params["titles"].split("|")]
            return FakeResponse(
                {
                    "query": {
                        "redirects": [
                            {"from": f, "to": t}
                            for f, t in redirects.items()
                            if f in params["titles"].split("|")
                        ],
                        "pages": [
                            {"title": t, "missing": t not in existing}
                            for t in dict.fromkeys(titles)
                        ],
                    }
                }
            )
        if self.content is None:
            return FakeResponse(
                {"query": {"pages": [{"title": self.title, "missing": True}]}}
            )
        return FakeResponse(
            {
                "curtimestamp": "2026-10-17T10:00:00Z",
                "query": {
                    "pages": [
                        {
                            "title": self.title,
                            "revisions": [
                                {
                                    "revid": 123,
                                    "timestamp": "2026-01-01T00:00:00Z",
                                    "slots": {"main": {"content": self.content}},
                                }
                            ],
                        }
                    ]
                },
            }
        )

    def post(self, url, data, timeout):
        self.calls.append(("POST", data))
        if data["action"] == "login":
            return FakeResponse({"login": {"result": self.login_result}})
        if data["action"] == "clientlogin":
            return FakeResponse({"clientlogin": {"status": "PASS"}})
        if data["action"] == "edit":
            return FakeResponse(
                {"edit": {"result": "Success", "oldrevid": 123, "newrevid": 124}}
            )
        return FakeResponse({"error": {"code": "unknown", "info": "?"}})

    def posts(self, action):
        return [
            data
            for method, data in self.calls
            if method == "POST" and data["action"] == action
        ]


def test_fetch():
    session = FakeSession(content="tekst", title="Diggy Dex")
    client = reffix.WikiClient("nl.wikipedia.org", session)

    page = client.fetch("Diggy_Dex")

    assert (page.title, page.text, page.revid) == ("Diggy Dex", "tekst", 123)
    assert session.calls[0][1]["titles"] == "Diggy_Dex"
    assert session.headers["User-Agent"] == reffix.USER_AGENT


def test_fetch_missing_page():
    client = reffix.WikiClient("nl.wikipedia.org", FakeSession(content=None))
    with pytest.raises(reffix.WikiError):
        client.fetch("Bestaat Niet")


def test_login_with_bot_password():
    session = FakeSession()
    reffix.WikiClient("nl.wikipedia.org", session).login("Naam@bot", "geheim")

    (login,) = session.posts("login")
    assert login["lgname"] == "Naam@bot"
    assert login["lgtoken"] == "login-tok"


def test_login_with_main_account_uses_clientlogin():
    session = FakeSession()
    reffix.WikiClient("nl.wikipedia.org", session).login("Naam", "geheim")

    assert session.posts("clientlogin")[0]["username"] == "Naam"


def test_login_failure():
    session = FakeSession(login_result="Failed")
    with pytest.raises(reffix.WikiError):
        reffix.WikiClient("nl.wikipedia.org", session).login("Naam@bot", "fout")


def test_api_error_raises():
    session = FakeSession()
    with pytest.raises(reffix.WikiError, match="unknown"):
        reffix.WikiClient("nl.wikipedia.org", session).post(action="iets")


def test_edit_sends_conflict_protection():
    session = FakeSession()
    client = reffix.WikiClient("nl.wikipedia.org", session)
    page = client.fetch("Iemand")

    client.edit(page, "nieuw", "samenvatting", minor=True)

    (edit,) = session.posts("edit")
    assert edit["text"] == "nieuw"
    assert edit["baserevid"] == "123"
    assert edit["basetimestamp"] == "2026-01-01T00:00:00Z"
    assert edit["starttimestamp"] == "2026-10-17T10:00:00Z"
    assert edit["token"] == "csrf-tok"
    assert edit["assert"] == "user"
    assert edit["minor"] == "1"


# --- fix_numeric_names -----------------------------------------------------


def test_numeric_names_get_colon():
    old = (
        'Een.<ref name="2018">{{citeer web|url=u|titel=t}}</ref> '
        'Twee.<ref name="2018" /> Drie.<ref name=7/> '
        '<ref name="2018b">x</ref><ref name="a1">y</ref>'
    )
    new, changes, notes = reffix.fix_numeric_names(old)

    assert new == (
        'Een.<ref name=":2018">{{citeer web|url=u|titel=t}}</ref> '
        'Twee.<ref name=":2018" /> Drie.<ref name=":7"/> '
        '<ref name="2018b">x</ref><ref name="a1">y</ref>'
    )
    assert changes == [
        'ref "2018" hernoemd naar ":2018"',
        'ref "7" hernoemd naar ":7"',
    ]
    assert notes == []


def test_numeric_name_skipped_when_new_name_exists():
    old = '<ref name="1">a</ref><ref name="1"/><ref name=":1">b</ref>'
    new, changes, notes = reffix.fix_numeric_names(old)

    assert new == old
    assert changes == []
    assert notes == ['"1": de naam ":1" bestaat al, overgeslagen.']


def test_no_numeric_names():
    old = '<ref name="geschiedenis">a</ref><ref>b</ref>'
    assert reffix.fix_numeric_names(old) == (old, [], [])


# --- fix_archive_params ----------------------------------------------------

WB = "https://web.archive.org/web/20221115081715/https://a.example/x"


@pytest.mark.parametrize(
    ("old", "expected", "change"),
    [
        (
            f"{{{{Citeer web |url={WB} |titel=T |archiefdatum=2022-11-15}}}}",
            f"{{{{Citeer web |url=https://a.example/x |archiefurl={WB} |titel=T "
            "|archiefdatum=2022-11-15}}",
            "1x archief-url van url naar archiefurl verplaatst",
        ),
        (
            f"{{{{Citeer web|url=https://a.example/x|archiefurl={WB}|titel=T}}}}",
            f"{{{{Citeer web|url=https://a.example/x|archiefurl={WB}"
            "|archiefdatum=2022-11-15|titel=T}}",
            "1x archiefdatum uit archiefurl aangevuld",
        ),
        (
            "{{cite web|url=u|archive-url=https://web.archive.org/web/2019id_/"
            "a.example/y|archivedate=|titel=T}}",
            "{{cite web|url=u|archive-url=https://web.archive.org/web/2019id_/"
            "a.example/y|archivedate=|titel=T}}",
            None,
        ),
        (
            "{{cite web|url=u|archive-url=https://web.archive.org/web/20190102id_/"
            "a.example/y|archivedate=|titel=T}}",
            "{{cite web|url=u|archive-url=https://web.archive.org/web/20190102id_/"
            "a.example/y|archivedate=2019-01-02|titel=T}}",
            "1x archiefdatum uit archiefurl aangevuld",
        ),
    ],
)
def test_archive_params_completed(old, expected, change):
    new, changes, _ = reffix.fix_archive_params(old)

    assert new == expected
    assert changes == ([change] if change else [])


def test_wayback_parts():
    assert reffix.wayback_parts(WB) == ("2022-11-15", "https://a.example/x")
    assert reffix.wayback_parts("https://web.archive.org/web/20190102id_/a.b/c") == (
        "2019-01-02",
        "http://a.b/c",
    )
    assert reffix.wayback_parts("https://a.example/x") is None


@pytest.mark.parametrize(
    ("text", "note"),
    [
        ("{{Citeer web|url=https://a.example/|titel=T|archiefdatum=2020-01-01}}",
         "Regel 1: archiefdatum zonder archiefurl."),
        ("{{Citeer web|url=u|titel=T|archiefurl=https://webcitation.org/abc}}",
         "Regel 1: archiefurl zonder archiefdatum."),
    ],
)  # fmt: skip
def test_archive_params_not_fixable_are_reported(text, note):
    assert reffix.fix_archive_params(text) == (text, [], [note])


def wayback(result):
    calls = []

    def lookup(url, date):
        calls.append((url, date))
        if isinstance(result, Exception):
            raise result
        return result

    lookup.calls = calls
    return lookup


SNAP = ("https://web.archive.org/web/20230502101010/https://a.example/x", "2023-05-02")


@pytest.mark.parametrize(
    ("old", "lookup_args", "expected", "change"),
    [
        (  # archive.today als url, lange vorm met punten
            "{{Citeer web|url=https://archive.ph/2023.05.01-123456/https://a.example/x"
            "|titel=T}}",
            ("https://a.example/x", "2023-05-01"),
            f"{{{{Citeer web|url=https://a.example/x|archiefurl={SNAP[0]}"
            "|archiefdatum=2023-05-02|titel=T}}",
            "1x archive.today vervangen door Wayback Machine",
        ),
        (  # archive.today als archiefurl, korte link: url en archiefdatum gebruiken
            "{{Citeer web|url=https://a.example/x|titel=T"
            "|archiefurl=https://archive.is/AbC12|archiefdatum=2023-05-01}}",
            ("https://a.example/x", "2023-05-01"),
            f"{{{{Citeer web|url=https://a.example/x|titel=T|archiefurl={SNAP[0]}"
            "|archiefdatum=2023-05-02}}",
            "1x archive.today vervangen door Wayback Machine",
        ),
        (  # lange vorm zonder punten, zonder schema in het origineel
            "{{Citeer web|url=u|titel=T"
            "|archive-url=https://archive.today/20230501123456/a.example/x}}",
            ("http://a.example/x", "2023-05-01"),
            f"{{{{Citeer web|url=u|titel=T|archive-url={SNAP[0]}"
            "|archiefdatum=2023-05-02}}",
            "1x archive.today vervangen door Wayback Machine",
        ),
    ],
)
def test_archive_today_replaced_by_wayback(old, lookup_args, expected, change):
    lookup = wayback(SNAP)
    new, changes, notes = reffix.fix_archive_params(old, lookup_wayback=lookup)

    assert lookup.calls == [lookup_args]
    assert new == expected
    assert changes == [change]
    assert notes == []


def test_archive_today_removed_without_wayback():
    old = (
        "{{Citeer web|url=https://a.example/x|titel=T"
        "|archiefurl=https://archive.ph/AbC12|archiefdatum=2023-05-01}}"
    )
    new, changes, _ = reffix.fix_archive_params(old, lookup_wayback=wayback(None))

    assert new == "{{Citeer web|url=https://a.example/x|titel=T}}"
    assert changes == ["1x archive.today-link verwijderd (geen Wayback-kopie)"]


def test_archive_today_url_with_other_archive_needs_no_lookup():
    old = (
        "{{Citeer web|url=https://archive.ph/2023.05.01-123456/https://a.example/x"
        f"|titel=T|archiefurl={WB}|archiefdatum=2022-11-15}}}}"
    )
    lookup = wayback(SNAP)
    new, changes, _ = reffix.fix_archive_params(old, lookup_wayback=lookup)

    assert lookup.calls == []
    assert new.startswith("{{Citeer web|url=https://a.example/x|")
    assert WB in new


@pytest.mark.parametrize(
    ("old", "lookup", "note"),
    [
        ("{{Citeer web|url=https://archive.ph/AbC12|titel=T}}", wayback(SNAP),
         "Regel 1: korte archive.today-link als url, overgeslagen."),
        ("{{Citeer web|url=u|titel=T|archiefurl=https://archive.ph/AbC12}}",
         wayback(reffix.requests.ConnectionError()),
         "Regel 1: Wayback Machine niet bereikbaar (ConnectionError)."),
    ],
)  # fmt: skip
def test_archive_today_not_fixable(old, lookup, note):
    assert reffix.fix_archive_params(old, lookup_wayback=lookup) == (old, [], [note])


class WaybackResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            {"archived_snapshots": {"closest": {"status": "200", "available": True,
             "url": "http://web.archive.org/web/20221115081722/https://a.example/x",
             "timestamp": "20221115081722"}}},
            ("https://web.archive.org/web/20221115081722/https://a.example/x",
             "2022-11-15"),
        ),
        ({"archived_snapshots": {}}, None),
        ({"archived_snapshots": {"closest": {"status": "404", "available": True,
          "url": "http://web.archive.org/web/2022/https://a.example/x"}}}, None),
    ],
)  # fmt: skip
def test_find_wayback(monkeypatch, data, expected):
    calls = []

    def fake_get(url, params, **kwargs):
        calls.append(params)
        return WaybackResponse(data)

    monkeypatch.setattr(reffix.requests, "get", fake_get)

    assert reffix.find_wayback("https://a.example/x", "2022-11-15") == expected
    assert calls == [{"url": "https://a.example/x", "timestamp": "20221115"}]


def test_complete_archive_params_untouched():
    text = f"{{{{Citeer web|url=u|titel=T|archiefurl={WB}|archiefdatum=2022}}}}"
    assert reffix.fix_archive_params(text) == (text, [], [])


# --- fix_journal_dates -----------------------------------------------------


@pytest.mark.parametrize(
    ("old", "expected"),
    [
        (
            "{{Citeer tijdschrift |titel=T|tijdschrift=S|jaar=2009|volume=85}}",
            "{{Citeer tijdschrift |titel=T|tijdschrift=S|datum=2009|volume=85}}",
        ),
        (
            "{{ref tijdschrift|titel=T| year = 2009 |datum=}}",
            "{{ref tijdschrift|titel=T| datum = 2009 }}",
        ),
        (
            "{{Cite magazine|titel=T|date=|jaar=|year=2001}}",
            "{{Cite magazine|titel=T|jaar=|datum=2001}}",
        ),
    ],
)
def test_journal_year_becomes_date(old, expected):
    new, changes, notes = reffix.fix_journal_dates(old)

    assert new == expected
    assert changes == ["1x jaar vervangen door datum in Citeer tijdschrift"]
    assert notes == []


@pytest.mark.parametrize(
    "text",
    [
        "{{Citeer tijdschrift|titel=T|datum=2009-01-01|jaar=2009}}",
        "{{Citeer tijdschrift|titel=T|date=2009}}",
        "{{Citeer tijdschrift|titel=T|jaar=}}",
        "{{Citeer boek|titel=T|jaar=2009}}",
    ],
)
def test_journal_dates_untouched(text):
    assert reffix.fix_journal_dates(text) == (text, [], [])


# --- fix_empty_refs --------------------------------------------------------


def test_empty_refs_are_removed():
    old = (
        'A.<ref /> B.<ref/> C.<ref></ref> D.<ref group="noot" /> '
        'E.<ref name="x"/> F.<ref>bron</ref>'
    )
    new, changes, notes = reffix.fix_empty_refs(old)

    assert new == 'A. B. C. D. E.<ref name="x"/> F.<ref>bron</ref>'
    assert changes == ["4x lege ref verwijderd"]
    assert notes == []


def test_no_empty_refs():
    old = '<ref name="x">a</ref><ref name="x"/>'
    assert reffix.fix_empty_refs(old) == (old, [], [])


# --- fix_nested_refs -------------------------------------------------------


@pytest.mark.parametrize(
    ("old", "expected"),
    [
        (
            '<ref group="kleine-letter">Noot [[A|B]].{{Sfn|P|2000|p=1}}</ref>',
            "{{Efn|Noot [[A|B]].{{Sfn|P|2000|p=1}}}}",
        ),
        (
            '<ref group="kleine-letter" name="n">x = y<ref>bron</ref></ref>',
            "{{Efn|1=x = y<ref>bron</ref>|name=n}}",
        ),
        (
            '<ref group="noot">a | b{{efn|c}}</ref>',
            "{{#tag:ref|a {{!}} b{{efn|c}}|group=noot}}",
        ),
        (
            '<ref name="x">Zie {{sfn|P|2000}}</ref>',
            "{{#tag:ref|Zie {{sfn|P|2000}}|name=x}}",
        ),
    ],
)
def test_nested_ref_becomes_template(old, expected):
    new, changes, notes = reffix.fix_nested_refs(old)

    assert new == expected
    assert len(changes) == 1
    assert notes == []


@pytest.mark.parametrize(
    "text",
    [
        '<ref group="kleine-letter">Noot {{Lang|de|x}}.</ref>',
        "<ref>{{Citeer web|url=u|titel=t}}</ref>",
        '<ref name="x"/>{{efn|a{{sfn|P|2000}}}}',
    ],
)
def test_refs_without_nested_ref_are_untouched(text):
    assert reffix.fix_nested_refs(text) == (text, [], [])


@pytest.mark.parametrize(
    ("old", "expected"),
    [
        (
            "<ref>[https://nos.nl/a-b-n<ref>{{Citeer web|url=https://nos.nl/a-b-nooit.html"
            "|titel=T}}</ref>]</ref> x",
            "<ref>{{Citeer web|url=https://nos.nl/a-b-nooit.html|titel=T}}</ref> x",
        ),
        (
            '<ref name="a"><ref>{{Citeer web|url=u|titel=t}}</ref></ref>',
            '<ref name="a">{{Citeer web|url=u|titel=t}}</ref>',
        ),
        (
            '<ref>[https://x.nl/<ref name="b">{{Citeer web|url=https://x.nl/y|titel=t}}'
            "</ref>]</ref>",
            '<ref name="b">{{Citeer web|url=https://x.nl/y|titel=t}}</ref>',
        ),
    ],
)
def test_doubled_ref_keeps_inner(old, expected):
    new, changes, notes = reffix.fix_nested_refs(old)

    assert new == expected
    assert changes == ["dubbele ref opgeschoond"]
    assert notes == []


def test_ref_with_other_url_is_not_doubled():
    old = "<ref>[https://ander.nl<ref>{{Citeer web|url=https://x.nl|titel=t}}</ref>]</ref>"
    new, changes, _ = reffix.fix_nested_refs(old)

    assert changes == ["ref met geneste ref omgezet naar {{#tag:ref}}"]


def test_nested_ref_with_braces_in_text_is_reported():
    old = "<ref>a }} b<ref>c</ref></ref>"
    new, changes, notes = reffix.fix_nested_refs(old)

    assert new == old
    assert changes == []
    assert "regel 1" in notes[0]


# --- fix_missing_groups ----------------------------------------------------


def test_efn_group_added_in_appendix_after_references():
    old = (
        "Tekst{{efn|Noot.<ref>bron</ref>}}.\n\n"
        "{{Appendix|2=\n----\n{{References}}\n}}\n{{Commonscat|X}}"
    )
    new, changes, notes = reffix.fix_missing_groups(old)

    assert new == (
        "Tekst{{efn|Noot.<ref>bron</ref>}}.\n\n"
        "{{Appendix|2=\n----\n{{References}}\n"
        "{{References|group=kleine-letter}}\n}}\n{{Commonscat|X}}"
    )
    assert changes == ['referentielijst voor groep "kleine-letter" toegevoegd']
    assert notes == []


def test_ref_groups_added_after_main_list_without_appendix():
    old = (
        'A<ref group="noot">x</ref> B<ref group=bron>y</ref>\n'
        "== Bronnen ==\n{{Reflist|2}}\n[[Categorie:X]]"
    )
    new, changes, _ = reffix.fix_missing_groups(old)

    assert new.endswith(
        "{{Reflist|2}}\n{{Reflist|group=noot}}\n{{Reflist|group=bron}}"
        "\n[[Categorie:X]]"
    )
    assert len(changes) == 2


def test_appendix_without_list_gets_group_at_end():
    old = "A{{Efn|x}}\n{{Appendix|2=\n<references/>\n}}\n{{Appendix|noten|2=Tekst\n}}"
    new, _, _ = reffix.fix_missing_groups(old)

    assert new == (
        "A{{Efn|x}}\n{{Appendix|2=\n<references/>\n"
        "{{References|group=kleine-letter}}\n}}\n{{Appendix|noten|2=Tekst\n}}"
    )

    old = "A{{efn|x}}\n{{Appendix|2=\n----\n}}"
    new, _, _ = reffix.fix_missing_groups(old)
    assert (
        new == "A{{efn|x}}\n{{Appendix|2=\n----\n{{References|group=kleine-letter}}\n}}"
    )


@pytest.mark.parametrize(
    "text",
    [
        "A{{efn|x}}\n{{References}}\n{{Notelist}}",
        'A<ref group="noot">x</ref>\n<references group="noot" />',
        'A<ref group=noot>x</ref>\n{{References|group="noot"}}',
        "A{{efn|x}}\n{{Referenties|group=kleine-letter}}",
        "A<ref>x</ref>\n{{References}}",
    ],
)
def test_groups_with_list_are_untouched(text):
    assert reffix.fix_missing_groups(text) == (text, [], [])


@pytest.mark.parametrize("appendix", ["{{Appendix}}", "{{Appendix|2= }}"])
def test_empty_appendix_gets_references_and_group(appendix):
    old = f"A<ref>b</ref>{{{{efn|x}}}}\n{appendix}\n{{{{Commonscat|X}}}}"
    new, changes, notes = reffix.fix_missing_groups(old)

    assert new == (
        "A<ref>b</ref>{{efn|x}}\n{{Appendix|2=\n{{References}}\n"
        "{{References|group=kleine-letter}}\n}}\n{{Commonscat|X}}"
    )
    assert changes == ['referentielijst voor groep "kleine-letter" toegevoegd']
    assert notes == []


def test_group_without_any_list_is_reported():
    old = "A{{efn|x}}"
    new, changes, notes = reffix.fix_missing_groups(old)

    assert new == old
    assert changes == []
    assert "kleine-letter" in notes[0]


# --- main -------------------------------------------------------------------

FIXABLE = article(f'<ref name="Sterk">{CITE}</ref>', 'Tekst.<ref name="Sterk"/>')


@pytest.fixture
def run(monkeypatch):
    """Draai main() met een nep-API; geeft de FakeSession terug."""
    monkeypatch.setenv("WIKI_USER", "Naam@bot")
    monkeypatch.setenv("WIKI_PASS", "geheim")
    monkeypatch.setattr(reffix, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(reffix, "find_title", lambda url, archive: (None, "test"))

    fake_input = answers

    def _run(argv, content=FIXABLE, answers=()):
        session = FakeSession(content=content)
        monkeypatch.setattr(reffix.requests, "Session", lambda: session)
        monkeypatch.setattr("builtins.input", fake_input(*answers))
        monkeypatch.setattr("sys.argv", ["reffix.py", *argv])
        reffix.main()
        return session

    return _run


def test_main_prompts_for_page_and_saves_after_confirmation(run, capsys):
    session = run([], answers=["Iemand", "j"])

    (edit,) = session.posts("edit")
    assert edit["text"] == reffix.fix_refs(FIXABLE)[0]
    assert edit["summary"] == reffix.build_summary(
        ['ref "Sterk" uit infobox naar tekst verplaatst']
    )
    assert "diff=124&oldid=123" in capsys.readouterr().out


def test_main_declined_does_not_login(run):
    session = run(["Iemand"], answers=["n"])

    assert session.posts("login") == []
    assert session.posts("edit") == []


def test_main_yes_saves_without_question(run):
    session = run(["Iemand", "-y", "-m", "Eigen samenvatting"])

    assert session.posts("edit")[0]["summary"] == "Eigen samenvatting"


def test_main_dry_run_writes_output_only(run, tmp_path, capsys):
    output = tmp_path / "out.wiki"
    session = run(["Iemand", "--dry-run", "-o", str(output)])

    assert output.read_text(encoding="utf-8") == reffix.fix_refs(FIXABLE)[0]
    assert session.posts("login") == []
    assert "Dry run" in capsys.readouterr().out


def test_main_no_changes(run, capsys):
    session = run(["Iemand", "-y"], content="Geen infobox.")

    assert session.posts("edit") == []
    assert "Geen wijzigingen nodig" in capsys.readouterr().out


def test_main_missing_credentials(run, monkeypatch):
    monkeypatch.delenv("WIKI_PASS")
    with pytest.raises(SystemExit, match="WIKI_PASS"):
        run(["Iemand", "-y"])


def test_main_resolves_duplicates(run):
    session = run(["Iemand", "-y"], content=DUPES, answers=["1", "h", ""])

    (edit,) = session.posts("edit")
    assert '<ref name="X-2">' in edit["text"]
    assert 'deels hernoemd naar "X-2"' in edit["summary"]


def test_main_abort_during_questions(run):
    with pytest.raises(SystemExit, match="Afgebroken"):
        run(["Iemand"], content=DUPES, answers=[])


def test_language_templates():
    session = FakeSession()
    client = reffix.WikiClient("nl.wikipedia.org", session)

    assert client.language_templates({"en", "xx", "de", "nl"}) == {
        "en": "en",
        "xx": "xx",
        "de": "Taal-de",
        "nl": "Taal-nl",
    }
    assert session.calls[0][1]["redirects"] == "1"


def test_main_fixes_citations(run):
    content = "<ref>{{Citeer web|titel=T|werk=W|taal=en}}</ref>"
    session = run(["Iemand", "-y"], content=content)

    (edit,) = session.posts("edit")
    assert edit["text"] == "<ref>{{en}} T. ''W''.</ref>"
    assert "omgezet naar gewone bronvermelding" in edit["summary"]


def test_main_fixes_numeric_names(run):
    content = 'Tekst.<ref name="2018">bron</ref> Meer.<ref name="2018"/>'
    session = run(["Iemand", "-y"], content=content)

    (edit,) = session.posts("edit")
    assert edit["text"] == 'Tekst.<ref name=":2018">bron</ref> Meer.<ref name=":2018"/>'
    assert 'ref "2018" hernoemd naar ":2018"' in edit["summary"]


# --- bijkomend: Engelse citeersjablonen --------------------------------------


def test_rename_cite_templates():
    old = (
        "{{Cite web|url=a|titel=b}}{{cite_news |url=c}}{{ Cite book\n|titel=d}}"
        "{{Cite journal}}{{Cite webcam|x}}{{Citeer web|url=e}}{{cite web|url=f}}"
    )
    new, changes = reffix.rename_cite_templates(old)

    assert new == (
        "{{Citeer web|url=a|titel=b}}{{Citeer nieuws |url=c}}{{Citeer boek\n|titel=d}}"
        "{{Citeer journal}}{{Cite webcam|x}}{{Citeer web|url=e}}{{Citeer web|url=f}}"
    )
    assert changes == [
        "2x {{Cite web}} hernoemd naar {{Citeer web}}",
        "1x {{Cite news}} hernoemd naar {{Citeer nieuws}}",
        "1x {{Cite book}} hernoemd naar {{Citeer boek}}",
        "1x {{Cite journal}} hernoemd naar {{Citeer journal}}",
    ]


def test_main_cite_rename_alone_is_no_edit(run, capsys):
    session = run(["Iemand", "-y"], content="A<ref>{{Cite web|url=u|titel=t}}</ref>")

    assert session.posts("edit") == []
    assert "Geen wijzigingen nodig" in capsys.readouterr().out


def test_main_cite_rename_comes_along(run):
    content = 'A<ref name="1">{{Cite web|url=u|titel=t}}</ref>'
    session = run(["Iemand", "-y"], content=content)

    (edit,) = session.posts("edit")
    assert edit["text"] == 'A<ref name=":1">{{Citeer web|url=u|titel=t}}</ref>'
    assert "{{Cite web}} hernoemd naar {{Citeer web}}" in edit["summary"]


@pytest.mark.parametrize(
    "content",
    ["{{Schrijfwedstrijd}}\n" + FIXABLE, FIXABLE + "{{schrijfwedstrijd|2026}}"],
)
def test_main_skips_page_with_schrijfwedstrijd(run, capsys, content):
    session = run(["Iemand", "-y"], content=content)

    assert session.posts("edit") == []
    assert "Overgeslagen: {{" in capsys.readouterr().out


def test_skip_template():
    assert reffix.skip_template("a {{ Schrijfwedstrijd |x}}") == "Schrijfwedstrijd"
    assert reffix.skip_template("{{Schrijfwedstrijden}} {{Citeer web}}") is None
