#!/usr/bin/env python3
"""Verplaats volledige referenties uit de infobox naar het eerste gebruik in de tekst.

Als een infobox-parameter een volledige <ref name="X">...</ref> bevat en die
referentie verderop in de tekst als <ref name="X"/> wordt hergebruikt, dan
wordt de inhoud verplaatst: in de infobox komt <ref name="X"/> en het eerste
<ref name="X"/> in de lopende tekst krijgt de volledige inhoud. Zo blijft de
referentie werken, ook als de infobox-parameter niet (meer) getoond wordt.

De wijziging wordt na bevestiging opgeslagen met het account uit .env
(WIKI_USER en WIKI_PASS; bij voorkeur een bot-wachtwoord, Speciaal:BotPasswords).

Gebruik:
    reffix.py "Diggy Dex"
    reffix.py https://nl.wikipedia.org/wiki/Diggy_Dex
    reffix.py            (vraagt om de pagina)
    reffix.py "Diggy Dex" --dry-run   (alleen diff, niets opslaan)
"""

import argparse
import difflib
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import mwparserfromhell
import requests
from dotenv import load_dotenv

USER_AGENT = "reffix/0.1 (remko@remkodekeijzer.nl)"
DEFAULT_SUMMARY = (
    "Referentiefout opgelost: volledige referentie uit infobox verplaatst "
    "naar eerste gebruik in de tekst"
)


class WikiError(Exception):
    pass


@dataclass
class Page:
    title: str
    text: str
    revid: int
    timestamp: str
    curtimestamp: str


class WikiClient:
    def __init__(self, site: str, session: requests.Session | None = None):
        self.site = site
        self.api = f"https://{site}/w/api.php"
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT

    def _call(self, method: str, params: dict[str, str]) -> dict[str, Any]:
        params = {**params, "format": "json", "formatversion": "2"}
        if method == "GET":
            resp = self.session.get(self.api, params=params, timeout=30)
        else:
            resp = self.session.post(self.api, data=params, timeout=30)
        resp.raise_for_status()
        data: dict[str, Any] = resp.json()
        if "error" in data:
            error = data["error"]
            raise WikiError(f"{error.get('code')}: {error.get('info')}")
        return data

    def get(self, **params: str) -> dict[str, Any]:
        return self._call("GET", params)

    def post(self, **params: str) -> dict[str, Any]:
        return self._call("POST", params)

    def token(self, kind: str) -> str:
        data = self.get(action="query", meta="tokens", type=kind)
        return str(data["query"]["tokens"][f"{kind}token"])

    def fetch(self, title: str) -> Page:
        data = self.get(
            action="query",
            prop="revisions",
            rvprop="content|ids|timestamp",
            rvslots="main",
            titles=title,
            redirects="1",
            curtimestamp="1",
        )
        page = data["query"]["pages"][0]
        if page.get("missing") or page.get("invalid"):
            raise WikiError(f"Pagina bestaat niet: {title} ({self.site})")
        rev = page["revisions"][0]
        return Page(
            title=page["title"],
            text=rev["slots"]["main"]["content"],
            revid=rev["revid"],
            timestamp=rev["timestamp"],
            curtimestamp=data["curtimestamp"],
        )

    def login(self, user: str, password: str) -> None:
        if "@" in user:
            # Bot-wachtwoord (Gebruiker@botnaam)
            data = self.post(
                action="login",
                lgname=user,
                lgpassword=password,
                lgtoken=self.token("login"),
            )
            result = data["login"]
            if result["result"] != "Success":
                raise WikiError(f"Inloggen mislukt: {result.get('reason', result)}")
        else:
            # Hoofdaccount: action=login ondersteunt dat niet, clientlogin wel
            data = self.post(
                action="clientlogin",
                username=user,
                password=password,
                logintoken=self.token("login"),
                loginreturnurl=f"https://{self.site}/",
            )
            result = data["clientlogin"]
            if result["status"] != "PASS":
                raise WikiError(f"Inloggen mislukt: {result.get('message', result)}")

    def edit(self, page: Page, text: str, summary: str, minor: bool) -> dict[str, Any]:
        params = {
            "action": "edit",
            "title": page.title,
            "text": text,
            "summary": summary,
            "baserevid": str(page.revid),
            "basetimestamp": page.timestamp,
            "starttimestamp": page.curtimestamp,
            "nocreate": "1",
            "assert": "user",
            "token": self.token("csrf"),
        }
        if minor:
            params["minor"] = "1"
        result: dict[str, Any] = self.post(**params)["edit"]
        if result.get("result") != "Success":
            raise WikiError(f"Opslaan mislukt: {result}")
        return result


def parse_input(page: str, default_site: str) -> tuple[str, str]:
    """Geef (site, titel) terug voor een paginanaam of een Wikipedia-URL."""
    page = page.strip()
    if re.match(r"^https?://", page):
        url = urlparse(page)
        site = url.netloc
        if url.path.startswith("/wiki/"):
            title = url.path[len("/wiki/") :]
        else:
            title = parse_qs(url.query).get("title", [""])[0]
        title = unquote(title)
    else:
        site, title = default_site, page
    title = title.replace("_", " ").strip()
    if not title:
        sys.exit(f"Kan geen paginanaam halen uit: {page}")
    return site, title


def credentials() -> tuple[str, str]:
    load_dotenv(Path(__file__).resolve().parent / ".env")
    user, password = os.environ.get("WIKI_USER"), os.environ.get("WIKI_PASS")
    if not user or not password:
        sys.exit("WIKI_USER en/of WIKI_PASS ontbreken (in .env of de omgeving).")
    return user, password


def is_ref(node) -> bool:
    return str(node.tag).strip().lower() == "ref"


def ref_name(tag) -> str | None:
    if not tag.has("name"):
        return None
    return str(tag.get("name").value).strip()


def is_empty(tag) -> bool:
    return tag.self_closing or not str(tag.contents).strip()


def find_infobox(code):
    for template in code.filter_templates(recursive=False):
        if str(template.name).strip().lower().startswith("infobox"):
            return template
    return None


def fix_refs(wikitext: str) -> tuple[str, list[str]]:
    code = mwparserfromhell.parse(wikitext)
    infobox = find_infobox(code)
    if infobox is None:
        return wikitext, ["Geen infobox gevonden."]

    infobox_refs = [
        tag
        for param in infobox.params
        for tag in param.value.filter_tags(matches=is_ref)
    ]
    infobox_ids = {id(tag) for tag in infobox_refs}
    body_refs = [
        tag for tag in code.filter_tags(matches=is_ref) if id(tag) not in infobox_ids
    ]

    messages = []
    for ref in infobox_refs:
        name = ref_name(ref)
        if not name or is_empty(ref):
            continue
        target = next((t for t in body_refs if ref_name(t) == name), None)
        if target is None:
            messages.append(
                f'"{name}": wordt niet hergebruikt in de tekst, overgeslagen.'
            )
            continue
        if not is_empty(target):
            messages.append(f'"{name}": staat al volledig in de tekst, overgeslagen.')
            continue

        contents = ref.contents
        ref.contents = ""
        ref.self_closing = True
        ref.padding = ""
        target.self_closing = False
        target.padding = ""
        target.contents = contents
        target.closing_tag = "ref"
        messages.append(
            f'"{name}": volledige referentie verplaatst naar het eerste gebruik in de tekst.'
        )

    return str(code), messages


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verplaats volledige referenties uit de infobox naar de lopende tekst."
    )
    parser.add_argument("page", nargs="?", help="paginanaam (Diggy Dex) of URL")
    parser.add_argument(
        "--site",
        default="nl.wikipedia.org",
        help="wiki bij opgave van een paginanaam (standaard: nl.wikipedia.org)",
    )
    parser.add_argument(
        "-o", "--output", help="sla de nieuwe wikitext ook op in dit bestand"
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="niet opslaan op de wiki, alleen de diff tonen",
    )
    parser.add_argument(
        "-y", "--yes", action="store_true", help="opslaan zonder bevestiging"
    )
    parser.add_argument(
        "-m", "--summary", default=DEFAULT_SUMMARY, help="bewerkingssamenvatting"
    )
    parser.add_argument(
        "--minor", action="store_true", help="markeer als kleine bewerking"
    )
    args = parser.parse_args()

    page_input = args.page or input("Pagina (naam of URL): ")
    site, title = parse_input(page_input, args.site)
    client = WikiClient(site)
    try:
        page = client.fetch(title)
    except WikiError as e:
        sys.exit(str(e))
    print(f"Pagina: {page.title} ({site})")

    new, messages = fix_refs(page.text)
    for message in messages:
        print(f"  - {message}")
    if new == page.text:
        print("Geen wijzigingen nodig.")
        return

    sys.stdout.writelines(
        difflib.unified_diff(
            page.text.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"{page.title} (huidig)",
            tofile=f"{page.title} (nieuw)",
            n=0,
        )
    )
    if args.output:
        Path(args.output).write_text(new, encoding="utf-8")
        print(f"\nNieuwe wikitext opgeslagen in: {args.output}")
    if args.dry_run:
        print("\nDry run: niets opgeslagen op de wiki.")
        return

    if not args.yes:
        answer = input(f"\nWijziging opslaan op {site}? [j/N] ")
        if answer.strip().lower() not in ("j", "ja", "y", "yes"):
            print("Niet opgeslagen.")
            return

    user, password = credentials()
    try:
        client.login(user, password)
        result = client.edit(page, new, args.summary, args.minor)
    except WikiError as e:
        sys.exit(str(e))
    if result.get("nochange"):
        print("Geen wijziging opgeslagen (tekst was al gelijk).")
    else:
        print(
            f"Opgeslagen als {user.split('@')[0]}: https://{site}/w/index.php?"
            f"diff={result['newrevid']}&oldid={result['oldrevid']}"
        )


if __name__ == "__main__":
    main()
