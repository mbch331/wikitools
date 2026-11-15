# tests/conftest.py
import pytest
import os
from pathlib import Path
import json
from dotenv import load_dotenv
from .fixtures import *

load_dotenv()


@pytest.fixture(scope="session")
def wiki_credentials():
    user = os.environ.get("WIKI_USER")
    password = os.environ.get("WIKI_PASS")
    if not user or not password:
        pytest.skip("WIKI_USER en/of WIKI_PASS ontbreken")
    return user, password
