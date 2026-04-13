import pytest
from date_fixer import (
    normalize_date,
    parse_date,
    process_dates,
    DateChange,
    normalize_date_spacing,
)
from datetime import datetime

# --- normalize_date ---


def test_normalize_date_already_correct():
    assert normalize_date("20260221") == "20260221"


def test_normalize_date_iso():
    assert normalize_date("2026-02-21") == "20260221"


def test_normalize_date_dutch_format():
    assert normalize_date("21-02-2026") == "20260221"


def test_normalize_date_dutch_month_name():
    assert normalize_date("21 februari 2026") == "20260221"


def test_normalize_date_seven_digits():
    # yyyymdd → jaar=2026, maand=2, dag=1
    assert normalize_date("2026021") == "20260201"


def test_normalize_date_nine_digits():
    # yyyymmmdd met extra nul
    assert normalize_date("202602021") == "20260221"


def test_normalize_date_six_digits_ambiguous():
    # 6 cijfers zijn ambigu → None
    assert normalize_date("202621") is None


def test_normalize_date_garbage():
    assert normalize_date("foobar") is None


def test_normalize_date_empty():
    assert normalize_date("") is None


# --- process_dates ---


def test_process_dates_iso_format():
    text = "{{Bronvermelding anderstalige Wikipedia|taal=en|titel=Test|oldid=123|datum=2026-02-21}}"
    new_text, changes, _ = process_dates(text)
    assert "datum=20260221" in new_text
    assert len(changes) == 1
    assert changes[0].old == "2026-02-21"
    assert changes[0].new == "20260221"


def test_process_dates_already_correct():
    text = "{{Bronvermelding anderstalige Wikipedia|taal=en|titel=Test|oldid=123|datum=20260221}}"
    new_text, changes, _ = process_dates(text)
    assert new_text == text
    assert changes == []


def test_process_dates_ambiguous_triggers_prompt():
    text = "{{Bronvermelding anderstalige Wikipedia|taal=en|titel=Test|oldid=123|datum=202621}}"
    prompted = {}

    def prompt(raw, article_url, history_url):
        prompted["raw"] = raw
        prompted["article_url"] = article_url
        prompted["history_url"] = history_url
        return "20260221"

    new_text, changes, _ = process_dates(text, prompt_callback=prompt)
    assert prompted["raw"] == "202621"
    assert "en.wikipedia.org/wiki/Test" in prompted["article_url"]
    assert "action=history" in prompted["history_url"]
    assert "datum=20260221" in new_text
    assert changes[0] == DateChange(old="202621", new="20260221")


def test_process_dates_ambiguous_no_prompt():
    # Zonder prompt_callback blijft de foutieve datum staan
    text = "{{Bronvermelding anderstalige Wikipedia|taal=en|titel=Test|oldid=123|datum=202621}}"
    new_text, changes, _ = process_dates(text)
    assert new_text == text
    assert changes == []


def test_process_dates_prompt_skip():
    # Lege invoer → overslaan
    text = "{{Bronvermelding anderstalige Wikipedia|taal=en|titel=Test|oldid=123|datum=202621}}"
    new_text, changes, _ = process_dates(text, prompt_callback=lambda r, a, h: "")
    assert new_text == text
    assert changes == []


def test_process_dates_returns_datchange_instances():
    text = "{{Bronvermelding anderstalige Wikipedia|taal=en|titel=Test|oldid=123|datum=2026-02-21}}"
    _, changes, _ = process_dates(text)
    assert all(isinstance(c, DateChange) for c in changes)


def test_normalize_date_nine_digits_yyyymm0dd():
    assert normalize_date("202602021") == "20260221"  # yyyymm0dd


def test_normalize_date_nine_digits_yyyy0mmdd():
    assert normalize_date("202600221") == "20260221"  # yyyy0mmdd


def test_normalize_date_nine_digits_yyyy0mmdd_ambigous():
    assert normalize_date("202601001") is None


def test_normalize_date_month_day_swapped():
    assert normalize_date("20262802") == "20260228"
    assert normalize_date("20262813") is None  # maand 13 bestaat niet
    assert (
        normalize_date("20261001") == "20261001"
    )  # kan zowel 10 januari als 1 oktober zijn


def test_process_dates_future():
    future_date = (datetime.now().replace(year=datetime.now().year + 1)).strftime(
        "%Y%m%d"
    )
    template = f"{{{{bronvermelding nederlandstalige wikipedia|datum={future_date}|titel=Test}}}}"
    _, changes, _ = process_dates(template)
    assert changes == []


def test_normalize_spaces_in_dates():
    assert normalize_date_spacing("2026 - 03 - 09") == "2026-03-09"


def test_parse_date_slash():
    assert parse_date("1897/02/05") == (1897, 2, 5)
