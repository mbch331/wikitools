from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from mapping import LanguageMapping

LANG_KEYS = ["taal", "language"]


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

    if original == "":
        return original

    if re.search(r"[,/]", original):
        return "mul"

    match = re.match(r"^([a-z]{2})-[A-Z]{2}$", original)
    if match:
        return match.group(1)

    if original == "mul":
        return "mul"

    if re.match(r"^[a-z]{2}$", original):
        return original

    mapped = mapping.get(original)
    if mapped:
        return mapped

    if prompt_callback is None:
        raise ValueError(f"Onbekende taalwaarde: {original}")

    new_code = prompt_callback(original)

    if log_file:
        mode = "a" if log_file.exists() else "w"
        with log_file.open(mode, encoding="utf-8") as f:
            f.write(f"{original} -> {new_code}\n")

    mapping.add(original, new_code)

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
    pattern = re.compile(r"(?P<key>\w+)\s*=\s*(?P<value>[^\n|]*)")

    def replacer(match: re.Match) -> str:
        key = match.group("key")
        value = match.group("value")
        following_text = match.string[match.end() :]

        # overslaan niet-LANG_KEYS
        if key not in LANG_KEYS:
            return match.group(0)

        # lege waarde → spacing behouden
        if value.strip() == "":
            return match.group(0)

        new_value = normalize_language(
            value.strip(), mapping, prompt_callback, log_file
        )

        if new_value != value.strip():
            changes.append(Change(old=value.strip(), new=new_value))

        # multiline → spacing behouden
        if following_text.startswith("\n"):
            start, end = match.span("value")
            return (
                match.string[match.start() : start]
                + new_value
                + match.string[end : match.end()]
            )

        # inline → spacing genormaliseerd, pipe behouden als die er was
        if following_text.startswith("|"):
            return f"{key} = {new_value}"

        # inline aan het einde van de regel of geen pipe → spacing genormaliseerd
        return f"{key} = {new_value}"

    new_text = pattern.sub(replacer, text)
    return new_text, changes
