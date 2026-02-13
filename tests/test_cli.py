import pytest
from unittest.mock import MagicMock, patch
from cli import main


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
