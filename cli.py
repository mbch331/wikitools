from __future__ import annotations

import argparse
import difflib
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Callable
from urllib.parse import unquote

from dotenv import load_dotenv

from date_fixer import process_dates
from fixer import process_text
from lang_validator import wikipedia_exists
from mapping import LanguageMapping
from wiki_client import WikiClient

API_URL = "https://nl.wikipedia.org/w/api.php"
LOG_FILE = Path("language_mapping_log.txt")
MAPPING_FILE = Path("data/language_mapping.json")
TEMPLATE_MAPPING = {
    "Cite web": "Citeer web",
    "Cite news": "Citeer nieuws",
    "Cite book": "Citeer boek",
    "Cite journal": "Citeer journal",
    "Cite magazine": "Citeer tijdschrift",
    "Cite thesis": "Citeer thesis",
}


def extract_title(input_str: str) -> str:
    if input_str.startswith("http"):
        # Haal alles na '/wiki/'
        parts = input_str.split("/wiki/")
        if len(parts) == 2:
            return unquote(parts[1])
        else:
            raise ValueError("Kan titel niet extraheren uit URL")
    return input_str


def load_credentials() -> tuple[str, str]:
    load_dotenv()
    import os

    username = os.getenv("WIKI_USER")
    password = os.getenv("WIKI_PASS")

    if not username or not password:
        raise RuntimeError("WIKI_USER en/of WIKI_PASS ontbreken in .env of environment")
    return username, password


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("title", nargs="?", help="Wikipedia paginatitel")
    parser.add_argument(
        "--dry-run", action="store_true", help="Wijzigingen niet opslaan"
    )
    args = parser.parse_args()

    if not args.title:
        args.title = input("Voer Wikipedia paginatitel in: ").strip()
    args.title = extract_title(args.title)

    client = WikiClient(rate_limit_seconds=1.0, max_retries=3)
    mapping = LanguageMapping(MAPPING_FILE)
    username, password = load_credentials()

    print("🔐 Inloggen...")
    client.login(username, password)
    print("📥 Pagina ophalen...")
    old_text = client.get_page(args.title)

    def prompt_callback(value: str) -> str:
        new_code = input(
            f"Onbekende taal '{value}', geef 2-lettercode (of 's' om over te slaan): "
        ).strip()
        if new_code.lower() == "s":
            return value  # origineel teruggeven, geen wijziging
        mapping.add(value, new_code)
        return new_code

    def date_prompt_callback(raw: str, article_url: str, history_url: str) -> str:
        print(f"\n⚠️  Ongeldige datum: '{raw}'")
        print(f"   Artikel:      {article_url}")
        print(f"   Geschiedenis: {history_url}")
        return input(
            "   Voer correcte datum in (yyyymmdd, of leeg om over te slaan): "
        ).strip()

    def ask_language(block: str, template_code: str, param_code: str) -> str | None:
        print("\n⚠️  Taalsjabloon en taal= in bronvermelding verschillen:")
        print(f"   {block}")
        answer = input(
            f"   Welke taal klopt? [1] {template_code}  [2] {param_code}  "
            "(of andere code, leeg om over te slaan): "
        ).strip()
        if answer == "1":
            return template_code
        if answer == "2":
            return param_code
        return answer or None

    new_text, lang_changes = process_cite_blocks(
        old_text,
        mapping=mapping,
        prompt_callback=prompt_callback,
        log_file=LOG_FILE,
    )

    # Oldid's die in de datumparameter staan eerst verplaatsen, zodat
    # process_dates er niet meer over struikelt.
    new_text, moved_oldid_count = move_oldid_from_date(new_text)

    new_text, required_date_changes, optional_date_changes = process_dates(
        new_text, prompt_callback=date_prompt_callback
    )

    new_text, commons_changes = rename_commons(new_text, title=args.title)

    new_text, oldid_count = strip_bronvermelding_oldid(new_text)

    new_text, sandbox_count, sandbox_comment_count = remove_sandbox_header(new_text)

    real_changes = (
        lang_changes
        or commons_changes
        or required_date_changes
        or oldid_count
        or moved_oldid_count
        or sandbox_count
        or sandbox_comment_count
    )

    if not real_changes:
        print("✅ Geen wijzigingen nodig.")
        return

    # Bijzaken: alleen meegenomen als er al iets anders gewijzigd wordt
    new_text, moved_lang_count = move_language_into_cite(
        new_text, ask_language=ask_language
    )
    new_text, template_changes = rename_cite_templates(new_text)

    # Rapportage
    all_date_changes = required_date_changes + optional_date_changes

    if lang_changes:
        print("\n--- TAALWIJZIGINGEN ---")
        for c in lang_changes:
            print(f"  {c.old} → {c.new}")

    if all_date_changes:
        print("\n--- DATUMWIJZIGINGEN ---")
        for dc in all_date_changes:
            print(f"  {dc.old} → {dc.new}")

    if moved_lang_count:
        print(f"\n--- TAALSJABLOON NAAR TAAL= VERPLAATST ({moved_lang_count}×) ---")

    if template_changes:
        print("\n--- SJABLOONWIJZIGINGEN ---")
        for tc in template_changes:
            print(f"  {{{{{tc.old}}}}} → {{{{{tc.new}}}}} ({tc.count}×)")

    if commons_changes:
        print("\n--- COMMONSCAT-WIJZIGINGEN ---")
        for cc in commons_changes:
            print(f"  {{{{{cc.old}}}}} → {{{{{cc.new}}}}} ({cc.count}×)")

    if moved_oldid_count:
        print(f"\n--- OLDID UIT DATUM VERPLAATST ({moved_oldid_count}×) ---")

    if oldid_count:
        print(f"\n--- BRONVERMELDING OLDID VERWIJDERD ({oldid_count}×) ---")

    if sandbox_count:
        print(f"\n--- HOOFDING GEBRUIKERSKLADBLOK VERWIJDERD ({sandbox_count}×) ---")

    if sandbox_comment_count:
        print(f"\n--- KLADBLOKCOMMENT VERWIJDERD ({sandbox_comment_count}×) ---")

    print("\n--- DIFF ---")

    matcher = difflib.SequenceMatcher(None, old_text, new_text)
    opcodes = matcher.get_opcodes()

    # Voeg aaneengesloten niet-equal blokken samen
    merged: list[tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in opcodes:
        if tag == "equal":
            continue
        if merged and i1 <= merged[-1][1] + 80:
            # Dicht genoeg bij vorig blok → samenvoegen
            prev_i1, _, prev_j1, _ = merged[-1]
            merged[-1] = (prev_i1, i2, prev_j1, j2)
        else:
            merged.append((i1, i2, j1, j2))

    context = 60
    displayed: list[tuple[int, int, int, int]] = []
    for i1, i2, j1, j2 in merged:
        i1c = max(0, i1 - context)
        i2c = min(len(old_text), i2 + context)
        j1c = max(0, j1 - context)
        j2c = min(len(new_text), j2 + context)
        if displayed and i1c <= displayed[-1][1]:
            # Overlapt met vorig venster → samenvoegen
            pi1c, _, pj1c, _ = displayed[-1]
            displayed[-1] = (pi1c, i2c, pj1c, j2c)
        else:
            displayed.append((i1c, i2c, j1c, j2c))

    for i1c, i2c, j1c, j2c in displayed:
        print(f"  oud:   ...{old_text[i1c:i2c]}...")
        print(f"  nieuw: ...{new_text[j1c:j2c]}...")
        print()

    if args.dry_run:
        print("\n🧪 Dry-run: geen wijzigingen opgeslagen.")
        return

    confirm = input("\nWijzigingen opslaan? (j/n): ").lower()
    if confirm == "j":
        client.save_page(
            args.title,
            new_text,
            summary="Oplossen Categorie:Wikipedia:Hulpcategorie voor tijdelijk gebruik",
        )
        print("✅ Pagina opgeslagen.")
    else:
        print("❌ Niet opgeslagen.")


def rename_commons(text: str, title: str = "") -> tuple[str, list]:
    commons_pattern = re.compile(
        r"\{\{\s*Commons\s*\|\s*Category:([^|}\n]+?)(\|[^}]*)?\s*\}\}",
        re.IGNORECASE,
    )

    def normalize(s: str) -> str:
        return s.strip().replace("_", " ").lower()

    def commons_replacer(m: re.Match) -> str:
        category = m.group(1).strip()
        rest = m.group(2) or ""
        if normalize(category) == normalize(title) and not rest:
            return "{{Commonscat}}"
        return "{{Commonscat|" + category + rest + "}}"

    changes = []
    new_text, n = commons_pattern.subn(commons_replacer, text)
    if n:
        changes.append(
            SimpleNamespace(old="Commons |Category:...", new="Commonscat|...", count=n)
        )
    return new_text, changes


def rename_cite_templates(text: str) -> tuple[str, list]:
    changes = []
    for old, new in TEMPLATE_MAPPING.items():
        pattern = re.compile(
            r"\{\{\s*" + re.escape(old) + r"(\s*\||\s*\}\})", re.IGNORECASE
        )

        def replacer(m, new=new):
            return "{{" + new + m.group(1)

        new_text, n = pattern.subn(replacer, text)
        if n:
            changes.append(SimpleNamespace(old=old, new=new, count=n))
            text = new_text
    return text, changes


def rename_templates(text: str, title: str = "") -> tuple[str, list]:
    """Wrapper voor achterwaartse compatibiliteit (tests)."""
    text, commons_changes = rename_commons(text, title=title)
    text, cite_changes = rename_cite_templates(text)
    return text, commons_changes + cite_changes


def process_cite_blocks(
    text: str, mapping, prompt_callback, log_file
) -> tuple[str, list]:
    """Verwerk alleen taalvelden binnen cite-sjablonen."""
    all_changes = []
    result = []
    i = 0

    # Zoek naar het begin van een cite-sjabloon
    cite_start = re.compile(
        r"\{\{\s*Cite(?:er)?\s+(?:web|nieuws|boek|journal|tijdschrift|news|book|magazine|journal1|thesis)\b",
        re.IGNORECASE,
    )

    while i < len(text):
        m = cite_start.search(text, i)
        if not m:
            result.append(text[i:])
            break

        # Alles vóór het sjabloon ongewijzigd toevoegen
        result.append(text[i : m.start()])

        # Vind het einde van het sjabloon door accolades te tellen
        depth = 0
        j = m.start()
        while j < len(text):
            if text[j : j + 2] == "{{":
                depth += 1
                j += 2
            elif text[j : j + 2] == "}}":
                depth -= 1
                j += 2
                if depth == 0:
                    break
            else:
                j += 1

        block = text[m.start() : j]

        def prompt_with_context(value: str, block: str = block) -> str:
            print("\n⚠️  Onbekende taalwaarde in bronvermelding:")
            print(f"   {block}")
            return prompt_callback(value)

        processed_block, changes = process_text(
            block,
            mapping=mapping,
            prompt_callback=prompt_with_context if prompt_callback else None,
            log_file=log_file,
        )
        all_changes.extend(changes)
        result.append(processed_block)
        i = j

    return "".join(result), all_changes


LANG_BEFORE_CITE = re.compile(
    r"\{\{\s*(?P<code>[a-z]{2,3})\s*\}\}\s*(?=\{\{\s*Cite(?:er)?[ _])",
    re.IGNORECASE,
)
LANG_PARAM = re.compile(
    r"\|\s*(?:taal|language|lang)\s*=\s*(?P<value>[^|}]*?)\s*(?=\||\}\}$)"
)


def _template_end(text: str, start: int) -> int:
    """Positie direct na de }} die het sjabloon op start afsluit (-1 als die ontbreekt)."""
    depth, j = 0, start
    while j < len(text):
        if text[j : j + 2] == "{{":
            depth += 1
            j += 2
        elif text[j : j + 2] == "}}":
            depth -= 1
            j += 2
            if depth == 0:
                return j
        else:
            j += 1
    return -1


def move_language_into_cite(
    text: str,
    ask_language: Callable[[str, str, str], str | None] | None = None,
) -> tuple[str, int]:
    """Verplaats {{en}}{{Citeer web|...}} naar {{Citeer web|...|taal=en}}.

    Een lege taal= wordt ingevuld. Staat er al dezelfde taal in het
    citeersjabloon, dan vervalt alleen het losse taalsjabloon. Staat er een
    andere taal, dan bepaalt ask_language(bron, sjabloontaal, parametertaal)
    welke taal het wordt (None = overslaan); zonder ask_language blijft alles
    staan.
    """
    result: list[str] = []
    count = 0
    i = 0
    while True:
        m = LANG_BEFORE_CITE.search(text, i)
        if not m:
            result.append(text[i:])
            break
        code = m.group("code")
        end = _template_end(text, m.end())
        if not code.islower() or end < 0 or not wikipedia_exists(code):
            result.append(text[i : m.end()])
            i = m.end()
            continue

        cite = text[m.end() : end]
        existing = list(LANG_PARAM.finditer(cite))
        filled = [e for e in existing if e.group("value")]
        if filled:
            conflicting = [e for e in filled if e.group("value").lower() != code]
            if not conflicting:
                new_cite = cite
            else:
                chosen = (
                    ask_language(text[m.start() : end], code, conflicting[0]["value"])
                    if ask_language
                    else None
                )
                if not chosen:
                    result.append(text[i:end])  # overslaan: niet aankomen
                    i = end
                    continue
                new_cite = cite
                for e in reversed(filled):  # achteraan beginnen: posities kloppen
                    a, b = e.span("value")
                    new_cite = new_cite[:a] + chosen + new_cite[b:]
        elif existing:
            pos = existing[0].start("value")
            new_cite = cite[:pos] + code + cite[pos:]
        else:
            body = cite[:-2]
            stripped = body.rstrip()
            new_cite = stripped + "|taal=" + code + body[len(stripped) :] + "}}"

        result.append(text[i : m.start()])
        result.append(new_cite)
        count += 1
        i = end

    return "".join(result), count


BRONVERMELDING_START = re.compile(
    r"\{\{\s*Bronvermelding[ _]anderstalige[ _]Wikipedia\s*\|", re.IGNORECASE
)


def _looks_like_oldid(value: str) -> bool:
    """Een oldid is een puur getal dat geen geldige yyyymmdd-datum is."""
    v = value.strip()
    if not v.isdigit() or len(v) < 6:
        return False
    if len(v) == 8:
        from datetime import datetime

        try:
            datetime.strptime(v, "%Y%m%d")
            return False  # geldige datum, laten staan
        except ValueError:
            pass
    return True


def _split_params(inner: str) -> list[str]:
    """Splits sjablooninhoud op '|' op het hoogste niveau (niet binnen {{ }} of [[ ]])."""
    parts, buf, depth, i = [], [], 0, 0
    while i < len(inner):
        two = inner[i : i + 2]
        if two in ("{{", "[["):
            depth += 1
            buf.append(two)
            i += 2
        elif two in ("}}", "]]"):
            depth -= 1
            buf.append(two)
            i += 2
        elif inner[i] == "|" and depth == 0:
            parts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(inner[i])
            i += 1
    parts.append("".join(buf))
    return parts


def move_oldid_from_date(text: str) -> tuple[str, int]:
    """Verplaats een oldid die in de datumparameter staat naar oldid=.

    Ondersteunt zowel |datum=270948841 als positioneel |de|Titel|270948841.
    Een bestaande lege of 'oldid=...' placeholder wordt ingevuld.
    """
    result: list[str] = []
    count = 0
    i = 0
    while True:
        m = BRONVERMELDING_START.search(text, i)
        if not m:
            result.append(text[i:])
            break
        result.append(text[i : m.start()])

        # Einde van het sjabloon zoeken via accolades tellen
        depth, j = 0, m.start()
        while j < len(text):
            if text[j : j + 2] == "{{":
                depth += 1
                j += 2
            elif text[j : j + 2] == "}}":
                depth -= 1
                j += 2
                if depth == 0:
                    break
            else:
                j += 1
        block = text[m.start() : j]
        i = j

        parts = _split_params(block[2:-2])  # zonder {{ en }}
        name, params = parts[0], parts[1:]

        oldid_idx = None
        date_idx = None
        positional = 0
        for idx, p in enumerate(params):
            if "=" in p:
                key, _, val = p.partition("=")
                key = key.strip().lower()
                if key == "oldid":
                    oldid_idx = idx
                elif key == "datum" and _looks_like_oldid(val):
                    date_idx = idx
            else:
                positional += 1
                if positional == 3 and _looks_like_oldid(p):
                    date_idx = idx

        if date_idx is None:
            result.append(block)
            continue

        if oldid_idx is not None:
            existing = params[oldid_idx].partition("=")[2].strip()
            if existing not in ("", "..."):
                result.append(block)  # al een echte oldid, niet aankomen
                continue

        p = params[date_idx]
        value = (p.partition("=")[2] if "=" in p else p).strip()

        if oldid_idx is not None:
            params[oldid_idx] = "oldid=" + value
            del params[date_idx]
        elif "=" in p or positional == 3:
            # Laatste positionele (of named) parameter: direct vervangen
            params[date_idx] = "oldid=" + value
        else:
            # Er volgen nog positionele parameters: lege plek laten staan
            params[date_idx] = ""
            params.append("oldid=" + value)

        result.append("{{" + "|".join([name] + params) + "}}")
        count += 1

    return "".join(result), count


def strip_bronvermelding_oldid(text: str) -> tuple[str, int]:
    """Verwijder ongeldige oldid=... parameters uit Bronvermelding anderstalige Wikipedia."""
    pattern = re.compile(
        r"(\{\{\s*Bronvermelding anderstalige Wikipedia\s*\|[^}]*?)\|?\s*oldid=\.\.\.\s*([^}]*?\}\})",
        re.IGNORECASE,
    )
    new_text, n = pattern.subn(
        lambda m: m.group(1).rstrip("|").rstrip() + m.group(2), text
    )
    return new_text, n


_SANDBOX_HEADER = (
    r"\{\{\s*(?:(?:Sjabloon|Template)\s*:\s*)?"
    r"Hoofding[ _]+gebruikerskladblok\s*(?:\|[^{}]*)?\}\}"
)
_SANDBOX_COMMENT = r"<!--\s*Start hieronder je kladartikel\s*-->"
_SANDBOX_PART = rf"(?:{_SANDBOX_HEADER}|{_SANDBOX_COMMENT})"
SANDBOX_HEADER = re.compile(_SANDBOX_HEADER, re.IGNORECASE)
SANDBOX_COMMENT = re.compile(_SANDBOX_COMMENT, re.IGNORECASE)
SANDBOX_BLOCK = re.compile(
    rf"(?P<before>\n*)(?P<parts>{_SANDBOX_PART}(?:\s*{_SANDBOX_PART})*)"
    r"(?P<after>(?:[ \t]*\n)*)",
    re.IGNORECASE,
)


def remove_sandbox_header(text: str) -> tuple[str, int, int]:
    """Verwijder {{Hoofding gebruikerskladblok}} en de bijbehorende comment.

    De standaardcomment "Start hieronder je kladartikel" vervalt ook als het
    sjabloon er niet (meer) staat. Geeft de nieuwe tekst, het aantal sjablonen
    en het aantal comments terug.

    Aan het begin of eind van de pagina vervallen alle aangrenzende regeleindes;
    ertussenin blijft de grootste van de twee witruimtes (ervoor/erna) staan.
    """
    header_count = 0
    comment_count = 0

    def replacer(m: re.Match) -> str:
        nonlocal header_count, comment_count
        header_count += len(SANDBOX_HEADER.findall(m.group("parts")))
        comment_count += len(SANDBOX_COMMENT.findall(m.group("parts")))
        if m.start() == 0 or m.end() == len(text):
            return ""
        return "\n" * max(m.group("before").count("\n"), m.group("after").count("\n"))

    return SANDBOX_BLOCK.sub(replacer, text), header_count, comment_count


if __name__ == "__main__":
    main()
