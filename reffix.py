#!/usr/bin/env python3
"""Los referentiefouten op Wikipedia-pagina's op.

1. Dubbel gedefinieerde referenties ("de naam X wordt meerdere keren met
   andere inhoud gedefinieerd"): de varianten worden getoond en per conflict
   kies je welke variant de naam houdt. De andere varianten worden daarmee
   samengevoegd of krijgen een nieuwe naam.

2. Citeer web zonder url of titel ("Kan Citeer web niet gebruiken, vanwege
   ontbrekende parameters url en/of titel"): zonder url wordt het een gewone
   bronvermelding (of wordt de archiefurl gebruikt); zonder titel wordt de
   titel via de url opgehaald, of gevraagd/gegenereerd.

3. Referenties in de infobox: als een infobox-parameter een volledige
   <ref name="X">...</ref> bevat en die referentie verderop in de tekst als
   <ref name="X"/> wordt hergebruikt, dan wordt de inhoud verplaatst naar het
   eerste gebruik in de tekst. Zo blijft de referentie werken, ook als de
   infobox-parameter niet (meer) getoond wordt.

4. Numerieke namen ("Onjuist label <ref>; de naam mag niet slechts een geheel
   getal zijn"): <ref name="2018"> wordt <ref name=":2018">.

5. Groep zonder lijst ("Er bestaat een label <ref> voor de groep X, maar er is
   geen bijbehorend label <references group=X/>"): {{References|group=X}}
   wordt toegevoegd in de appendix, of anders direct onder {{References}}.

6. Geneste referenties: een <ref> met daarin een <ref>, {{Sfn}} of {{Efn}}
   werkt niet (en geeft vaak een misleidende melding als bij 5). De buitenste
   wordt {{Efn|...}} (groep kleine-letter) of {{#tag:ref|...}}. Een dubbele
   ref (<ref>[url<ref>{{Citeer web|url=url...}}</ref>]</ref>) wordt
   teruggebracht tot de binnenste.

7. Lege referenties: <ref />, <ref></ref> (zonder naam) worden verwijderd.

8. Citeer tijdschrift zonder datum ("vanwege ontbrekende parameter datum"),
   maar met jaar: jaar wordt datum.

9. Citeer web met maar een van archiefurl en archiefdatum: staat de Wayback-url
   in url, dan wordt die archiefurl en de oorspronkelijke url weer url; een
   ontbrekende archiefdatum komt uit de Wayback-url. Links naar archive.today
   (geblokkeerd) worden vervangen door de Wayback-momentopname het dichtst bij
   die datum, of verwijderd als er geen is.

10. Ongeldige toegang in citeersjablonen (geldig: registratie, beperkt,
    abonnement): bekende fouten (beperk -> beperkt) worden verbeterd, een
    datum gaat naar bezochtdatum (of wordt leeggehaald als die al gevuld
    is), voor andere waardes wordt gevraagd wat het moet worden.

Bijkomend: als er iets gewijzigd wordt, worden Engelse citeersjablonen
({{Cite web}} enz.) meteen hernoemd naar de Nederlandse ({{Citeer web}} enz.).
Dat alleen is geen reden voor een bewerking.

Pagina's met {{Schrijfwedstrijd}} worden overgeslagen.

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
import html
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

import mwparserfromhell
import requests
from bs4 import BeautifulSoup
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

    def language_templates(self, codes: set[str]) -> dict[str, str]:
        """Kies per taalcode het taalsjabloon: {{es}}, of {{Taal-es}} als nodig.

        De korte vorm wordt gebruikt als Sjabloon:Es doorverwijst naar
        Sjabloon:Taal-es of niet bestaat; dat laatste levert een ontbrekend
        sjabloon op, dat later met de hand wordt nagelopen. Alleen als
        Sjabloon:Es iets anders is, wordt het {{Taal-es}}.
        """

        def short(code: str) -> str:
            return f"Sjabloon:{code[:1].upper()}{code[1:]}"

        data = self.get(
            action="query",
            titles="|".join(short(c) for c in sorted(codes)),
            redirects="1",
        )
        redirects = {r["from"]: r["to"] for r in data["query"].get("redirects", [])}
        existing = {
            page["title"]
            for page in data["query"]["pages"]
            if not page.get("missing") and not page.get("invalid")
        }
        result = {}
        for code in codes:
            title = short(code)
            if title in redirects:
                is_other = redirects[title] != f"Sjabloon:Taal-{code}"
            else:
                is_other = title in existing
            result[code] = f"Taal-{code}" if is_other else code
        return result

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


# --- numerieke namen ----------------------------------------------------------


def fix_numeric_names(wikitext: str) -> tuple[str, list[str], list[str]]:
    """Zet een dubbele punt voor namen die alleen uit cijfers bestaan.

    Geeft (nieuwe tekst, wijzigingen, meldingen) terug.
    """
    code = mwparserfromhell.parse(wikitext)
    refs = code.filter_tags(matches=is_ref)
    taken = {name for tag in refs if (name := ref_name(tag))}
    by_name: dict[str, list] = {}
    for tag in refs:
        name = ref_name(tag)
        if name and re.fullmatch(r"[0-9]+", name):
            by_name.setdefault(name, []).append(tag)

    changes, notes = [], []
    for name, tags in by_name.items():
        new_name = f":{name}"
        if new_name in taken:
            notes.append(f'"{name}": de naam "{new_name}" bestaat al, overgeslagen.')
            continue
        for tag in tags:
            rename(tag, new_name)
        taken.add(new_name)
        changes.append(f'ref "{name}" hernoemd naar "{new_name}"')
    return str(code), changes, notes


# --- lege referenties ------------------------------------------------------


def fix_empty_refs(wikitext: str) -> tuple[str, list[str], list[str]]:
    """Verwijder refs zonder naam en zonder inhoud (<ref />, <ref></ref>).

    Geeft (nieuwe tekst, wijzigingen, meldingen) terug.
    """
    code = mwparserfromhell.parse(wikitext)
    empty = [
        tag
        for tag in code.filter_tags(matches=is_ref)
        if not ref_name(tag) and is_empty(tag)
    ]
    for tag in empty:
        code.remove(tag)
    changes = [f"{len(empty)}x lege ref verwijderd"] if empty else []
    return str(code), changes, []


# --- groepen zonder referentielijst ----------------------------------------

# Sjabloon:References en de doorverwijzingen ernaartoe (kleine letters)
REFERENCES = {"references", "referenties", "refs", "reflist"}
# Sjablonen met een vaste groep: {{Efn}} maakt refs, {{Notelist}} de lijst
EFN_GROUP = {"efn": "kleine-letter"}
NOTELIST_GROUP = {"notelist": "kleine-letter"}


def template_name(template) -> str:
    return str(template.name).strip().replace("_", " ").lower()


def template_group(template, default: str = "") -> str:
    if not template.has("group"):
        return default
    return str(template.get("group").value).strip().strip("\"'").strip()


def is_references_tag(node) -> bool:
    return str(node.tag).strip().lower() == "references"


def is_list(node) -> bool:
    """{{References}}, {{Notelist}} of <references/>."""
    if isinstance(node, mwparserfromhell.nodes.Tag):
        return is_references_tag(node)
    return template_name(node) in REFERENCES | NOTELIST_GROUP.keys()


def list_group(node) -> str:
    if isinstance(node, mwparserfromhell.nodes.Tag):
        return ref_group(node).strip("\"'")
    return template_group(node, NOTELIST_GROUP.get(template_name(node), ""))


def used_groups(code) -> list[str]:
    groups = [ref_group(tag).strip("\"'") for tag in code.filter_tags(matches=is_ref)]
    groups += [
        EFN_GROUP[name]
        for template in code.filter_templates()
        if (name := template_name(template)) in EFN_GROUP
    ]
    return list(dict.fromkeys(g for g in groups if g))


def lists(code) -> list:
    nodes = mwparserfromhell.nodes
    return [n for n in code.filter(forcetype=(nodes.Tag, nodes.Template)) if is_list(n)]


def appendix_contents(template) -> str:
    return str(template.get("2").value).strip() if template.has("2") else ""


def fix_missing_groups(wikitext: str) -> tuple[str, list[str], list[str]]:
    """Voeg {{References|group=X}} toe voor groepen zonder referentielijst.

    In de appendix direct na de hoofdlijst (of aan het eind van de appendix),
    zonder appendix direct na de hoofdlijst. Een lege {{Appendix}} krijgt
    {{References}} en de nieuwe lijst als inhoud. Geeft (tekst, wijzigingen,
    meldingen) terug.
    """
    code = mwparserfromhell.parse(wikitext)
    listed = {list_group(node) for node in lists(code)}
    missing = [g for g in used_groups(code) if g not in listed]
    if not missing:
        return wikitext, [], []

    appendices = [t for t in code.filter_templates() if template_name(t) == "appendix"]
    appendix = next((t for t in appendices if appendix_contents(t)), None)
    if appendix is None and appendices:
        # Zonder inhoud toont {{Appendix}} zelf {{References}}; vul die expliciet in
        lines = "".join(f"\n{{{{References|group={g}}}}}" for g in missing)
        contents = f"\n{{{{References}}}}{lines}\n"
        if appendices[0].has("2"):
            appendices[0].get("2").value = contents
        else:
            appendices[0].add("2", contents)
        changes = [f'referentielijst voor groep "{g}" toegevoegd' for g in missing]
        return str(code), changes, []
    scope = appendix.get("2").value if appendix else code
    main = next((n for n in lists(scope) if list_group(n) == ""), None)
    if main is None and appendix is None:
        return (
            wikitext,
            [],
            [
                f'Groep "{g}" heeft geen lijst en er is geen {{{{References}}}} '
                "om die onder te zetten, overgeslagen."
                for g in missing
            ],
        )

    name = "References"
    if isinstance(main, mwparserfromhell.nodes.Template):
        name = str(main.name).strip()
    addition = "".join(f"\n{{{{{name}|group={g}}}}}" for g in missing)
    if main is not None:
        scope.insert_after(main, addition)
    elif appendix is not None:
        value = str(scope)
        stripped = value.rstrip()
        appendix.get("2").value = stripped + addition + value[len(stripped) :]
    changes = [f'referentielijst voor groep "{g}" toegevoegd' for g in missing]
    return str(code), changes, []


# --- geneste referenties ---------------------------------------------------

# Sjablonen die zelf een <ref> maken (kleine letters)
REF_TEMPLATES = {"sfn", "sfnp", "efn", "refn", "r"}


def makes_ref(node) -> bool:
    if isinstance(node, mwparserfromhell.nodes.Tag):
        return is_ref(node)
    if isinstance(node, mwparserfromhell.nodes.Template):
        name = template_name(node)
        return name in REF_TEMPLATES or name.startswith("#tag:ref")
    return False


def as_template(tag) -> str | None:
    """De ref als {{Efn}} of {{#tag:ref}}; None als de inhoud dat niet toelaat."""
    contents = mwparserfromhell.parse(str(tag.contents).strip())
    top_text = "".join(
        str(n) for n in contents.nodes if isinstance(n, mwparserfromhell.nodes.Text)
    )
    if "{{" in top_text or "}}" in top_text:
        return None
    for node in contents.nodes:
        if isinstance(node, mwparserfromhell.nodes.Text):
            node.value = node.value.replace("|", "{{!}}")
    text = str(contents)
    group, name = ref_group(tag), ref_name(tag)
    if group == EFN_GROUP["efn"]:
        param = f"1={text}" if "=" in top_text else text
        return f"{{{{Efn|{param}" + (f"|name={name}" if name else "") + "}}"
    attrs = (f"|group={group}" if group else "") + (f"|name={name}" if name else "")
    return f"{{{{#tag:ref|{text}{attrs}}}}}"


def doubled_ref(tag) -> str | None:
    """Een dubbele ref: <ref>[url<ref>bron</ref>]</ref>, met daarbuiten alleen
    (een stuk van) een url die ook in de binnenste staat. Geeft de binnenste
    ref terug (met de attributen van de buitenste); anders None.
    """
    inner = tag.contents.filter(matches=makes_ref)
    if len(inner) != 1 or not isinstance(inner[0], mwparserfromhell.nodes.Tag):
        return None
    inner = inner[0]
    if is_empty(inner) or (tag.attributes and inner.attributes):
        return None
    rest = str(tag.contents).replace(str(inner), "", 1).strip().strip("[]").strip()
    if rest and not (
        re.fullmatch(r"https?://\S+", rest) and rest in str(inner.contents)
    ):
        return None
    if tag.attributes:
        set_contents(tag, inner.contents)
        return str(tag)
    return str(inner)


def fix_nested_refs(wikitext: str) -> tuple[str, list[str], list[str]]:
    """Zet een <ref> met een geneste referentie om naar een sjabloon.

    Een dubbele ref (zie doubled_ref) wordt teruggebracht tot de binnenste.
    Geeft (nieuwe tekst, wijzigingen, meldingen) terug.
    """
    code = mwparserfromhell.parse(wikitext)
    changes, notes = [], []
    for occ in locate(wikitext, code.filter_tags(matches=is_ref)):
        tag = occ.tag
        if is_empty(tag) or not tag.contents.filter(matches=makes_ref):
            continue
        replacement = doubled_ref(tag)
        if replacement is not None:
            code.replace(tag, replacement)
            changes.append("dubbele ref opgeschoond")
            continue
        replacement = as_template(tag)
        if replacement is None:
            notes.append(
                f"Geneste ref op regel {occ.line} niet omgezet: lastige inhoud."
            )
            continue
        code.replace(tag, replacement)
        target = "{{Efn}}" if replacement.startswith("{{Efn") else "{{#tag:ref}}"
        changes.append(f"ref met geneste ref omgezet naar {target}")
    return str(code), list(dict.fromkeys(changes)), notes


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
    window = re.sub(r"<ref[^>]*>\s*$", "", window, flags=re.I)
    window = " ".join(window.split())
    return ("…" + window[-width:]) if len(window) > width else window


def locate(text: str, tags: list) -> list[Occurrence]:
    """Zoek regelnummer en context van elke node (in documentvolgorde)."""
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


# --- Citeer web zonder url of titel ------------------------------------------

# Sjabloon:Citeer web en de doorverwijzingen ernaartoe (kleine letters)
CITEER_WEB = {"citeer web", "cite web", "citeweb", "voetnoot web"}
# Parameters met hun aliassen, zoals in de TemplateData van Citeer web
ALIASES = {
    "url": ["url", "URL"],
    "titel": ["titel", "title"],
    "achternaam": ["achternaam", "last", "author"],
    "voornaam": ["voornaam", "first"],
    "auteur": ["auteur"],
    "medeauteurs": ["medeauteurs", "coauthors"],
    "datum": ["datum", "date"],
    "jaar": ["jaar", "year"],
    "maand": ["maand", "month"],
    "werk": ["werk", "work", "website"],
    "uitgever": ["uitgever", "publisher"],
    "taal": ["taal", "lang", "language"],
    "formaat": ["formaat", "format"],
    "citaat": ["citaat", "quote"],
    "pagina's": ["pagina's", "paginas", "pages"],
    "via": ["via"],
    "archiefurl": ["archiefurl", "archiveurl", "archive-url", "archief-url"],
    "archiefdatum": ["archiefdatum", "archivedate", "archive-date", "archief-datum"],
    "bezochtdatum": [
        "bezochtdatum", "accessdate", "access-date", "datumbezocht",
        "datumgeraadpleegd", "raadpleegdatum",
    ],
}  # fmt: skip
# Parameters die zonder url geen betekenis hebben en stil vervallen
DROPPED_WITHOUT_URL = {
    "archiefdatum", "archivedate", "archive-date", "archief-datum",
    "bezochtdatum", "accessdate", "datumbezocht", "datumgeraadpleegd",
    "raadpleegdatum", "access-date", "bezochtmaanddag", "accessmonthday",
    "dodeurl", "dode-url", "dodelink", "deadurl", "dead-url",
    "toonnl", "toegang", "wd_edit", "auteurslink", "auteurlink", "authorlink",
}  # fmt: skip
MONTHS = (
    "januari februari maart april mei juni juli augustus september oktober "
    "november december"
).split()
# Met een curl-agent tonen veel nieuwssites (o.a. DPG Media) geen cookiemuur
TITLE_FETCH_HEADERS = {"User-Agent": "curl/8.0.1", "Accept": "*/*"}
# DPG-toestemmingspagina; het artikel staat in callbackUrl -> redirectUri
MYPRIVACY = re.compile(r"https?://myprivacy\.dpgmedia\.[a-z]+/", re.I)
TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "referer", "referrer",
}  # fmt: skip
# Titels van cookiemuren, botcontroles en foutpagina's: geen echte titel
BLOCKED_TITLE = re.compile(
    r"privacy gate|just a moment|attention required|access denied|are you a robot"
    r"|captcha|^(403|404|error|forbidden|not found|page not found|pagina niet gevonden)\b",
    re.I,
)


def is_citeer_web(node) -> bool:
    return str(node.name).strip().lower() in CITEER_WEB


def param(template, name: str) -> str:
    """Waarde van een parameter (of een alias ervan); leeg als die ontbreekt."""
    for alias in ALIASES.get(name, [name]):
        if template.has(alias):
            value = str(template.get(alias).value).strip()
            if value:
                return value
    return ""


def dutch_date(value: str) -> str:
    match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    if match:
        year, month, day = (int(g) for g in match.groups())
        if 1 <= month <= 12:
            return f"{day} {MONTHS[month - 1]} {year}"
    return value


def language_code(template) -> str:
    """Taalcode zoals Citeer web die gebruikt (zonder regio, niet voor nl)."""
    code = param(template, "taal").lower().split("-")[0]
    return "" if code in ("", "nl") else code


def plain_citation(
    template, language_templates: dict[str, str]
) -> tuple[str, list[str]]:
    """Zet Citeer web om naar gewone tekst in dezelfde opmaak als het sjabloon.

    Geeft (tekst, niet overgenomen parameters) terug.
    """
    used = {alias for aliases in ALIASES.values() for alias in aliases}
    lost = [
        str(p.name).strip()
        for p in template.params
        if str(p.value).strip()
        and str(p.name).strip() not in used | DROPPED_WITHOUT_URL
    ]

    text = ""
    code = language_code(template)
    if code:
        text += f"{{{{{language_templates.get(code, code)}}}}} "

    surname, first = param(template, "achternaam"), param(template, "voornaam")
    author = (
        f"{surname}, {first}"
        if surname and first
        else surname or param(template, "auteur")
    )
    if author:
        coauthors = param(template, "medeauteurs")
        text += author + (f"; {coauthors}" if coauthors else "") + ", "

    sentences = []
    title = param(template, "titel")
    if title:
        fmt = param(template, "formaat")
        sentences.append(title + (f" ({fmt})" if fmt else ""))
    work, publisher = param(template, "werk"), param(template, "uitgever")
    date = dutch_date(param(template, "datum")) or " ".join(
        filter(None, [param(template, "maand"), param(template, "jaar")])
    )
    tail = [f"''{work}''"] if work else []
    if publisher:
        tail.append(publisher)
    last = ". ".join(tail)
    if date:
        last = f"{last} ({date})" if last else date
    if last:
        sentences.append(last)
    pages = param(template, "pagina's")
    if pages:
        sentences.append(f"p. {pages}")
    via = param(template, "via")
    if via:
        sentences.append(f"Via {via}")
    text += ". ".join(sentences) + "." if sentences else ""

    quote = param(template, "citaat")
    if quote:
        text += f" “{quote}”"
    return text.strip(), lost


def clean_title(title: str) -> str:
    """Maak een opgehaalde titel veilig voor gebruik in een sjabloon."""
    title = html.unescape(title)
    title = " ".join(title.split())
    title = title.replace("|", "-").replace("{{", "(").replace("}}", ")")
    return title.replace("[", "(").replace("]", ")").replace("<", "").replace(">", "")


def title_from_html(page: str) -> str | None:
    soup = BeautifulSoup(page, "html.parser")
    for key, value in (
        ("property", "og:title"),
        ("name", "title"),
        ("name", "twitter:title"),
    ):
        tag = soup.find("meta", attrs={key: value})
        content = tag.get("content") if tag else None
        if isinstance(content, str) and content.strip():
            return clean_title(content)
    if soup.title and soup.title.string and soup.title.string.strip():
        return clean_title(soup.title.string)
    return None


def strip_tracking_params(url: str) -> str:
    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    cleaned = {k: v for k, v in query.items() if k.lower() not in TRACKING_PARAMS}
    return urlunparse(parsed._replace(query=urlencode(cleaned, doseq=True)))


def unwrap_myprivacy(url: str) -> str:
    """Geef de artikel-url achter een DPG-toestemmingspagina terug.

    Een url naar myprivacy.dpgmedia.* (ook binnen een Wayback Machine-url)
    bevat het eigenlijke artikel in callbackUrl -> redirectUri. Andere url's
    blijven ongewijzigd.
    """
    wayback = re.match(r"(https?://web\.archive\.org/web/[^/]+/)(.+)", url)
    if wayback:
        return wayback.group(1) + unwrap_myprivacy(wayback.group(2))
    if not MYPRIVACY.match(url):
        return url
    callback = parse_qs(urlparse(url).query).get("callbackUrl")
    if not callback:
        return url
    callback_url = urlparse(callback[0])
    redirect = parse_qs(callback_url.query).get("redirectUri")
    if not redirect:
        return url
    target = unquote(redirect[0])
    if target.startswith("/"):
        target = f"{callback_url.scheme}://{callback_url.netloc}{target}"
    return strip_tracking_params(target)


def fetch_page_title(url: str) -> tuple[str | None, str]:
    """Haal de titel van een webpagina op; geeft (titel, reden bij falen)."""
    try:
        with requests.get(
            url, headers=TITLE_FETCH_HEADERS, timeout=15, stream=True
        ) as resp:
            if resp.status_code >= 400:
                return None, f"HTTP {resp.status_code}"
            content = b""
            for chunk in resp.iter_content(65536):
                content += chunk
                if len(content) > 1_000_000 or b"</head>" in content.lower():
                    break
            page = content.decode(resp.encoding or "utf-8", errors="replace")
    except requests.RequestException as e:
        return None, type(e).__name__
    title = title_from_html(page)
    if not title:
        return None, "geen titel in de pagina"
    if BLOCKED_TITLE.search(title):
        return None, f'blokkade- of foutpagina "{title}"'
    return title, ""


def wayback_urls(url: str) -> list[str]:
    """Wayback Machine-urls naar de oudste en de nieuwste momentopname.

    De oudste eerst: latere opnames zijn vaker een cookiemuur of foutpagina.
    """
    return [
        f"https://web.archive.org/web/19960101000000/{url}",
        f"https://web.archive.org/web/{url}",
    ]


def find_title(url: str, archive: str) -> tuple[str | None, str]:
    """Zoek de titel via de url, dan de archiefurl, dan de Wayback Machine.

    Geeft (titel, toelichting) terug: bij succes de bron, anders de reden.
    """
    url, archive = unwrap_myprivacy(url), unwrap_myprivacy(archive)
    title, reason = fetch_page_title(url)
    if title:
        return title, "van de pagina"
    candidates = [("archiefurl", archive)]
    candidates += [("Wayback Machine", wayback) for wayback in wayback_urls(url)]
    for source, candidate in candidates:
        if candidate and candidate != url:
            found, _ = fetch_page_title(candidate)
            if found:
                return found, f"via {source}; pagina zelf: {reason}"
    return None, reason


def title_from_url(url: str) -> str:
    """Bedenk een titel uit de url: het laatste stuk van het pad, of het domein."""
    parsed = urlparse(url)
    segments = [s for s in unquote(parsed.path).split("/") if s]
    for segment in reversed(segments):
        segment = re.sub(r"\.(s?html?|php|aspx?|pdf)$", "", segment, flags=re.I)
        words = re.sub(r"[-_+]+", " ", segment).strip()
        words = re.sub(r"\s*~\w+$", "", words)  # ids als ~b121c99b
        if re.search(r"[a-zA-Z]{3}", words) and not re.fullmatch(
            r"[\da-f-]{16,}", segment
        ):
            return clean_title(words[0].upper() + words[1:])
    return parsed.netloc.removeprefix("www.")


def set_param(template, name: str, value: str) -> None:
    """Vul een (lege) parameter, met behoud van de opmaak eromheen."""
    for alias in ALIASES.get(name, [name]):
        if template.has(alias):
            old = str(template.get(alias).value)
            trailing = old[len(old.rstrip()) :]
            template.get(alias).value = value + trailing
            return
    # Nieuwe parameter: url vooraan, andere direct na de url
    names = [str(p.name).strip() for p in template.params]
    url = next((a for a in ALIASES["url"] if a in names), None)
    if name == "url":
        before = names[0] if names else None
    elif url and names.index(url) + 1 < len(names):
        before = names[names.index(url) + 1]
    else:
        before = None
    template.add(name, value, before=before)


def ask_title(
    occ: Occurrence, url: str, found: str | None, info: str, ask: Callable[[str], str]
) -> str | None:
    from_url = title_from_url(url)
    print()
    print(f"Citeer web zonder titel, {occ.where()}")
    print(f"  url:           {url}")
    if found:
        print(f"  Gevonden:      {found}  ({info})")
    else:
        print(f"  Niet gevonden: {info}")
    print(f"  Uit de url:    {from_url}")
    choices = (
        "Enter = gevonden titel, u = titel uit url"
        if found
        else "Enter = titel uit url"
    )
    while True:
        answer = ask(f"{choices}, typ een titel, of o = overslaan: ").strip()
        if answer.lower() == "o":
            return None
        if answer.lower() == "u" or (not answer and not found):
            return from_url
        if not answer and found:
            return found
        title = clean_title(answer)
        if title:
            return title
        print("Lege titel.")


def canonical(name: str) -> str:
    """De hoofdnaam van een parameter (archiveurl -> archiefurl)."""
    return next((key for key, aliases in ALIASES.items() if name in aliases), name)


def unnest_citation(outer) -> tuple[Any, list[str]] | None:
    """Een Citeer web met een complete Citeer web als url: geef de binnenste.

    Parameters van de buitenste die de binnenste mist, worden overgenomen.
    Geeft (binnenste sjabloon, afwijkende parameters) terug, of None.
    """
    url = next((outer.get(a).value for a in ALIASES["url"] if outer.has(a)), None)
    if url is None:
        return None
    inner = next(
        iter(url.filter_templates(recursive=False, matches=is_citeer_web)), None
    )
    if inner is None:
        return None
    conflicts = []
    for p in outer.params:
        name = canonical(str(p.name).strip())
        value = str(p.value).strip()
        if name == "url" or not value:
            continue
        existing = param(inner, name)
        if not existing and any(inner.has(a) for a in ALIASES.get(name, [name])):
            set_param(inner, name, value)  # lege parameter vullen
        elif not existing:
            inner.add(name, value)
        elif existing != value:
            conflicts.append(name)
    return inner, conflicts


def name_positional_url(template) -> bool:
    """Maak van een naamloze eerste parameter met een url de parameter url."""
    if not template.has("1") or template.get("1").showkey:
        return False
    first = template.get("1")
    if not re.match(r"\s*(https?:)?//", str(first.value)):
        return False
    first.name = "url"
    first.showkey = True
    return True


def fix_citations(
    wikitext: str,
    ask: Callable[[str], str] | None = None,
    lookup_title: Callable[[str, str], tuple[str | None, str]] = find_title,
    language_templates: Callable[[set[str]], dict[str, str]] = lambda codes: {},
) -> tuple[str, list[str], list[str]]:
    """Herstel Citeer web zonder url of titel; geeft (tekst, wijzigingen, meldingen).

    - geen url, wel archiefurl: archiefurl wordt de url
    - een complete Citeer web als url van een andere: de binnenste blijft over
    - url als naamloze parameter ({{Citeer web|https://...}}): wordt url=
    - geen enkele parameter ingevuld: verwijderen (met de ref als die leeg wordt)
    - geen url: omzetten naar een gewone bronvermelding zonder sjabloon
    - geen titel: titel opzoeken (pagina, archiefurl, Wayback Machine) en laten
      bevestigen; anders een titel uit de url voorstellen of laten intypen
    """
    ask = ask or input
    code = mwparserfromhell.parse(wikitext)
    notes = []
    unnested = 0
    for outer in code.filter_templates(matches=is_citeer_web):
        result = unnest_citation(outer)
        if result is None:
            continue
        inner, conflicts = result
        if conflicts:
            notes.append(
                f"Geneste Citeer web: buitenste {', '.join(conflicts)} "
                "wijkt af, binnenste aangehouden."
            )
        code.replace(outer, inner)
        unnested += 1

    templates = code.filter_templates(matches=is_citeer_web)
    broken = [
        occ
        for occ in locate(wikitext, templates)
        if not param(occ.tag, "url") or not param(occ.tag, "titel")
    ]
    codes = {language_code(occ.tag) for occ in broken} - {""}
    existing = language_templates(codes) if codes else {}

    converted, archived, titled, unwrapped, removed, named = 0, 0, 0, 0, 0, 0
    for occ in broken:
        template = occ.tag
        if not param(template, "url") and name_positional_url(template):
            named += 1
        if not param(template, "url") and param(template, "archiefurl"):
            set_param(template, "url", param(template, "archiefurl"))
            archived += 1

        if not any(str(p.value).strip() for p in template.params):
            parent = next(
                (
                    t
                    for t in code.filter_tags(matches=is_ref)
                    if t.contents.contains(template)
                ),
                None,
            )
            code.remove(template)
            removed += 1
            if parent is not None and not str(parent.contents).strip():
                if ref_name(parent):
                    notes.append(
                        f'Regel {occ.line}: ref "{ref_name(parent)}" is nu leeg.'
                    )
                else:
                    code.remove(parent)
            continue

        url = param(template, "url")
        if not url:
            text, lost = plain_citation(template, existing)
            if not text:
                notes.append(f"Lege Citeer web op regel {occ.line}, overgeslagen.")
                continue
            if lost:
                notes.append(f"Regel {occ.line}: niet overgenomen: {', '.join(lost)}")
            code.replace(template, text)
            converted += 1
            continue

        if not param(template, "titel"):
            if unwrap_myprivacy(url) != url:
                url = unwrap_myprivacy(url)
                set_param(template, "url", url)
                unwrapped += 1
            found, info = lookup_title(url, param(template, "archiefurl"))
            title = ask_title(occ, url, found, info, ask)
            if title is None:
                notes.append(
                    f"Citeer web zonder titel op regel {occ.line} overgeslagen."
                )
                continue
            set_param(template, "titel", title)
            titled += 1

    changes = []
    if named:
        changes.append(f"{named}x parameternaam url toegevoegd in Citeer web")
    if removed:
        changes.append(f"{removed}x lege Citeer web verwijderd")
    if unnested:
        changes.append(f"{unnested}x geneste Citeer web rechtgezet")
    if converted:
        changes.append(
            f"{converted}x Citeer web zonder url omgezet naar gewone bronvermelding"
        )
    if archived:
        changes.append(f"{archived}x archiefurl als url gebruikt in Citeer web")
    if unwrapped:
        changes.append(f"{unwrapped}x myprivacy-url vervangen door artikel-url")
    if titled:
        changes.append(f"{titled}x ontbrekende titel aangevuld in Citeer web")
    return str(code), changes, notes


# --- Citeer web met maar een van archiefurl en archiefdatum -----------------

WAYBACK = re.compile(r"https?://web\.archive\.org/web/(\d{8,14})[a-z_]*/(.+)", re.I)
# archive.today en spiegels: geblokkeerd op nl.wikipedia
ARCHIVE_TODAY = re.compile(
    r"https?://(?:www\.)?archive\.(?:today|ph|is|li|vn|fo|md)/", re.I
)
# Lange vorm: archive.ph/2023.05.01-123456/https://... of archive.ph/20230501.../...
ARCHIVE_TODAY_LONG = re.compile(
    ARCHIVE_TODAY.pattern + r"(\d{4})\.?(\d{2})\.?(\d{2})(?:-?\d{6})?/(.+)", re.I
)
WAYBACK_AVAILABLE = "https://archive.org/wayback/available"


def with_scheme(url: str) -> str:
    return url if re.match(r"(https?:)?//", url) else f"http://{url}"


def wayback_parts(url: str) -> tuple[str, str] | None:
    """(archiefdatum, oorspronkelijke url) uit een Wayback Machine-url."""
    match = WAYBACK.fullmatch(url.strip())
    if not match:
        return None
    stamp, original = match.groups()
    return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}", with_scheme(original)


def archive_today_parts(url: str) -> tuple[str, str] | None:
    """(datum, oorspronkelijke url) uit een lange archive.today-url."""
    match = ARCHIVE_TODAY_LONG.fullmatch(url.strip())
    if not match:
        return None
    year, month, day, original = match.groups()
    return f"{year}-{month}-{day}", with_scheme(original)


def find_wayback(url: str, date: str) -> tuple[str, str] | None:
    """Wayback-momentopname het dichtst bij date (jjjj-mm-dd of leeg).

    Geeft (archiefurl, archiefdatum) terug, of None als er geen is. Bij een
    netwerkfout volgt een requests.RequestException.
    """
    params = {"url": url}
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        params["timestamp"] = date.replace("-", "")
    resp = requests.get(
        WAYBACK_AVAILABLE, params=params, headers={"User-Agent": USER_AGENT}, timeout=30
    )
    resp.raise_for_status()
    closest = resp.json().get("archived_snapshots", {}).get("closest") or {}
    if not closest.get("available") or closest.get("status") != "200":
        return None
    archive = re.sub(r"^http://", "https://", closest["url"])
    parts = wayback_parts(archive)
    return (archive, parts[0]) if parts else None


def set_archive_date(template, date: str) -> None:
    """Vul archiefdatum; een nieuwe komt direct na archiefurl."""
    if any(template.has(a) for a in ALIASES["archiefdatum"]):
        set_param(template, "archiefdatum", date)
    else:
        name = next(a for a in ALIASES["archiefurl"] if template.has(a))
        template.add("archiefdatum", date, after=name)


def remove_param(template, name: str) -> None:
    for alias in ALIASES[name]:
        if template.has(alias):
            template.remove(alias)


def replace_archive_today(
    template, line: int, lookup: Callable[[str, str], tuple[str, str] | None]
) -> str | None:
    """Vervang archive.today in url of archiefurl door de Wayback Machine.

    Geeft "vervangen", "verwijderd" of een melding (begint met "Regel") terug,
    of None als er geen archive.today-link is.
    """
    url, archive = param(template, "url"), param(template, "archiefurl")
    in_url, in_archive = ARCHIVE_TODAY.match(url), ARCHIVE_TODAY.match(archive)
    if not in_url and not in_archive:
        return None
    parts = archive_today_parts(url if in_url else archive)
    if in_url and parts is None:
        return f"Regel {line}: korte archive.today-link als url, overgeslagen."
    original, date = parts[1] if parts else url, parts[0] if parts else ""
    date = date or param(template, "archiefdatum")

    need_archive = not archive or in_archive
    snapshot = None
    if need_archive:
        try:
            snapshot = lookup(original, date)
        except requests.RequestException as e:
            return (
                f"Regel {line}: Wayback Machine niet bereikbaar ({type(e).__name__})."
            )
    if in_url:
        set_param(template, "url", original)
    if not need_archive:
        return "vervangen"
    if snapshot:
        set_param(template, "archiefurl", snapshot[0])
        set_archive_date(template, snapshot[1])
        return "vervangen"
    remove_param(template, "archiefurl")
    remove_param(template, "archiefdatum")
    return "verwijderd"


def fix_archive_params(
    wikitext: str,
    lookup_wayback: Callable[[str, str], tuple[str, str] | None] = find_wayback,
) -> tuple[str, list[str], list[str]]:
    """Herstel archiefurl en archiefdatum in Citeer web.

    - archive.today (geblokkeerd): vervangen door de Wayback-momentopname het
      dichtst bij de archiefdatum, of verwijderd als die er niet is
    - maar een van archiefurl en archiefdatum: aanvullen uit een Wayback-url

    Geeft (nieuwe tekst, wijzigingen, meldingen) terug.
    """
    code = mwparserfromhell.parse(wikitext)
    moved, dated, replaced, dropped = 0, 0, 0, 0
    notes = []
    for occ in locate(wikitext, code.filter_templates(matches=is_citeer_web)):
        template = occ.tag
        result = replace_archive_today(template, occ.line, lookup_wayback)
        if result == "vervangen":
            replaced += 1
        elif result == "verwijderd":
            dropped += 1
        elif result:
            notes.append(result)
            continue

        archive, date = param(template, "archiefurl"), param(template, "archiefdatum")
        if bool(archive) == bool(date):
            continue
        if date:
            parts = wayback_parts(param(template, "url"))
            if parts is None:
                notes.append(f"Regel {occ.line}: archiefdatum zonder archiefurl.")
                continue
            archive = param(template, "url")
            set_param(template, "url", parts[1])
            set_param(template, "archiefurl", archive)
            moved += 1
        else:
            parts = wayback_parts(archive)
            if parts is None:
                notes.append(f"Regel {occ.line}: archiefurl zonder archiefdatum.")
                continue
            set_archive_date(template, parts[0])
            dated += 1

    changes = []
    if replaced:
        changes.append(f"{replaced}x archive.today vervangen door Wayback Machine")
    if dropped:
        changes.append(f"{dropped}x archive.today-link verwijderd (geen Wayback-kopie)")
    if moved:
        changes.append(f"{moved}x archief-url van url naar archiefurl verplaatst")
    if dated:
        changes.append(f"{dated}x archiefdatum uit archiefurl aangevuld")
    return str(code), changes, notes


# --- Citeer tijdschrift zonder datum ----------------------------------------

# Sjabloon:Citeer tijdschrift en de doorverwijzingen ernaartoe (kleine letters)
CITEER_TIJDSCHRIFT = {"citeer tijdschrift", "ref tijdschrift", "cite magazine"}


def fix_journal_dates(wikitext: str) -> tuple[str, list[str], list[str]]:
    """Citeer tijdschrift met jaar maar zonder datum: hernoem jaar naar datum.

    Geeft (nieuwe tekst, wijzigingen, meldingen) terug.
    """
    code = mwparserfromhell.parse(wikitext)
    fixed = 0
    for template in code.filter_templates():
        if template_name(template) not in CITEER_TIJDSCHRIFT:
            continue
        if param(template, "datum"):
            continue
        year = next(
            (
                template.get(a)
                for a in ALIASES["jaar"]
                if template.has(a) and str(template.get(a).value).strip()
            ),
            None,
        )
        if year is None:
            continue
        for alias in ALIASES["datum"]:
            if template.has(alias):
                template.remove(alias)
        year.name = str(year.name).replace(str(year.name).strip(), "datum")
        fixed += 1
    changes = [f"{fixed}x jaar vervangen door datum in Citeer tijdschrift"]
    return str(code), changes if fixed else [], []


# --- toegang in citeersjablonen ---------------------------------------------

ACCESS_VALUES = ("registratie", "beperkt", "abonnement")
# Bekende foute waardes en hun verbetering (kleine letters)
ACCESS_FIXES = {
    "beperk": "beperkt",
    "registration": "registratie",
    "limited": "beperkt",
    "subscription": "abonnement",
    "berperkt": "beperkt",
}
_MONTH = (
    r"(?:januari|februari|maart|april|mei|juni|juli|augustus|september|oktober"
    r"|november|december|january|february|march|may|june|july|august|october"
    r"|jan|feb|mrt|mar|apr|jun|jul|aug|sept?|okt|oct|nov|dec)\.?"
)
DATE = re.compile(
    r"\d{4}(?:-\d{1,2}(?:-\d{1,2})?)?"  # 2020, 2020-05, 2020-05-01
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"  # 1-5-2020, 01/05/2020
    rf"|(?:\d{{1,2}}\.?\s+)?{_MONTH}\s+\d{{4}}"  # 1 mei 2020, mei 2020
    rf"|{_MONTH}\s+\d{{1,2}},?\s+\d{{4}}",  # May 1, 2020
    re.I,
)


def is_citation_template(node) -> bool:
    name = template_name(node)
    return (
        name.startswith(("citeer ", "cite ")) or name in CITEER_WEB | CITEER_TIJDSCHRIFT
    )


def ask_access(occ: Occurrence, value: str, ask: Callable[[str], str]) -> str | None:
    """Vraag de nieuwe waarde voor toegang; "" = leeghalen, None = overslaan."""
    template = occ.tag
    print()
    print(
        f"Ongeldige toegang={value} in {{{{{str(template.name).strip()}}}}}, "
        f"{occ.where()}"
    )
    for name in ("url", "titel"):
        if value_ := param(template, name):
            print(f"  {name + ':':<7}{value_}")
    options = ", ".join(f"{i} = {v}" for i, v in enumerate(ACCESS_VALUES, 1))
    while True:
        answer = ask(f"{options}, l = leeghalen, o = overslaan: ").strip().lower()
        if answer == "o":
            return None
        if answer == "l":
            return ""
        if answer.isdigit() and 1 <= int(answer) <= len(ACCESS_VALUES):
            return ACCESS_VALUES[int(answer) - 1]
        if answer in ACCESS_VALUES:
            return answer
        print("Ongeldige keuze.")


def fix_access(
    wikitext: str, ask: Callable[[str], str] | None = None
) -> tuple[str, list[str], list[str]]:
    """Herstel ongeldige waardes van toegang in citeersjablonen.

    Bekende fouten worden verbeterd. Een datum gaat naar bezochtdatum als die
    nog leeg is of ontbreekt, en wordt anders leeggehaald. Voor andere waardes
    wordt gevraagd (één keer per waarde). Geeft (tekst, wijzigingen,
    meldingen) terug.
    """
    ask = ask or input
    code = mwparserfromhell.parse(wikitext)
    answers: dict[str, str | None] = {}
    fixed, cleared, moved = 0, 0, 0
    notes = []
    for occ in locate(wikitext, code.filter_templates(matches=is_citation_template)):
        template = occ.tag
        if not template.has("toegang"):
            continue
        param_ = template.get("toegang")
        old = str(param_.value)
        value = old.strip()
        key = value.lower()
        if not value or value in ACCESS_VALUES:
            continue
        if key in ACCESS_VALUES:
            new = key
        elif key in ACCESS_FIXES:
            new = ACCESS_FIXES[key]
        elif DATE.fullmatch(value):
            if not param(template, "bezochtdatum"):
                if any(template.has(a) for a in ALIASES["bezochtdatum"]):
                    set_param(template, "bezochtdatum", value)  # lege vullen
                else:
                    # toegang wordt bezochtdatum, op dezelfde plek
                    param_.name = str(param_.name).replace("toegang", "bezochtdatum")
                    moved += 1
                    continue
                moved += 1
            else:
                cleared += 1
            new = ""
        else:
            if key not in answers:
                answers[key] = ask_access(occ, value, ask)
            answer = answers[key]
            if answer is None:
                notes.append(f"Regel {occ.line}: toegang={value} overgeslagen.")
                continue
            new = answer
            if new:
                fixed += 1
            else:
                cleared += 1
        if key in ACCESS_VALUES or key in ACCESS_FIXES:
            fixed += 1
        leading = old[: len(old) - len(old.lstrip())]
        param_.value = leading + new + old[len(old.rstrip()) :]

    changes = []
    if fixed:
        changes.append(f"{fixed}x ongeldige toegang verbeterd")
    if moved:
        changes.append(f"{moved}x datum uit toegang naar bezochtdatum verplaatst")
    if cleared:
        changes.append(f"{cleared}x ongeldige toegang leeggehaald")
    return str(code), changes, notes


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


# --- bijkomend: Engelse citeersjablonen hernoemen ---------------------------

CITE_TEMPLATES = {
    "Cite web": "Citeer web",
    "Cite news": "Citeer nieuws",
    "Cite book": "Citeer boek",
    "Cite journal": "Citeer journal",
    "Cite magazine": "Citeer tijdschrift",
}


def rename_cite_templates(wikitext: str) -> tuple[str, list[str]]:
    """Hernoem {{Cite web}} enz. naar {{Citeer web}} enz.

    Geeft (nieuwe tekst, wijzigingen) terug.
    """
    changes = []
    for old, new in CITE_TEMPLATES.items():
        pattern = re.compile(
            r"\{\{\s*" + re.escape(old).replace(r"\ ", r"[ _]+") + r"(\s*[|}])",
            re.IGNORECASE,
        )
        wikitext, count = pattern.subn("{{" + new + r"\1", wikitext)
        if count:
            changes.append(f"{count}x {{{{{old}}}}} hernoemd naar {{{{{new}}}}}")
    return wikitext, changes


# Pagina's met deze sjablonen niet bewerken (kleine letters)
SKIP_TEMPLATES = {"schrijfwedstrijd"}


def skip_template(wikitext: str) -> str | None:
    """Naam van het eerste sjabloon op de pagina waarvoor die overgeslagen wordt."""
    for template in mwparserfromhell.parse(wikitext).filter_templates():
        if template_name(template) in SKIP_TEMPLATES:
            return str(template.name).strip()
    return None


def build_summary(changes: list[str]) -> str:
    summary = SUMMARY_PREFIX + "; ".join(changes)
    return summary if len(summary) <= MAX_SUMMARY else summary[: MAX_SUMMARY - 1] + "…"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Los referentiefouten op: numerieke namen, lege refs, archiefurl/-datum, tijdschrift zonder datum, geneste refs, groepen zonder lijst, dubbele definities, Citeer web zonder url/titel, ongeldige toegang en refs in de infobox."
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
        help="opslaan zonder bevestiging (keuzes bij dubbele refs en titels worden nog wel gevraagd)",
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
    skip = skip_template(page.text)
    if skip:
        print(f"Overgeslagen: {{{{{skip}}}}} staat op de pagina.")
        return

    try:
        new, changes, notes = fix_numeric_names(page.text)
        new, empty_changes, _ = fix_empty_refs(new)
        changes += empty_changes
        new, nested_changes, nested_notes = fix_nested_refs(new)
        new, group_changes, group_notes = fix_missing_groups(new)
        changes += nested_changes
        notes += nested_notes
        changes += group_changes
        notes += group_notes
        new, duplicate_changes = fix_duplicates(new)
        new, citation_changes, citation_notes = fix_citations(
            new, language_templates=client.language_templates
        )
        new, access_changes, access_notes = fix_access(new)
    except (EOFError, KeyboardInterrupt):
        sys.exit("\nAfgebroken, niets gewijzigd.")
    new, archive_changes, archive_notes = fix_archive_params(new)
    changes += archive_changes
    notes += archive_notes
    new, journal_changes, _ = fix_journal_dates(new)
    changes += journal_changes
    new, infobox_changes, infobox_notes = fix_refs(new)
    changes += duplicate_changes + citation_changes + access_changes + infobox_changes
    notes += citation_notes + access_notes + infobox_notes
    if new != page.text:
        new, rename_changes = rename_cite_templates(new)
        changes += rename_changes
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
