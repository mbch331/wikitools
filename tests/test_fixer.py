import pytest
from pathlib import Path
from fixer import normalize_language, Change, process_text
from cli import process_cite_blocks


def test_normalize_language_known(mapping):
    assert normalize_language("English", mapping) == "en"
    assert normalize_language("Nederlands", mapping) == "nl"
    assert normalize_language("Türkçe", mapping) == "tr"


def test_normalize_language_mul(mapping):
    assert normalize_language("fr/nl", mapping) == "mul"
    assert normalize_language("nl,fr", mapping) == "mul"


def test_normalize_language_two_letter(mapping, monkeypatch):
    assert normalize_language("de", mapping) == "de"


def test_normalize_language_unknown(mapping, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "fixer.wikipedia_exists", lambda code: code in {"de", "en", "nl", "fr", "xx"}
    )
    log_file = tmp_path / "log.txt"

    def prompt(value):
        return "xx"

    result = normalize_language(
        "Onbekend", mapping, prompt_callback=prompt, log_file=log_file
    )
    assert result == "xx"
    assert log_file.read_text(encoding="utf-8") == "Onbekend -> xx\n"


def test_process_text_changes(mapping, tmp_path):
    text = (
        "| taal = English\n"
        "| language = fr/nl\n"
        "| taal = \n"
        "| taal     =     Nederlands"
    )
    log_file = tmp_path / "log.txt"

    def prompt(value):
        return "xx"

    new_text, changes = process_text(
        text, mapping, prompt_callback=lambda x: x, log_file=log_file
    )

    # Waarden correct genormaliseerd
    assert "| taal = en" in new_text
    assert "| language = mul" in new_text
    assert "| taal = nl" in new_text

    # Lege velden blijven ongewijzigd
    assert "| taal =" in new_text

    # Alleen echte veranderingen in changes
    change_values = [(c.old, c.new) for c in changes]
    assert ("English", "en") in change_values
    assert ("fr/nl", "mul") in change_values
    assert ("Nederlands", "nl") in change_values
    assert all(isinstance(c, Change) for c in changes)


def test_process_text_spacing(mapping, tmp_path):
    # realistische sjabloonregels
    text = "| taal     =     Nederlands\n| language = fr\n| taal = Duits|taal=English|kaas=goudse"
    log_file = tmp_path / "log.txt"

    new_text, changes = process_text(
        text, mapping, prompt_callback=lambda x: x, log_file=log_file
    )

    # spacing correct: inline (taal en language op eigen regels, dus spacing blijft)
    assert "| taal     =     nl" in new_text  # multiline → spacing behouden
    assert "| language = fr" in new_text  # multiline → spacing behouden
    assert "| taal = de" in new_text  # inline → spacing genormaliseerd
    # inline → spacing genormaliseerd, extra parameter genegeerd
    assert "|taal = en|kaas=goudse" in new_text


def test_toonnl_ignored(mapping, tmp_path):
    text = (
        "| toonnl = \n"
        "| toonnl =  iets\n"
        "| taal = English\n"
        "| toonnl =\n"
        "| taal = Nederlands"
    )
    log_file = tmp_path / "log.txt"

    def prompt(value):
        return "xx"

    new_text, changes = process_text(
        text, mapping, prompt_callback=lambda x: x, log_file=log_file
    )

    # Controleer dat 'toonnl' exact hetzelfde blijft
    assert "| toonnl =" in new_text
    assert "| toonnl =  iets" in new_text
    assert "| toonnl =" in new_text  # lege veld herhaald
    # En dat 'taal' correct genormaliseerd wordt
    assert "| taal = en" in new_text
    assert "| taal = nl" in new_text
    # Controleer dat alleen echte veranderingen in changes zitten (taal)
    for c in changes:
        assert c.old != c.new
        assert "toonnl" not in c.old


def test_normalize_language_invalid_code(mapping, monkeypatch):
    monkeypatch.setattr("fixer.wikipedia_exists", lambda code: False)

    result = normalize_language("eb", mapping, prompt_callback=lambda v: "en")
    assert result == "en"


def test_normalize_language_valid_two_letter(mapping, monkeypatch):
    monkeypatch.setattr("fixer.wikipedia_exists", lambda code: True)

    assert normalize_language("nl", mapping) == "nl"


def test_normalize_language_plus_wikitext(mapping):
    text = 'en"via=testresult.nl'

    def prompt(value):
        return "en|via=testresult.nl"

    result = normalize_language(text, mapping, prompt_callback=prompt)
    assert result == "en|via=testresult.nl"
    assert mapping.get('en"via=testresult.nl') is None


def test_skip_test_with_garbage(mapping):
    text = "jflijerl;jferjilj"

    def prompt(value):
        return "s"

    result = normalize_language(text, mapping, prompt_callback=prompt)
    assert result == text
    assert mapping.get(text) is None


def test_skip_test_no_garbage(mapping):
    text = "geen"

    def prompt(value):
        return "s"

    result = normalize_language(text, mapping, prompt_callback=prompt)
    assert result == text
    assert mapping.get(text) is None


def test_normalize_language_adds_to_mapping(mapping, monkeypatch):
    """Controleer dat een nieuw gevonden taalcode WEL aan de mapping wordt toegevoegd."""
    monkeypatch.setattr("fixer.wikipedia_exists", lambda code: code == "lg")

    assert mapping.get("luganda") is None  # nog niet aanwezig

    result = normalize_language("Luganda", mapping, prompt_callback=lambda v: "lg")

    assert result == "lg"
    assert mapping.get("luganda") == "lg"  # nu WEL toegevoegd


def test_normalize_language_does_not_add_garbage(mapping, monkeypatch):
    """Controleer dat garbage input NIET aan de mapping wordt toegevoegd."""
    monkeypatch.setattr("fixer.wikipedia_exists", lambda code: False)

    result = normalize_language(
        "jflijerl;jferjilj", mapping, prompt_callback=lambda v: "s"
    )

    assert mapping.get("jflijerl;jferjilj") is None  # niet toegevoegd


def test_normalize_language_does_not_add_invalid_code(mapping, monkeypatch):
    """Controleer dat een ongeldige code (wikipedia bestaat niet) NIET wordt opgeslagen."""
    monkeypatch.setattr("fixer.wikipedia_exists", lambda code: False)

    result = normalize_language("Onbekend", mapping, prompt_callback=lambda v: "xx")

    assert (
        mapping.get("onbekend") is None
    )  # niet toegevoegd, want wikipedia bestaat niet


def test_normalize_language_does_not_overwrite_existing(mapping):
    """Controleer dat een bestaande mapping niet overschreven wordt."""
    original_value = mapping.get("english")
    assert original_value == "en"  # sanity check

    normalize_language("English", mapping, prompt_callback=lambda v: "fr")

    assert mapping.get("english") == "en"  # ongewijzigd


def test_normalize_language_does_not_add_iso_string(mapping):
    """Controleer dat een code die letterlijk met ISO begint NIET wordt opgeslagen."""
    result = normalize_language("ISO 3361-1", mapping, prompt_callback=lambda v: "xx")

    assert result == "xx"
    assert (
        mapping.get("iso 3361-1") is None
    )  # niet toegevoegd, want wikipedia bestaat niet


def test_normalize_language_does_not_add_skipped(mapping):
    """Waarden waarbij de gebruiker 's' (skip) kiest worden niet opgeslagen."""
    result = normalize_language("geen", mapping, prompt_callback=lambda v: "s")

    assert mapping.get("geen") is None


def test_infobox_not_changed(mapping, tmp_path):
    """Controleer dat een infobox niet wordt aangepast"""
    tekst = "{{Infobox film\n" "| regisseur=Wikipediaan\n" "| taal= Nederlands\n" "}}\n"

    log_file = tmp_path / "log.txt"

    new_text, changes = process_cite_blocks(
        tekst, mapping, prompt_callback=lambda x: x, log_file=log_file
    )

    assert new_text == tekst
    assert changes == []


def test_normalize_template_language(mapping):
    result = normalize_language("{{en}}", mapping, prompt_callback=lambda x: x)
    assert result == "en"


@pytest.mark.parametrize("value", ["ISO 639-1", "639-1", "iso 639-1"])
def test_iso_639_1_always_prompted_never_stored(mapping, value):
    """ISO 639-1 en 639-1 worden altijd gevraagd en nooit opgeslagen."""
    mapping.add(value, "en")
    assert mapping.get(value) is None

    calls = []

    def prompt(v):
        calls.append(v)
        return "en"

    assert normalize_language(value, mapping, prompt_callback=prompt) == "en"
    assert normalize_language(value, mapping, prompt_callback=prompt) == "en"
    assert len(calls) == 2
    assert mapping.get(value) is None
