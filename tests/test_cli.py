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

    text_after_date_fixer, _ = process_dates(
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
