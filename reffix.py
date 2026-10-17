#!/usr/bin/env python3
"""Los referentiefouten op Wikipedia-pagina's op.

1. Dubbel gedefinieerde referenties ("de naam X wordt meerdere keren met
   andere inhoud gedefinieerd"): de varianten worden getoond en per conflict
   kies je welke variant de naam houdt. De andere varianten worden daarmee
   samengevoegd of krijgen een nieuwe naam.

2. Referenties in de infobox: als een infobox-parameter een volledige
   <ref name="X">...</ref> bevat en die referentie verderop in de tekst als
   <ref name="X"/> wordt hergebruikt, dan wordt de inhoud verplaatst naar het
   eerste gebruik in de tekst. Zo blijft de referentie werken, ook als de
   infobox-parameter niet (meer) getoond wordt.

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
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import mwparserfromhell
import requests
from dotenv import load_dotenv

USER_AGENT = "reffix/0.1 (remko@remkodekeijzer.nl)"
SUMMARY_PREFIX = "Referentiefouten opgelost: "
MAX_SUMMARY = 480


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


# --- ref-hulpfuncties -------------------------------------------------------


def is_ref(node) -> bool:
    return str(node.tag).strip().lower() == "ref"


def ref_name(tag) -> str | None:
    if not tag.has("name"):
        return None
    return str(tag.get("name").value).strip()


def ref_group(tag) -> str:
    return str(tag.get("group").value).strip() if tag.has("group") else ""


def is_empty(tag) -> bool:
    return tag.self_closing or not str(tag.contents).strip()


def make_short(tag) -> None:
    tag.contents = ""
    tag.self_closing = True
    tag.padding = ""


def set_contents(tag, contents) -> None:
    tag.self_closing = False
    tag.padding = ""
    tag.contents = contents
    tag.closing_tag = "ref"


def rename(tag, name: str) -> None:
    attr = tag.get("name")
    attr.value = name
    attr.quotes = '"'


# --- dubbel gedefinieerde referenties ----------------------------------------


@dataclass
class Occurrence:
    tag: Any
    line: int
    context: str
    section: str = ""

    def where(self) -> str:
        section = f" (§ {self.section})" if self.section else ""
        return f"regel {self.line}{section}: {self.context}"


@dataclass
class Variant:
    contents: str
    definitions: list[Occurrence] = field(default_factory=list)


@dataclass
class Conflict:
    name: str
    group: str
    variants: list[Variant]
    reuses: list[Occurrence]


def context_before(text: str, pos: int, width: int = 70) -> str:
    """De tekst op dezelfde regel vlak voor pos, zonder andere refs erin."""
    window = text[max(0, pos - 600) : pos]
    window = re.sub(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>", "", window, flags=re.S | re.I)
    window = window.rsplit("</ref>", 1)[-1].rsplit("\n", 1)[-1]
    window = " ".join(window.split())
    return ("…" + window[-width:]) if len(window) > width else window


def locate(text: str, tags: list) -> list[Occurrence]:
    """Zoek regelnummer en context van elke tag (in documentvolgorde)."""
    next_start: dict[str, int] = {}
    result = []
    for tag in tags:
        markup = str(tag)
        pos = text.find(markup, next_start.get(markup, 0))
        if pos < 0:
            result.append(Occurrence(tag, 0, ""))
            continue
        next_start[markup] = pos + len(markup)
        headings = re.findall(r"^=+\s*(.*?)\s*=+\s*$", text[:pos], flags=re.M)
        result.append(
            Occurrence(
                tag,
                text.count("\n", 0, pos) + 1,
                context_before(text, pos),
                headings[-1] if headings else "",
            )
        )
    return result


def find_conflicts(code, text: str) -> list[Conflict]:
    occurrences = locate(text, code.filter_tags(matches=is_ref))
    by_key: dict[tuple[str, str], list[Occurrence]] = {}
    for occ in occurrences:
        name = ref_name(occ.tag)
        if name:
            by_key.setdefault((ref_group(occ.tag), name), []).append(occ)

    conflicts = []
    for (group, name), occs in by_key.items():
        variants: dict[str, Variant] = {}
        for occ in occs:
            if not is_empty(occ.tag):
                contents = str(occ.tag.contents)
                variants.setdefault(
                    contents.strip(), Variant(contents)
                ).definitions.append(occ)
        if len(variants) > 1:
            reuses = [occ for occ in occs if is_empty(occ.tag)]
            conflicts.append(Conflict(name, group, list(variants.values()), reuses))
    return conflicts


def template_differences(variants: list[Variant]) -> list[tuple[str, list[str]]]:
    """Verschillende parameters als elke variant precies één sjabloon is."""
    templates = []
    for variant in variants:
        parsed = mwparserfromhell.parse(variant.contents.strip())
        nodes = parsed.filter_templates(recursive=False)
        if len(nodes) != 1 or str(nodes[0]) != str(parsed):
            return []
        templates.append(nodes[0])

    rows = []
    names = [str(t.name).strip() for t in templates]
    if len({n.lower() for n in names}) > 1:
        rows.append(("(sjabloon)", names))
    keys: list[str] = []
    for template in templates:
        for param in template.params:
            key = str(param.name).strip()
            if key not in keys:
                keys.append(key)
    for key in keys:
        values = [
            str(t.get(key).value).strip() if t.has(key) else "—" for t in templates
        ]
        if len(set(values)) > 1:
            rows.append((key, values))
    return rows


def describe(conflict: Conflict) -> str:
    label = f'"{conflict.name}"' + (
        f' (groep "{conflict.group}")' if conflict.group else ""
    )
    count = sum(len(v.definitions) for v in conflict.variants)
    lines = [
        "",
        "=" * 78,
        f"De naam {label} wordt {count}x gedefinieerd met "
        f"{len(conflict.variants)} verschillende inhouden:",
    ]
    for i, variant in enumerate(conflict.variants, 1):
        lines.append("")
        lines.append(f"  [{i}] {variant.contents.strip()}")
        lines += [f"      {occ.where()}" for occ in variant.definitions]
    differences = template_differences(conflict.variants)
    if differences:
        lines += ["", "  Verschillen:"]
        for key, values in differences:
            lines.append(f"    {key}:")
            lines += [f"      [{i}] {v}" for i, v in enumerate(values, 1)]
    if conflict.reuses:
        lines += ["", f'  Korte verwijzingen <ref name="{conflict.name}"/>:']
        lines += [f"      {occ.where()}" for occ in conflict.reuses]
    return "\n".join(lines)


def ask_keep(conflict: Conflict, ask: Callable[[str], str]) -> int | None:
    n = len(conflict.variants)
    while True:
        answer = (
            ask(
                f'\nWelke variant houdt de naam "{conflict.name}"? '
                f"[1-{n}, Enter=1, o=overslaan] "
            )
            .strip()
            .lower()
        )
        if answer == "":
            return 0
        if answer == "o":
            return None
        if answer.isdigit() and 1 <= int(answer) <= n:
            return int(answer) - 1
        print("Ongeldige keuze.")


def ask_new_name(
    conflict: Conflict,
    index: int,
    keep: int,
    taken: set[str],
    ask: Callable[[str], str],
) -> str | None:
    suggestion = conflict.name
    counter = 2
    while suggestion in taken:
        suggestion = f"{conflict.name}-{counter}"
        counter += 1
    while True:
        answer = ask(
            f"Variant {index + 1}: Enter = samenvoegen met variant {keep + 1}, "
            f'h = hernoemen naar "{suggestion}", of typ een nieuwe naam: '
        ).strip()
        if answer == "":
            return None
        name = suggestion if answer.lower() == "h" else answer
        if re.search(r'["<>]', name):
            print('Een naam mag geen ", < of > bevatten.')
        elif name in taken:
            print(f'De naam "{name}" is al in gebruik.')
        else:
            return name


def resolve_conflict(
    conflict: Conflict, keep: int, renames: dict[int, str]
) -> list[str]:
    """Pas de keuze toe; geeft samenvattingen van de wijzigingen terug."""
    kept = conflict.variants[keep]
    # Alle definities die de oorspronkelijke naam houden: de eerste krijgt de
    # inhoud van de gekozen variant, de rest wordt een korte verwijzing.
    same_name = sorted(
        (
            occ
            for i, v in enumerate(conflict.variants)
            if i not in renames
            for occ in v.definitions
        ),
        key=lambda occ: occ.line,
    )
    set_contents(same_name[0].tag, kept.contents)
    for occ in same_name[1:]:
        make_short(occ.tag)

    changes = []
    merged = len(conflict.variants) - len(renames) - 1
    if merged:
        changes.append(f'ref "{conflict.name}" samengevoegd')
    for i, new_name in renames.items():
        definitions = conflict.variants[i].definitions
        for occ in definitions:
            rename(occ.tag, new_name)
        for occ in definitions[1:]:
            make_short(occ.tag)
        changes.append(f'ref "{conflict.name}" deels hernoemd naar "{new_name}"')
    return changes


def fix_duplicates(
    wikitext: str, ask: Callable[[str], str] | None = None
) -> tuple[str, list[str]]:
    """Vraag per conflict welke variant blijft; geeft (nieuwe tekst, wijzigingen)."""
    ask = ask or input
    code = mwparserfromhell.parse(wikitext)
    conflicts = find_conflicts(code, wikitext)
    taken = {
        name for tag in code.filter_tags(matches=is_ref) if (name := ref_name(tag))
    }
    changes = []
    for conflict in conflicts:
        print(describe(conflict))
        keep = ask_keep(conflict, ask)
        if keep is None:
            print(f'"{conflict.name}" overgeslagen.')
            continue
        renames = {}
        for i in range(len(conflict.variants)):
            if i != keep:
                new_name = ask_new_name(conflict, i, keep, taken, ask)
                if new_name:
                    renames[i] = new_name
                    taken.add(new_name)
        changes += resolve_conflict(conflict, keep, renames)
    return str(code), changes


# --- referenties in de infobox -----------------------------------------------


def find_infobox(code):
    for template in code.filter_templates(recursive=False):
        if str(template.name).strip().lower().startswith("infobox"):
            return template
    return None


def fix_refs(wikitext: str) -> tuple[str, list[str], list[str]]:
    """Geeft (nieuwe tekst, wijzigingen, meldingen) terug."""
    code = mwparserfromhell.parse(wikitext)
    infobox = find_infobox(code)
    if infobox is None:
        return wikitext, [], ["Geen infobox gevonden."]

    infobox_refs = [
        tag
        for param in infobox.params
        for tag in param.value.filter_tags(matches=is_ref)
    ]
    infobox_ids = {id(tag) for tag in infobox_refs}
    body_refs = [
        tag for tag in code.filter_tags(matches=is_ref) if id(tag) not in infobox_ids
    ]

    changes, notes = [], []
    for ref in infobox_refs:
        name = ref_name(ref)
        if not name or is_empty(ref):
            continue
        target = next(
            (
                t
                for t in body_refs
                if ref_name(t) == name and ref_group(t) == ref_group(ref)
            ),
            None,
        )
        if target is None:
            notes.append(f'"{name}": wordt niet hergebruikt in de tekst, overgeslagen.')
            continue
        if not is_empty(target):
            notes.append(f'"{name}": staat al volledig in de tekst, overgeslagen.')
            continue

        contents = ref.contents
        make_short(ref)
        set_contents(target, contents)
        changes.append(f'ref "{name}" uit infobox naar tekst verplaatst')

    return str(code), changes, notes


def build_summary(changes: list[str]) -> str:
    summary = SUMMARY_PREFIX + "; ".join(changes)
    return summary if len(summary) <= MAX_SUMMARY else summary[: MAX_SUMMARY - 1] + "…"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Los referentiefouten op: dubbele definities en refs in de infobox."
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
        "-y",
        "--yes",
        action="store_true",
        help="opslaan zonder bevestiging (keuzes bij dubbele refs worden nog wel gevraagd)",
    )
    parser.add_argument(
        "-m", "--summary", help="bewerkingssamenvatting (standaard: automatisch)"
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

    try:
        new, changes = fix_duplicates(page.text)
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nAfgebroken, niets gewijzigd.")
    new, infobox_changes, notes = fix_refs(new)
    changes += infobox_changes
    print()
    for message in notes:
        print(f"  - {message}")
    for message in changes:
        print(f"  + {message}")
    if new == page.text:
        print("Geen wijzigingen nodig.")
        return

    print()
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

    summary = args.summary or build_summary(changes)
    if not args.yes:
        print(f"\nSamenvatting: {summary}")
        try:
            answer = input(f"Wijziging opslaan op {site}? [j/N] ")
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer.strip().lower() not in ("j", "ja", "y", "yes"):
            print("Niet opgeslagen.")
            return

    user, password = credentials()
    try:
        client.login(user, password)
        result = client.edit(page, new, summary, args.minor)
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
