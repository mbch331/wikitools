from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Callable

DUTCH_MONTHS = {
    "januari": 1,
    "februari": 2,
    "maart": 3,
    "april": 4,
    "mei": 5,
    "juni": 6,
    "juli": 7,
    "augustus": 8,
    "september": 9,
    "oktober": 10,
    "november": 11,
    "december": 12,
}


@dataclass
class DateChange:
    old: str
    new: str


def _valid_date(y: int, m: int, d: int) -> bool:
    if y < 1800:
        return False
    try:
        date(y, m, d)
        return True
    except ValueError:
        return False


def parse_date(value: str) -> tuple[int, int, int] | None:
    v = value.strip()

    if re.match(r"^\d{8}$", v):
        y, m, d = int(v[:4]), int(v[4:6]), int(v[6:8])
        if _valid_date(y, m, d):
            return y, m, d

    m1 = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", v)
    if m1:
        y, m, d = int(m1.group(1)), int(m1.group(2)), int(m1.group(3))
        if _valid_date(y, m, d):
            return y, m, d

    m2 = re.match(r"^(\d{1,2})-(\d{1,2})-(\d{4})$", v)
    if m2:
        d, m, y = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
        if _valid_date(y, m, d):
            return y, m, d

    m3 = re.match(r"^(\d{1,2})\s+([a-z]+)\s+(\d{4})$", v.lower())
    if m3:
        d, month_name, y = int(m3.group(1)), m3.group(2), int(m3.group(3))
        month_num = DUTCH_MONTHS.get(month_name)
        if month_num and _valid_date(y, month_num, d):
            return y, month_num, d

    # Kapotte yyyymmdd-varianten: alleen 7 of 9 cijfers, NIET 6
    # 6 cijfers (zoals 202621) zijn te ambigu om automatisch te repareren
    m4 = re.match(r"^(\d{4})0*(\d{1,2})0*(\d{1,2})$", v)
    if m4 and len(v) == 7:
        y, m, d = int(m4.group(1)), int(m4.group(2)), int(m4.group(3))
        if _valid_date(y, m, d):
            return y, m, d

    # 9 cijfers: yyyy0mmdd of yyyymm0dd — alleen als uniek geldig
    candidates = []

    m5 = re.match(r"^(\d{4})0(\d{2})(\d{2})$", v)  # yyyy0mmdd
    if m5:
        y5, m5g, d5 = int(m5.group(1)), int(m5.group(2)), int(m5.group(3))
        if _valid_date(y5, m5g, d5):
            candidates.append((y5, m5g, d5))

    m6 = re.match(r"^(\d{4})(\d{2})0(\d{2})$", v)  # yyyymm0dd
    if m6:
        y6, m6g, d6 = int(m6.group(1)), int(m6.group(2)), int(m6.group(3))
        if _valid_date(y6, m6g, d6):
            candidates.append((y6, m6g, d6))

    m7 = re.match(r"^(\d{4})/(\d{2})/(\d{2})$", v)
    if m7:
        y, m, d = int(m7.group(1)), int(m7.group(2)), int(m7.group(3))
        if _valid_date(y, m, d):
            return y, m, d

    if len(candidates) == 1:
        return candidates[0]
        # len == 0: ongeldig, len == 2: ambigu → beide gevallen None

    # Omgewisselde dag/maand in yyyyddmm: alleen als dag-positie > 12 (eenduidig)
    if re.match(r"^\d{8}$", v):
        y, p1, p2 = int(v[:4]), int(v[4:6]), int(v[6:8])
        if p1 > 12 and 1 <= p2 <= 12 and _valid_date(y, p2, p1):
            return y, p2, p1

    return None


def normalize_date(value: str, fmt: str = "yyyymmdd") -> str | None:
    result = parse_date(value)
    if result is None:
        return None
    y, m, d = result
    if fmt == "yyyy-mm-dd":
        return f"{y:04d}-{m:02d}-{d:02d}"
    return f"{y:04d}{m:02d}{d:02d}"


def _build_urls(taal: str, titel: str, oldid: str) -> tuple[str, str]:
    """
    Bouw de Wikipedia-artikellink en geschiedenislink op basis van templateparameters.
    """
    lang = taal.strip() if taal.strip() else "en"
    base = f"https://{lang}.wikipedia.org"
    title_encoded = titel.strip().replace(" ", "_") if titel else ""

    article_url = f"{base}/wiki/{title_encoded}" if title_encoded else base

    if oldid.strip():
        history_url = (
            f"{base}/w/index.php?title={title_encoded}"
            f"&action=history&offset={oldid.strip()}&limit=1"
        )
    else:
        history_url = f"{base}/w/index.php?title={title_encoded}&action=history"

    return article_url, history_url


def _extract_param(template_text: str, param: str) -> str:
    """Haal de waarde van een parameter op uit een sjabloontekst."""
    m = re.search(rf"\|\s*{param}\s*=\s*([^|}}]*)", template_text, re.IGNORECASE)
    return m.group(1).strip() if m else ""


_TEMPLATE_PATTERN = re.compile(
    r"(\{\{bronvermelding (?:anderstalige|nederlandstalige) wikipedia\b)"
    r"([^}]*?)"
    r"(\|\s*datum\s*=\s*)([^|}]*?)"
    r"(\s*(?:\||\}\}))",
    re.IGNORECASE,
)

_CITEER_PATTERN = re.compile(
    r"(\{\{[Cc]ite(er)?\s+\w+)(.*?)(\}\})",
    re.IGNORECASE | re.DOTALL,
)

_CITEER_DATUM_PARAM = re.compile(
    r"(\|\s*(?:datum|bezochtdatum|archiefdatum)\s*=\s*)([^|}]*?)(\s*(?=\||\}\}))",
    re.IGNORECASE,
)


def normalize_date_spacing(text: str) -> str:
    """
    Verwijdert spaties rondom mintekens in datums binnen citeersjablonen.
    Voorbeeld: 2023 - 10 - 03 → 2023-10-03
    """
    return re.sub(r"\b(\d{4})\s*-\s*(\d{2})\s*-\s*(\d{2})\b", r"\1-\2-\3", text)


def process_dates(
    text: str,
    prompt_callback: Callable[[str, str, str], str] | None = None,
) -> tuple[str, list[DateChange], list[DateChange]]:
    required_changes: list[DateChange] = []  # bronvermelding anderstalige wikipedia
    optional_changes: list[DateChange] = []  # citeersjablonen

    def replacer(match: re.Match) -> str:
        open_tag = match.group(1)
        middle = match.group(2)
        datum_prefix = match.group(3)
        raw = normalize_date_spacing(match.group(4))
        if not raw.strip():
            return match.group(0)  # Lege datum is toegestaan, niets doen
        suffix = match.group(5)

        template_text = match.group(0)
        is_anderstalig = "anderstalige" in open_tag.lower()
        taal = _extract_param(template_text, "taal")

        if is_anderstalig and not taal.strip():
            titel = _extract_param(template_text, "titel")
            print(
                f"⚠️  Ontbrekende taalparameter in sjabloon voor '{titel}' — handmatig controleren"
            )
            return match.group(0)

        normalized = normalize_date(raw)

        if normalized is not None:
            # Toekomstige datums zijn ongeldig op Wikipedia
            y, m, d = int(normalized[:4]), int(normalized[4:6]), int(normalized[6:8])
            if date(y, m, d) > date.today():
                normalized = None

        if normalized is not None:
            if normalized == raw.strip():
                return match.group(0)
            required_changes.append(DateChange(old=raw.strip(), new=normalized))
            return f"{open_tag}{middle}{datum_prefix}{normalized}{suffix}"

        # Niet automatisch te repareren → prompt
        if prompt_callback is None:
            return match.group(0)

        taal = _extract_param(template_text, "taal")
        titel = _extract_param(template_text, "titel")
        oldid = _extract_param(template_text, "oldid")
        article_url, history_url = _build_urls(taal, titel, oldid)

        new_date = prompt_callback(raw.strip(), article_url, history_url)

        if new_date is None or new_date.strip() == "":
            return match.group(0)

        # Valideer wat de gebruiker invoerde
        normalized_input = normalize_date(new_date)
        final = normalized_input if normalized_input else new_date.strip()
        required_changes.append(DateChange(old=raw.strip(), new=final))
        return f"{open_tag}{middle}{datum_prefix}{final}{suffix}"

    def citeer_replacer(match: re.Match) -> str:
        open_tag = match.group(1)
        body = match.group(3)
        close_tag = match.group(4)

        def fix_datum(m: re.Match) -> str:
            prefix = m.group(1)
            original_raw = m.group(2).strip()
            suffix = m.group(3)
            raw = normalize_date_spacing(original_raw)

            is_publicatiedatum = re.match(r"\|\s*datum\s*=", prefix, re.IGNORECASE)
            normalized = normalize_date(raw, fmt="yyyy-mm-dd")

            if normalized is not None and is_publicatiedatum:
                y, m2, d = (
                    int(normalized[:4]),
                    int(normalized[5:7]),
                    int(normalized[8:10]),
                )
                if date(y, m2, d) > date.today():
                    normalized = None

            if normalized is None or normalized == original_raw:
                return m.group(0)

            optional_changes.append(DateChange(old=original_raw, new=normalized))
            return f"{prefix}{normalized}{suffix}"

        new_body = _CITEER_DATUM_PARAM.sub(fix_datum, body)
        return f"{open_tag}{new_body}{close_tag}"

    new_text = _TEMPLATE_PATTERN.sub(replacer, text)
    new_text = _CITEER_PATTERN.sub(citeer_replacer, new_text)
    return new_text, required_changes, optional_changes
