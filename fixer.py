from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from lang_validator import wikipedia_exists
from mapping import LanguageMapping

LANG_KEYS = ["taal", "language", "lang"]


@dataclass
class Change:
    old: str
    new: str


def normalize_language(
    value: str,
    mapping: LanguageMapping,
    prompt_callback: Callable[[str], str] | None = None,
    log_file: Path | None = None,
) -> str:
    original = value.strip()

    # Strip {{xx}}-wikitekst naar bare taalcode
    wikitext_match = re.match(r"^\{\{([a-z]{2,3})\}\}$", original, re.IGNORECASE)
    if wikitext_match:
        return wikitext_match.group(1).lower()

    # Normaliseer spaties rondom scheidingstekens zodat "ru, cu" → "ru,cu"
    # Dit voorkomt dat de spatie als ongeldig karakter wordt gezien.
    normalized_separators = re.sub(r"\s*([,/])\s*", r"\1", original)

    mapped_early = mapping.get(original.lower()) or mapping.get(original)
    if mapped_early:
        return mapped_early

    # Gebruik de genormaliseerde versie voor verdere validatie
    if re.search(r"[^a-zA-Z\-,/]", normalized_separators):
        if prompt_callback is None:
            raise ValueError(f"Ongeldige taalwaarde: {original}")
        new_code = prompt_callback(original)
        if new_code == original or new_code.lower() == "s":
            return original
        return new_code

    normalized_lower = normalized_separators.lower()

    if normalized_lower == "":
        return normalized_lower

    if re.search(r"[,/]", normalized_lower):
        return "mul"

    match = re.match(r"^([a-z]{2})-[a-z]{2}$", normalized_lower)
    if match:
        return match.group(1)

    if normalized_lower == "mul":
        return "mul"

    if re.match(r"^[a-z]{2,3}$", normalized_lower) and wikipedia_exists(
        normalized_lower
    ):
        return normalized_lower

    mapped = mapping.get(normalized_lower) or mapping.get(original)
    if mapped:
        return mapped

    if prompt_callback is None:
        raise ValueError(f"Onbekende taalwaarde: {original}")

    new_code = prompt_callback(original)
    if new_code == original or new_code.lower() == "s":
        return original

    if re.match(r"^iso", original.lower()):
        return new_code  # ISO als taalcode overslaan voor mapping

    # Is het een geldige taalcode? Dan mapping + log
    if re.match(r"^[a-z]{2,3}$", new_code.lower()) and wikipedia_exists(
        new_code.lower()
    ):
        if log_file:
            mode = "a" if log_file.exists() else "w"
            with log_file.open(mode, encoding="utf-8") as f:
                f.write(f"{original} -> {new_code}\n")

        mapping.add(original, new_code)
        return new_code.lower()

    # Anders: directe syntaxfix, niet in mapping
    return new_code


def process_text(
    text: str,
    mapping: LanguageMapping,
    prompt_callback: Callable[[str], str] | None = None,
    log_file: Path | None = None,
) -> tuple[str, list[Change]]:
    """
    Normaliseer taalvelden in een sjabloontekst.
    """
    changes: list[Change] = []

    # Regex om parameter = waarde te matchen
    # group 'key' = parameternaam
    # group 'value' = alles tot newline of pipe
    pattern = re.compile(
        r"(?P<key>[^\n|{}=]+?)\s*=\s*(?P<value>(?:\{\{[a-z]{2,3}\}\}|[^\n|{}])*)"
    )

    def replacer(match: re.Match) -> str:
        key = match.group("key")
        value = match.group("value")
        following_text = match.string[match.end() :]

        if key.strip() not in LANG_KEYS:
            return match.group(0)

        if value.strip() == "":
            return match.group(0)

        new_value = normalize_language(
            value.strip(), mapping, prompt_callback, log_file
        )

        # Geen inhoudelijke wijziging → origineel teruggeven (spacing behouden)
        if new_value == value.strip():
            return match.group(0)

        changes.append(Change(old=value.strip(), new=new_value))

        if following_text.startswith("\n"):
            start, end = match.span("value")
            return (
                match.string[match.start() : start]
                + new_value
                + match.string[end : match.end()]
            )

        return f"{key} = {new_value}"

    new_text = pattern.sub(replacer, text)
    return new_text, changes
