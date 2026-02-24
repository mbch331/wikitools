import pytest
from pathlib import Path
from mapping import LanguageMapping
import tempfile
import json


@pytest.fixture
def temp_mapping_file(tmp_path):
    # Maak een tijdelijke mapping.json met bekende talen
    mapping_file = tmp_path / "mapping.json"
    mapping_file.write_text(
        json.dumps({"english": "en", "nederlands": "nl", "duits": "de", "frans": "fr"}),
        encoding="utf-8",
    )
    return mapping_file


@pytest.fixture
def mapping(temp_mapping_file):
    return LanguageMapping(temp_mapping_file)


@pytest.fixture(autouse=True)
def mock_wikipedia_exists(monkeypatch):
    monkeypatch.setattr(
        "fixer.wikipedia_exists", lambda code: code in {"de", "en", "nl", "fr"}
    )
