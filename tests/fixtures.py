import pytest
from pathlib import Path
from mapping import LanguageMapping
import shutil


@pytest.fixture
def temp_mapping_file(tmp_path):
    src = Path(__file__).parent.parent / "data" / "language_mapping.json"
    dst = tmp_path / "mapping.json"
    shutil.copy(src, dst)
    return dst


@pytest.fixture
def mapping(temp_mapping_file):
    return LanguageMapping(temp_mapping_file)


@pytest.fixture(autouse=True)
def mock_wikipedia_exists(monkeypatch):
    monkeypatch.setattr(
        "fixer.wikipedia_exists", lambda code: code in {"de", "en", "nl", "fr", "tr"}
    )
