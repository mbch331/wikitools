# tests/conftest.py
import pytest
import os
from mapping import LanguageMapping
from pathlib import Path
import json
from dotenv import load_dotenv

load_dotenv()


@pytest.fixture
def mapping(tmp_path):
    # Maak een tijdelijke mapping.json met bekende talen
    mapping_file = tmp_path / "mapping.json"
    mapping_file.write_text(
        '{"English": "en", "Nederlands": "nl", "Frans": "fr", "Duits": "de"}',
        encoding="utf-8",
    )
    return LanguageMapping(mapping_file)


@pytest.fixture(scope="session")
def wiki_credentials():
    user = os.environ.get("WIKI_USER")
    password = os.environ.get("WIKI_PASS")
    if not user or not password:
        pytest.skip("WIKI_USER en/of WIKI_PASS ontbreken")
    return user, password
