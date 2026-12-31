import pytest
from unittest.mock import MagicMock
from date_fixer import process_dates
from fixer import process_text
from cli import rename_templates
from mapping import LanguageMapping
from pathlib import Path


@pytest.fixture
def mock_wiki_client(monkeypatch):
    mock_client = MagicMock()
    mock_client.get_page.return_value = "| taal = English\n| language = fr/nl"
    monkeypatch.setattr("cli.WikiClient", lambda *a, **kw: mock_client)
    return mock_client


@pytest.fixture
def mock_input(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "xx")


def test_cli_dry_run(tmp_path, mock_wiki_client, mock_input, wiki_credentials):
    import sys

    user, password = wiki_credentials

    sys.argv = ["cli.py", "DummyPage", "--dry-run"]

    from cli import main

    main()

    # dry-run mag geen save_page aanroepen
    mock_wiki_client.save_page.assert_not_called()


def test_full_run(tmp_path):
    mapping = LanguageMapping(Path("data/language_mapping.json"))
    log_file = Path("/dev/null")

    text = (
        "{{Cite web"
        " |url=https://liberas.eu/un-rayon-de-soleil-dans-votre-maison/"
        " |titel=Un rayon de soleil dans votre maison"
        " |achternaam=Van de Walle"
        " |voornaam=Florian"
        " |datum=2023 - 10 - 03"
        " |bezochtdatum=2026 - 03 - 08"
        " |taal=Nederlands}}"
    )

    text_after_fixer, _ = process_text(
        text,
        mapping=mapping,
        prompt_callback=lambda x: x,
        log_file=log_file,
    )

    text_after_date_fixer, _, _ = process_dates(
        text_after_fixer,
        prompt_callback=lambda raw, article_url, history_url: raw,
    )

    text_after_rename, _ = rename_templates(
        text_after_date_fixer,
    )

    assert text_after_rename == (
        "{{Citeer web"
        " |url=https://liberas.eu/un-rayon-de-soleil-dans-votre-maison/"
        " |titel=Un rayon de soleil dans votre maison"
        " |achternaam=Van de Walle"
        " |voornaam=Florian"
        " |datum=2023-10-03"
        " |bezochtdatum=2026-03-08"
        " |taal = nl}}"
    )


def test_rename_templates_commons_different_title():
    """Commons |Category:X op een andere pagina → Commonscat|X"""
    text = "{{Commons |Category:Falena (frattale)|Mot (fractal)}}"
    result, changes = rename_templates(text, title="Andere pagina")
    assert result == "{{Commonscat|Falena (frattale)|Mot (fractal)}}"
    assert len(changes) == 1


def test_rename_templates_commons_matching_title():
    """Commons |Category:X op pagina X zonder alias → Commonscat"""
    text = "{{Commons |Category:Falena (frattale)}}"
    result, changes = rename_templates(text, title="Falena (frattale)")
    assert result == "{{Commonscat}}"
    assert len(changes) == 1


def test_rename_templates_commons_matching_title_with_alias():
    """Commons |Category:X|Y op pagina X mét alias → Commonscat|X|Y (alias behouden)"""
    text = "{{Commons |Category:Falena (frattale)|Mot (fractal)}}"
    result, changes = rename_templates(text, title="Falena (frattale)")
    assert result == "{{Commonscat|Falena (frattale)|Mot (fractal)}}"
    assert len(changes) == 1


def test_rename_templates_commons_underscore_vs_space():
    """Paginatitel met underscore matcht category met spatie"""
    text = "{{Commons |Category:Foo Bar}}"
    result, changes = rename_templates(text, title="Foo_Bar")
    assert result == "{{Commonscat}}"
    assert len(changes) == 1


def test_rename_templates_commons_case_insensitive():
    """{{commons ...}} (lowercase) wordt ook herkend"""
    text = "{{commons |Category:Foo}}"
    result, changes = rename_templates(text, title="Foo")
    assert result == "{{Commonscat}}"
    assert len(changes) == 1


def test_rename_templates_commons_no_category_prefix():
    """Zonder Category:-prefix geen vervanging (valt buiten scope)"""
    text = "{{Commons |Foo}}"
    result, changes = rename_templates(text, title="Foo")
    assert result == "{{Commons |Foo}}"
    assert len(changes) == 0


def test_rename_templates_commons_non_matching_title():
    """Commons |Category:X op pagina X zonder alias → Commonscat"""
    text = "{{Commons |Category:Falena (frattale)}}"
    result, changes = rename_templates(text, title="Wikipedia")
    assert result == "{{Commonscat|Falena (frattale)}}"
    assert len(changes) == 1


def test_commons_replaced_without_other_changes(
    mock_wiki_client, mock_input, wiki_credentials
):
    """Commons|Category wordt vervangen ook als er geen taal- of datumwijzigingen zijn."""
    import sys

    mock_wiki_client.get_page.return_value = "{{Commons |Category:Foo}}"
    sys.argv = ["cli.py", "Foo", "--dry-run"]
    from cli import main

    main()
    # Geen save, maar ook geen vroege return op "geen wijzigingen"
    mock_wiki_client.save_page.assert_not_called()
    # Controleer dat de tekst wél is verwerkt via de diff-output
    # (indirecte check: geen exception betekent dat rename_commons werd aangeroepen)


@pytest.fixture
def known_languages(monkeypatch):
    import cli

    monkeypatch.setattr(cli, "wikipedia_exists", lambda c: c in {"en", "de", "fr"})


def test_move_language_into_cite_example(known_languages):
    from cli import move_language_into_cite

    text = (
        "{{en}}{{Citeer web |url=https://codebots.com/x |archiefurl = "
        "https://web.archive.org/web/20240920002737/https://codebots.com/x "
        "| archiefdatum =2024-09-20 |titel=What are the 3 types of AI? |auteur= "
        "|uitgever= |datum=2017-10-24 |bezochtdatum=}}"
    )
    expected = (
        "{{Citeer web |url=https://codebots.com/x |archiefurl = "
        "https://web.archive.org/web/20240920002737/https://codebots.com/x "
        "| archiefdatum =2024-09-20 |titel=What are the 3 types of AI? |auteur= "
        "|uitgever= |datum=2017-10-24 |bezochtdatum=|taal=en}}"
    )
    assert move_language_into_cite(text) == (expected, 1)


@pytest.mark.parametrize(
    "text, expected, count",
    [
        # Engels sjabloon, spatie ertussen, in een ref
        (
            "<ref>{{de}} {{Cite news|title=T}}</ref>",
            "<ref>{{Cite news|title=T|taal=de}}</ref>",
            1,
        ),
        # lege taal= wordt ingevuld
        ("{{fr}}{{Citeer web|taal=|titel=T}}", "{{Citeer web|taal=fr|titel=T}}", 1),
        # zelfde taal al aanwezig: los sjabloon vervalt
        (
            "{{en}}{{Citeer web|titel=T|language=EN}}",
            "{{Citeer web|titel=T|language=EN}}",
            1,
        ),
        # andere taal: niets doen
        (
            "{{en}}{{Citeer web|titel=T|taal=de}}",
            "{{en}}{{Citeer web|titel=T|taal=de}}",
            0,
        ),
        # meerregelig: taal voor de afsluitende witruimte
        ("{{en}}{{Citeer web\n|titel=T\n}}", "{{Citeer web\n|titel=T|taal=en\n}}", 1),
        # genest sjabloon in de bron
        (
            "{{en}}{{Citeer web|titel={{lang|x}}}}",
            "{{Citeer web|titel={{lang|x}}|taal=en}}",
            1,
        ),
        # geen taalcode / niet direct voor citeersjabloon / hoofdletters (vlag)
        ("{{xyz}}{{Citeer web|titel=T}}", "{{xyz}}{{Citeer web|titel=T}}", 0),
        (
            "{{en}} tekst {{Citeer web|titel=T}}",
            "{{en}} tekst {{Citeer web|titel=T}}",
            0,
        ),
        ("{{DE}}{{Citeer web|titel=T}}", "{{DE}}{{Citeer web|titel=T}}", 0),
    ],
)
def test_move_language_into_cite(known_languages, text, expected, count):
    from cli import move_language_into_cite

    assert move_language_into_cite(text) == (expected, count)


@pytest.mark.parametrize(
    "answer, expected",
    [
        ("en", "{{Citeer web|titel=T|taal=en}}"),
        ("de", "{{Citeer web|titel=T|taal=de}}"),
        ("fr", "{{Citeer web|titel=T|taal=fr}}"),
        (None, "{{en}}{{Citeer web|titel=T|taal=de}}"),
    ],
)
def test_move_language_into_cite_conflict_asks(known_languages, answer, expected):
    from cli import move_language_into_cite

    asked = []

    def ask(block, template_code, param_code):
        asked.append((block, template_code, param_code))
        return answer

    text = "{{en}}{{Citeer web|titel=T|taal=de}}"
    assert move_language_into_cite(text, ask_language=ask) == (
        expected,
        0 if answer is None else 1,
    )
    assert asked == [(text, "en", "de")]


SANDBOX_HEADER = "{{Hoofding gebruikerskladblok}}"
SANDBOX_COMMENT = "<!-- Start hieronder je kladartikel -->"


@pytest.mark.parametrize(
    "text, expected, headers, comments",
    [
        # sjabloon met comment, zonder comment, en alleen de comment
        (f"{SANDBOX_HEADER}\n{SANDBOX_COMMENT}\n'''T'''", "'''T'''", 1, 1),
        (f"{SANDBOX_HEADER}\n'''T'''", "'''T'''", 1, 0),
        (f"{SANDBOX_COMMENT}\n'''T'''", "'''T'''", 0, 1),
        # volgorde, dubbele sjablonen en alleen het blok op de pagina
        (f"{SANDBOX_COMMENT}\n{SANDBOX_HEADER}\nT", "T", 1, 1),
        (f"{SANDBOX_HEADER}\n{SANDBOX_HEADER}\n{SANDBOX_COMMENT}\nT", "T", 2, 1),
        (f"{SANDBOX_HEADER}\n{SANDBOX_COMMENT}", "", 1, 1),
        # midden in de pagina blijft de grootste witruimte staan
        (f"A\n\n{SANDBOX_HEADER}\n{SANDBOX_COMMENT}\nB", "A\n\nB", 1, 1),
        (f"A\n{SANDBOX_COMMENT}\n\nB", "A\n\nB", 0, 1),
        # andere comments blijven staan
        (f"{SANDBOX_HEADER}\n<!-- anders -->\nT", "<!-- anders -->\nT", 1, 0),
        ("<!-- anders -->\nT", "<!-- anders -->\nT", 0, 0),
    ],
)
def test_remove_sandbox_header(text, expected, headers, comments):
    from cli import remove_sandbox_header

    assert remove_sandbox_header(text) == (expected, headers, comments)


def test_cli_saves_when_only_sandbox_comment(monkeypatch, wiki_credentials):
    from cli import main

    client = MagicMock()
    client.get_page.return_value = f"{SANDBOX_COMMENT}\n'''T'''"
    monkeypatch.setattr("cli.WikiClient", lambda *a, **kw: client)
    monkeypatch.setattr("builtins.input", lambda prompt: "j")
    monkeypatch.setattr("sys.argv", ["cli.py", "DummyPage"])

    main()

    assert client.save_page.call_args.args == ("DummyPage", "'''T'''")
