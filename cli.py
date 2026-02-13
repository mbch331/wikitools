from __future__ import annotations

import argparse
import difflib
from pathlib import Path

from dotenv import load_dotenv

from fixer import process_text
from mapping import LanguageMapping
from wiki_client import WikiClient

API_URL = "https://nl.wikipedia.org/w/api.php"
LOG_FILE = Path("language_mapping_log.txt")
MAPPING_FILE = Path("data/language_mapping.json")


def extract_title(input_str: str) -> str:
    if input_str.startswith("http"):
        # Haal alles na '/wiki/'
        parts = input_str.split("/wiki/")
        if len(parts) == 2:
            return parts[1]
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
        title_input = input("Voer Wikipedia paginatitel in: ").strip()
        args.title = extract_title(title_input)

    client = WikiClient(rate_limit_seconds=1.0, max_retries=3)
    mapping = LanguageMapping(MAPPING_FILE)

    username, password = load_credentials()
    print("🔐 Inloggen...")
    client.login(username, password)

    print("📥 Pagina ophalen...")
    old_text = client.get_page(args.title)

    def prompt_callback(value: str) -> str:
        new_code = input(f"Onbekende taal '{value}', geef 2-lettercode: ").strip()
        mapping.add(value, new_code)
        return new_code

    new_text, changes = process_text(
        old_text,
        mapping=mapping,  # <- dit ontbrak
        prompt_callback=prompt_callback,
        log_file=LOG_FILE,
    )

    if not changes:
        print("✅ Geen wijzigingen nodig.")
        return

    print("\n--- WIJZIGINGEN ---")
    for c in changes:
        print(f"{c.old} → {c.new}")

    print("\n--- DIFF ---")
    diff = difflib.unified_diff(
        old_text.splitlines(), new_text.splitlines(), lineterm=""
    )
    print("\n".join(diff))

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


if __name__ == "__main__":
    main()
