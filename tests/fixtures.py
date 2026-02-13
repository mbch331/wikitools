import pytest
from pathlib import Path
from mapping import LanguageMapping
import tempfile
import json


@pytest.fixture
def temp_mapping_file(tmp_path):
    path = tmp_path / "mapping.json"
    path.write_text(json.dumps({"English": "en", "Nederlands": "nl"}), encoding="utf-8")
    return path


@pytest.fixture
def mapping(temp_mapping_file):
    return LanguageMapping(temp_mapping_file)
