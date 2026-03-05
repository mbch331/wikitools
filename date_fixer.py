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

    if len(candidates) == 1:
        return candidates[0]
        # len == 0: ongeldig, len == 2: ambigu → beide gevallen None

    # Omgewisselde dag/maand in yyyyddmm: alleen als dag-positie > 12 (eenduidig)
    if re.match(r"^\d{8}$", v):
        y, p1, p2 = int(v[:4]), int(v[4:6]), int(v[6:8])
        if p1 > 12 and 1 <= p2 <= 12 and _valid_date(y, p2, p1):
            return y, p2, p1

    return None


def normalize_date(value: str) -> str | None:
    result = parse_date(value)
    if result is None:
        return None
    y, m, d = result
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
    r"(\|\s*datum\s*=\s*)([^|}\s]*)"
    r"(\s*(?:\||\}\}))",
    re.IGNORECASE,
)


def process_dates(
    text: str,
    prompt_callback: Callable[[str, str, str], str] | None = None,
) -> tuple[str, list[DateChange]]:
    changes: list[DateChange] = []

    def replacer(match: re.Match) -> str:
        open_tag = match.group(1)
        middle = match.group(2)
        datum_prefix = match.group(3)
        raw = match.group(4)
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
            changes.append(DateChange(old=raw.strip(), new=normalized))
            return f"{open_tag}{middle}{datum_prefix}{normalized}{suffix}"

        # Niet automatisch te repareren → prompt
        if prompt_callback is None:
            return match.group(0)

        template_text = match.group(0)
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

        changes.append(DateChange(old=raw.strip(), new=final))
        return f"{open_tag}{middle}{datum_prefix}{final}{suffix}"

    new_text = _TEMPLATE_PATTERN.sub(replacer, text)
    return new_text, changes
