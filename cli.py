from __future__ import annotations

import argparse
import difflib
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

from dotenv import load_dotenv

from date_fixer import process_dates
from fixer import process_text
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

    new_text, lang_changes = process_cite_blocks(
        old_text,
        mapping=mapping,
        prompt_callback=prompt_callback,
        log_file=LOG_FILE,
    )

    new_text, required_date_changes, optional_date_changes = process_dates(
        new_text, prompt_callback=date_prompt_callback
    )

    new_text, commons_changes = rename_commons(new_text, title=args.title)

    new_text, oldid_count = strip_bronvermelding_oldid(new_text)

    real_changes = (
        lang_changes or commons_changes or required_date_changes or oldid_count
    )

    if not real_changes:
        print("✅ Geen wijzigingen nodig.")
        return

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

    if template_changes:
        print("\n--- SJABLOONWIJZIGINGEN ---")
        for tc in template_changes:
            print(f"  {{{{{tc.old}}}}} → {{{{{tc.new}}}}} ({tc.count}×)")

    if commons_changes:
        print("\n--- COMMONSCAT-WIJZIGINGEN ---")
        for cc in commons_changes:
            print(f"  {{{{{cc.old}}}}} → {{{{{cc.new}}}}} ({cc.count}×)")

    if oldid_count:
        print(f"\n--- BRONVERMELDING OLDID VERWIJDERD ({oldid_count}×) ---")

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
        r"\{\{\s*Cite(?:er)?\s+(?:web|nieuws|boek|journal|tijdschrift|news|book|magazine|journal1)\b",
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


if __name__ == "__main__":
    main()
