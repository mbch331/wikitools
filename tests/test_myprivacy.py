from myprivacy import (
    extract_original_url,
    normalize_date,
    get_wiki_newspaper_name,
    strip_tracking_params,
    get_domain,
    remove_prefix,
)
import pytest


def test_extract_original_url():
    url = (
        "https://myprivacy.dpgmedia.nl/consent?"
        "callbackUrl=https%3A%2F%2Fwww.tubantia.nl%2Fprivacy-gate"
        "%2Faccept-tcf2%3FredirectUri%3D%252Fenschede%252Fartikel%7Eabc123%252F"
    )

    result = extract_original_url(url)

    assert result == "https://www.tubantia.nl/enschede/artikel~abc123/"


def test_date_normalization():
    assert normalize_date("2025-12-07T06:00:14.677") == "2025-12-07"


def test_newspaper_mapping():
    assert (
        get_wiki_newspaper_name("https://www.tubantia.nl/x")
        == "[[De Twentsche Courant Tubantia|Tubantia]]"
    )


def test_newspaper_fallback():
    assert get_wiki_newspaper_name("https://unknown.nl/x") == "[[unknown.nl]]"


def test_utm_cleanup():
    url = "https://myprivacy.dpgmedia.be/consent?siteKey=6OfBU0sZ5RFXpOOK&callbackUrl=https%3A%2F%2Fwww.demorgen.be%2Fprivacygate-confirm%3FredirectUri%3D%252Fbeter-leven%252Fcircus-camille-is-een-totaalbeleving-waarin-elk-detail-klopt-dit-zou-onmogelijk-zijn-zonder-haar-multitalent%7Eb023579e%252F%253Futm_source%253Dchatgpt.com&isLoggedIn=false"
    result = strip_tracking_params(extract_original_url(url))
    assert (
        result
        == "https://www.demorgen.be/beter-leven/circus-camille-is-een-totaalbeleving-waarin-elk-detail-klopt-dit-zou-onmogelijk-zijn-zonder-haar-multitalent~b023579e/"
    )


def test_extract_original_url_already_clean():
    url = "https://www.tubantia.nl/enschede/artikel~abc123/"

    result = extract_original_url(url)

    assert result == "https://www.tubantia.nl/enschede/artikel~abc123/"


def test_wrong_url():
    url = "https://nl.wikipedia.org"
    with pytest.raises(ValueError):
        extract_original_url(url)


def test_get_domainname():
    url = "https://www.tubantia.nl/enschede/artikel~abc123/"
    result = get_domain(url)

    assert result == "tubantia.nl"


def test_remove_prefix():
    text = "door Jan Jansen"
    result = remove_prefix(text, "door ")
    assert result == "Jan Jansen"


def test_remove_prefix_list():
    text = "van Jan Jansen"
    result = remove_prefix(text, ["van ", "door ", "auteur:"])
    assert result == "Jan Jansen"
