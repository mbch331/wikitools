# tests/conftest.py
import pytest
from mapping import LanguageMapping
from pathlib import Path
import json


@pytest.fixture
def mapping(tmp_path):
    # Maak een tijdelijke mapping.json met bekende talen
    mapping_file = tmp_path / "mapping.json"
    mapping_file.write_text(
        '{"English": "en", "Nederlands": "nl", "Frans": "fr", "Duits": "de"}',
        encoding="utf-8",
    )
    return LanguageMapping(mapping_file)
