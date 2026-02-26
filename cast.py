#!/usr/bin/env python3
# cast.py

import argparse
import csv
import re
from pathlib import Path
from typing import Dict, List, TypedDict

from bs4 import BeautifulSoup

# ---------------------------
# Types
# ---------------------------


class CastRow(TypedDict):
    name: str
    imdb_id: str
    role: str
    alias: str
    uncredited: bool


# ---------------------------
# Helpers
# ---------------------------


def extract_nm(href: str | None) -> str:
    if not href:
        return ""
    m = re.search(r"(nm\d+)", href)
    return m.group(1) if m else ""


def split_name(full_name: str) -> tuple[str, str, str | None]:
    parts = full_name.split()
    if not parts:
        return "", "", None
    if len(parts) == 1:
        return parts[0], "", None

    first = parts[0]
    last_parts = parts[1:]
    last = " ".join(last_parts)

    # zoek eerste hoofdletter in rest
    start = next((i for i, p in enumerate(last_parts) if p[0].isupper()), None)
    if start is None:
        return first, last, None

    tussen = last_parts[:start]
    kern = last_parts[start:]

    sortkey = (
        f"{' '.join(kern)}, {first} {' '.join(tussen)}"
        if any(p[0].islower() for p in tussen)
        else None
    )
    return first, last, sortkey


def default_sort_name(first: str, last: str) -> str:
    parts = last.split() if last else []
    return f"{parts[-1]}, {first}" if parts else first


# ---------------------------
# Parsing HTML
# ---------------------------


def parse_html(html: str) -> tuple[List[CastRow], List[Dict[str, bool]]]:
    soup = BeautifulSoup(html, "html.parser")
    rows: List[CastRow] = []
    wiki_flags: List[Dict[str, bool]] = []

    for li in soup.find_all("li"):
        actor_a = li.find(
            "a", href=re.compile(r"^/name/nm"), attrs={"aria-label": False}
        )
        role_a = li.find("a", href=re.compile(r"/characters/"))

        if not actor_a or not role_a:
            continue

        # Naam
        name = actor_a.get_text(strip=True) or actor_a.get("aria-label", "").strip()
        if not name:
            continue

        # IMDb ID
        href_raw = actor_a.get("href")
        imdb_id = extract_nm(href_raw if isinstance(href_raw, str) else None)

        # Rol
        role = role_a.get_text(strip=True)

        # Alias / flags
        alias = ""
        uncredited = False
        voice = False

        role_container = role_a.parent
        if role_container:
            for sib in role_container.find_next_siblings():
                if sib.name != "span":
                    continue
                txt = sib.get_text(strip=True)
                txt_lower = txt.lower()
                if "uncredited" in txt_lower:
                    uncredited = True
                if "voice" in txt_lower:
                    voice = True
                m = re.search(r"\(as\s+([^)]+)\)", txt, re.IGNORECASE)
                if m:
                    alias = m.group(1)

        if not alias:
            alias = name

        rows.append(
            {
                "name": name,
                "imdb_id": imdb_id,
                "role": role,
                "alias": alias,
                "uncredited": uncredited,
            }
        )
        wiki_flags.append({"voice": voice})

    return rows, wiki_flags


# ---------------------------
# CSV Output
# ---------------------------


def write_csv(rows: List[CastRow], path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Name", "IMDb id", "Role", "As", "Uncredited"])
        for row in rows:
            writer.writerow(
                [
                    row["name"],
                    row["imdb_id"],
                    row["role"],
                    row["alias"],
                    row["uncredited"],
                ]
            )


# ---------------------------
# Wikipedia Output
# ---------------------------


def write_wiki(
    rows: List[CastRow], wiki_flags: List[Dict[str, bool]], path: str | Path
) -> None:
    uncredited_note_written = False
    voice_note_written = False

    with open(path, "w", encoding="utf-8") as f:
        for row, flags in zip(rows, wiki_flags):
            name = row["name"]
            alias = row["alias"]
            role = row["role"]
            uncredited = row["uncredited"]
            voice = flags["voice"]

            imdb_first, imdb_last, imdb_sort = split_name(name)
            notes = ""

            if uncredited:
                if not uncredited_note_written:
                    notes += ' <ref name="uncredited" group="noot">niet vermeld op aftiteling</ref>'
                    uncredited_note_written = True
                else:
                    notes += ' <ref name="uncredited" group="noot" />'
            if voice:
                if not voice_note_written:
                    notes += ' <ref name="voice" group="noot">stemrol</ref>'
                    voice_note_written = True
                else:
                    notes += ' <ref name="voice" group="noot" />'

            f.write("|-\n")

            if alias and alias != name:
                a_first, a_last, a_sort = split_name(alias)
                default_sort = default_sort_name(a_first, a_last)

                if a_sort and a_sort != default_sort:
                    f.write(
                        f"|| {{{{SortNaam|{a_first}|{a_last}|{name}|4={a_sort}}}}}|| {role}{notes}||\n"
                    )
                else:
                    f.write(
                        f"|| {{{{SortNaam|{a_first}|{a_last}|{name}}}}}|| {role}{notes}||\n"
                    )
            else:
                default_sort = default_sort_name(imdb_first, imdb_last)
                if imdb_sort and imdb_sort != default_sort:
                    f.write(
                        f"|| {{{{SortNaam|{imdb_first}|{imdb_last}|4={imdb_sort}}}}}|| {role}{notes}||\n"
                    )
                else:
                    f.write(
                        f"|| {{{{SortNaam|{imdb_first}|{imdb_last}}}}}|| {role}{notes}||\n"
                    )

        f.write("|}\n")
        if uncredited_note_written or voice_note_written:
            f.write("\n{{references|group=noot}}\n")


# ---------------------------
# CLI
# ---------------------------


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", action="store_true")
    parser.add_argument("--wiki", action="store_true")
    parser.add_argument("--input", default="snippet.html")
    parser.add_argument("--csv-out", default="cast.csv")
    parser.add_argument("--wiki-out", default="cast.wiki")
    args = parser.parse_args()

    write_csv_flag = args.csv or not args.wiki
    write_wiki_flag = args.wiki or not args.csv

    with open(args.input, encoding="utf-8") as f:
        html = f.read()

    rows, wiki_flags = parse_html(html)

    if write_csv_flag:
        write_csv(rows, args.csv_out)
        print(f"✅ CSV geschreven: {args.csv_out} ({len(rows)} rijen)")

    if write_wiki_flag:
        write_wiki(rows, wiki_flags, args.wiki_out)
        print(f"✅ Wikipedia-output geschreven: {args.wiki_out}")


# ---------------------------
# Entry point
# ---------------------------

if __name__ == "__main__":
    main()
