from __future__ import annotations

_cache: dict[str, bool] = {}

_KNOWN_CODES = {
    "aa",
    "ab",
    "ace",
    "af",
    "ak",
    "als",
    "am",
    "an",
    "ang",
    "ar",
    "arc",
    "be",
    "bg",
    "bn",
    "br",
    "bs",
    "ca",
    "cs",
    "cy",
    "da",
    "de",
    "el",
    "en",
    "eo",
    "es",
    "et",
    "eu",
    "fa",
    "fi",
    "fr",
    "fy",
    "ga",
    "gl",
    "gu",
    "he",
    "hi",
    "hr",
    "hu",
    "hy",
    "ia",
    "id",
    "io",
    "is",
    "it",
    "ja",
    "ka",
    "kk",
    "kn",
    "ko",
    "ku",
    "la",
    "lb",
    "lt",
    "lv",
    "mk",
    "ml",
    "mn",
    "mr",
    "ms",
    "my",
    "nb",
    "nl",
    "nn",
    "no",
    "oc",
    "pa",
    "pl",
    "pt",
    "ro",
    "ru",
    "sc",
    "scn",
    "sh",
    "si",
    "sk",
    "sl",
    "sq",
    "sr",
    "sv",
    "sw",
    "ta",
    "te",
    "th",
    "tl",
    "tr",
    "uk",
    "ur",
    "uz",
    "vi",
    "vo",
    "war",
    "yi",
    "zh",
}

_UA = "mbch331/hulpcat-fixer (https://nl.wikipedia.org/wiki/Gebruiker:mbch331)"


def _load_all_codes() -> set[str]:
    import requests

    try:
        r = requests.get(
            "https://nl.wikipedia.org/w/api.php",
            params={
                "action": "sitematrix",
                "smtype": "language",
                "smlangprop": "code",
                "format": "json",
                "smstate": "all",
            },
            headers={"User-Agent": _UA},
            timeout=10,
        )
        r.raise_for_status()
        data = r.json()
        return {
            entry["code"]
            for key, entry in data.get("sitematrix", {}).items()
            if key.isdigit() and "code" in entry
        }
    except Exception:
        return _KNOWN_CODES


def wikipedia_exists(lang_code: str) -> bool:
    if lang_code in _cache:
        return _cache[lang_code]

    codes = _load_all_codes()
    for code in codes:
        _cache[code] = True

    result = lang_code in _cache
    _cache[lang_code] = result
    return result
