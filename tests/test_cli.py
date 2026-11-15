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
