#!/usr/bin/env python3
import difflib
import json
import os
import sys
from typing import Any, Dict, List

import requests
from dotenv import load_dotenv

load_dotenv(".env")

# Eigen bot-wachtwoord voor Wikidata; valt terug op de algemene Wikipedia-login.
USERNAME = os.getenv("WIKIDATA_USER") or os.getenv("WIKI_USER")
PASSWORD = os.getenv("WIKIDATA_PASS") or os.getenv("WIKI_PASS")

WIKIDATA_API = "https://www.wikidata.org/w/api.php"


def login(session: requests.Session) -> None:
    """Log in bij Wikidata met credentials uit .env."""
    if USERNAME is None or PASSWORD is None:
        raise Exception("Inloggegevens ontbreken")

    resp = session.get(
        WIKIDATA_API,
        params={"action": "query", "meta": "tokens", "type": "login", "format": "json"},
    )
    resp.raise_for_status()
    login_token = resp.json()["query"]["tokens"]["logintoken"]

    payload = {
        "action": "login",
        "lgname": USERNAME,
        "lgpassword": PASSWORD,
        "lgtoken": login_token,
        "format": "json",
    }
    resp = session.post(WIKIDATA_API, data=payload)
    resp.raise_for_status()
    result = resp.json()
    if result.get("login", {}).get("result") != "Success":
        raise Exception(f"Login mislukt: {result}")


def prompt_qid() -> str:
    qid = (
        input("Voer QID van het item in (bijv. Q123456): ")
        .strip()
        .replace("https://www.wikidata.org/wiki/", "")
    )
    if not qid.startswith("Q") or not qid[1:].isdigit():
        print("Ongeldige QID")
        sys.exit(1)
    return qid


def get_csrf_token(session: requests.Session) -> str:
    resp = session.get(
        WIKIDATA_API,
        params={"action": "query", "meta": "tokens", "type": "csrf", "format": "json"},
    )
    resp.raise_for_status()
    return resp.json()["query"]["tokens"]["csrftoken"]


def wbgetentities(session: requests.Session, qid: str) -> Dict[str, Any]:
    resp = session.get(
        WIKIDATA_API, params={"action": "wbgetentities", "ids": qid, "format": "json"}
    )
    resp.raise_for_status()
    return resp.json()["entities"][qid]


def wbeditentity(
    session: requests.Session,
    qid: str,
    claims: List[Dict[str, Any]],
    baserevid: int,
    csrf_token: str,
) -> Dict[str, Any]:
    payload = {
        "action": "wbeditentity",
        "id": qid,
        "data": json.dumps({"claims": claims}, ensure_ascii=False),
        "baserevid": baserevid,
        "token": csrf_token,
        "summary": "Reorder P161 statements by P1545",
        "format": "json",
    }
    resp = session.post(WIKIDATA_API, data=payload)
    resp.raise_for_status()
    return resp.json()


def reorder_statements(statements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Sorteer statements numeriek op P1545 qualifier."""

    def get_order(stmt: Dict[str, Any]) -> int:
        try:
            return int(stmt["qualifiers"]["P1545"][0]["datavalue"]["value"])
        except (KeyError, IndexError, ValueError):
            return 10**9  # statements zonder P1545 gaan achteraan

    return sorted(statements, key=get_order)


def diff_statement_order(old: List[str], new: List[str]) -> str:
    return "\n".join(
        difflib.unified_diff(old, new, fromfile="old", tofile="new", lineterm="")
    )


def main() -> None:
    qid = prompt_qid()
    dry_run = input("Dry-run? (y/n): ").strip().lower() == "y"

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": "Mbch331/1.0 (wikidata_sort project; mbh331.wikipedia@gmail.com)"
        }
    )

    login(session)
    csrf_token = get_csrf_token(session)
    entity = wbgetentities(session, qid)
    statements = entity.get("claims", {}).get("P161", [])

    if not statements:
        print("Geen P161 statements gevonden.")
        return

    # Bepaal de nieuwe volgorde
    sorted_statements = reorder_statements(statements)
    old_ids = [s["id"] for s in statements]
    new_ids = [s["id"] for s in sorted_statements]

    if old_ids == new_ids:
        print("Volgorde is al correct.")
        return

    diff = diff_statement_order(old_ids, new_ids)
    print("==== Diff P161 volgorde ====")
    print(diff)

    if dry_run:
        print("Dry-run: niets aangepast.")
        return

    # Bouw payload zoals de gadget: eerst remove alle oude, daarna add in nieuwe volgorde
    remove_claims = [{"id": s["id"], "remove": ""} for s in statements]
    indexed = {s["id"]: s for s in sorted_statements}
    add_claims = [indexed[i] for i in new_ids]
    payload_claims = remove_claims + add_claims

    result = wbeditentity(session, qid, payload_claims, entity["lastrevid"], csrf_token)

    if "error" in result:
        print("API fout:", result["error"])
        return

    new_revid = result.get("entity", {}).get("lastrevid")
    if new_revid == entity["lastrevid"]:
        print("Volgorde was al correct; geen edit doorgevoerd.")
    else:
        print(f"Statements herschikt! Nieuwe revid: {new_revid}")


if __name__ == "__main__":
    main()
