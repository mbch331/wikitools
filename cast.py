import argparse
import csv
import re
from typing import TypedDict

from bs4 import BeautifulSoup


class CastRow(TypedDict):
    name: str
    imdb_id: str
    role: str
    alias: str
    uncredited: bool


INPUT_HTML = "snippet.html"
OUTPUT_CSV = "cast.csv"
OUTPUT_WIKI = "cast.wiki"

rows: list[CastRow] = []
wiki_flags: list[dict[str, bool]] = []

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
    if len(parts) < 2:
        return full_name, "", None

    first = parts[0]
    last = " ".join(parts[1:])  # ← altijd volledige achternaam

    rest = parts[1:]

    # bepaal eerste hoofdletterwoord
    start = None
    for i, p in enumerate(rest):
        if p[0].isupper():
            start = i
            break

    # geen hoofdletter → geen sortkey
    if start is None:
        return first, last, None

    tussen = rest[:start]
    kern = rest[start:]

    # sortkey alleen als er lowercase tussenvoegsels zijn
    if any(p[0].islower() for p in tussen):
        sortkey = f"{' '.join(kern)}, {first} {' '.join(tussen)}"
    else:
        sortkey = None

    return first, last, sortkey


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", action="store_true")
    parser.add_argument("--wiki", action="store_true")
    parser.add_argument("--input", default="snippet.html")
    parser.add_argument("--csv-out", default="cast.csv")
    parser.add_argument("--wiki-out", default="cast.wiki")

    args = parser.parse_args()

    write_csv = args.csv or not args.wiki
    write_wiki = args.wiki or not args.csv

    # ---------------------------
    # HTML inlezen
    # ---------------------------

    with open(args.input, encoding="utf-8") as f:
        soup = BeautifulSoup(f, "html.parser")

    # ---------------------------
    # IMDb parsing
    # ---------------------------

    for li in soup.find_all("li"):
        actor_a = li.find(
            "a",
            href=re.compile(r"^/name/nm"),
            attrs={"aria-label": False},
        )
        role_a = li.find("a", href=re.compile(r"/characters/"))

        if not actor_a or not role_a:
            continue

        # Naam
        name = actor_a.get_text(strip=True)
        if not name:
            aria = actor_a.get("aria-label")
            if isinstance(aria, str):
                name = aria.strip()
        if not name:
            continue

        # IMDb ID
        href_raw = actor_a.get("href")
        href: str | None = href_raw if isinstance(href_raw, str) else None
        imdb_id = extract_nm(href)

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

                if "uncredited" in txt.lower():
                    uncredited = True

                if "voice" in txt.lower():
                    voice = True

                m = re.search(r"\(as\s+([^)]+)\)", txt, flags=re.I)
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

    # ---------------------------
    # CSV output
    # ---------------------------

    if write_csv:
        with open(args.csv_out, "w", newline="", encoding="utf-8") as f:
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

        print(f"✅ CSV geschreven: {args.csv_out} ({len(rows)} rijen)")

    # ---------------------------
    # Wikipedia output
    # ---------------------------

    uncredited_note_written = False
    voice_note_written = False

    if write_wiki:
        with open(args.wiki_out, "w", encoding="utf-8") as f:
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

                # Alias
                if alias and alias != name:
                    a_first, a_last, a_sort = split_name(alias)
                    default_sort = f"{a_last.split()[-1]}, {a_first}"

                    # forceer sortkey bij tussenvoegsels
                    if any(p[0].islower() for p in a_last.split()):
                        default_sort = ""

                    if a_sort and a_sort != default_sort:
                        f.write(
                            f"|| {{{{SortNaam|{a_first}|{a_last}|{name}|4={a_sort}}}}}|| {role}{notes}\n"
                        )
                    else:
                        f.write(
                            f"|| {{{{SortNaam|{a_first}|{a_last}|{name}}}}}|| {role}{notes}\n"
                        )

                # Geen alias
                else:
                    if imdb_last:
                        default_sort = f"{imdb_last.split()[-1]}, {imdb_first}"

                        if imdb_sort and imdb_sort != default_sort:
                            f.write(
                                f"|| {{{{SortNaam|{imdb_first}|{imdb_last}|4={imdb_sort}}}}}|| {role}{notes}\n"
                            )
                        else:
                            f.write(
                                f"|| {{{{SortNaam|{imdb_first}|{imdb_last}}}}}|| {role}{notes}\n"
                            )
                    else:
                        f.write(f"|| [[{imdb_first}]]|| {role}{notes}\n")

            f.write("|}\n")
            if uncredited_note_written or voice_note_written:
                f.write("\n{{references|group=noot}}\n")

        print(f"✅ Wikipedia-output geschreven: {OUTPUT_WIKI}")


if __name__ == "__main__":
    main()
