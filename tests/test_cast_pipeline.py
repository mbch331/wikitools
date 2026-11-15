# tests/test_cast_pipeline.py


import pytest

from cast import default_sort_name, parse_html, split_name, write_csv, write_wiki

# ---------------------------------------------
# 1️⃣ Unit tests voor split_name (alle naamvarianten)
# ---------------------------------------------


@pytest.mark.parametrize(
    "full_name, expected",
    [
        # basis
        ("Bo Maerten", ("Bo", "Maerten", None)),
        ("Mees Peijnenburg", ("Mees", "Peijnenburg", None)),
        # tussenvoegsels (sortkey nodig)
        (
            "Jeronimo van Ballegoijen",
            ("Jeronimo", "van Ballegoijen", "Ballegoijen, Jeronimo van"),
        ),
        ("Cosmo de Vos", ("Cosmo", "de Vos", "Vos, Cosmo de")),
        ("Gerrie van der Klei", ("Gerrie", "van der Klei", "Klei, Gerrie van der")),
        ("Fien van Rossum", ("Fien", "van Rossum", "Rossum, Fien van")),
        # samengestelde achternamen (géén sortkey)
        ("Reinout Scholten van Aschat", ("Reinout", "Scholten van Aschat", None)),
        ("Mouna Goeman Borgesius", ("Mouna", "Goeman Borgesius", None)),
        ("Anne Wallis De Vries", ("Anne", "Wallis De Vries", None)),
        # buitenlandse namen / de la
        (
            "Esmée de la Bretonière",
            ("Esmée", "de la Bretonière", "Bretonière, Esmée de la"),
        ),
        # aliassen (geen sortkey afdwingen)
        ("Khaldoun Alexander Elmecky", ("Khaldoun", "Alexander Elmecky", None)),
        # randgeval: één naam
        ("Cleo", ("Cleo", "", None)),
    ],
)
def test_split_name_variants(full_name, expected):
    assert split_name(full_name) == expected


# ---------------------------------------------
# 2️⃣ End-to-end pipeline test met kleine HTML
# ---------------------------------------------

TEST_HTML = """
<ul>
  <!-- gewone rol -->
  <li class="ipc-metadata-list-summary-item sc-9eb08875-0 juAIqL full-credits-page-list-item" data-testid="name-credits-list-item">
   <div class="ipc-metadata-list-summary-item__c">
      <div class="ipc-metadata-list-summary-item__tc">
         <span class="ipc-metadata-list-summary-item__t ipc-btn--not-interactable" aria-disabled="false"></span>
         <div class="sc-9eb08875-3 yaTKu">
            <div class="sc-9eb08875-5 eVSCDr">
               <div class="sc-9eb08875-2 kfhiOC">
                  <div class="ipc-avatar ipc-avatar--base ipc-avatar--dynamic-width name-credits--avatar" role="group">
                     <div class="ipc-media ipc-media--avatar ipc-image-media-ratio--avatar ipc-media--circle-radius ipc-media--base ipc-media--avatar-m ipc-avatar__avatar-image ipc-media--fallback" style="width:100%">
                        <svg width="24" height="24" class="ipc-icon ipc-icon--inline ipc-media__icon" viewBox="0 0 24 24" version="1.1" xmlns="http://www.w3.org/2000/svg">
                        </svg>
                     </div>
                     <a class="ipc-lockup-overlay ipc-focusable" href="/name/nm3618298/?ref_=ttrv_fcr_3_36" aria-label="Go to Philip ten Bosch">
                        <div class="ipc-lockup-overlay__screen"></div>
                     </a>
                  </div>
               </div>
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-big" tabindex="0" aria-disabled="false" href="/name/nm3618298/?ref_=ttrv_fcr_3_36">Bo Maerten</a>
            </div>
            <div class="sc-9eb08875-4 kdgqrT">
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-small" tabindex="0" aria-disabled="false" href="/name/nm3618298/?ref_=ttrv_fcr_3_36">Bo Maerten</a>
               <div class="sc-9eb08875-7 iamtHK">
                  <div class="sc-9eb08875-6 AnTCa"><a class="ipc-link ipc-link--base ipc-link--inherit-color" tabindex="0" aria-disabled="false" href="/title/tt27656365/characters/nm3618298/?ref_=ttrv_fcr_3_36">Role 1</a></div>
               </div>
            </div>
         </div>
      </div>
   </div>
</li>

  <!-- uncredited -->
  <li class="ipc-metadata-list-summary-item sc-9eb08875-0 juAIqL full-credits-page-list-item" data-testid="name-credits-list-item">
   <div class="ipc-metadata-list-summary-item__c">
      <div class="ipc-metadata-list-summary-item__tc">
         <span class="ipc-metadata-list-summary-item__t ipc-btn--not-interactable" aria-disabled="false"></span>
         <div class="sc-9eb08875-3 yaTKu">
            <div class="sc-9eb08875-5 eVSCDr">
               <div class="sc-9eb08875-2 kfhiOC">
                  <div class="ipc-avatar ipc-avatar--base ipc-avatar--dynamic-width name-credits--avatar" role="group">
                     <div class="ipc-media ipc-media--avatar ipc-image-media-ratio--avatar ipc-media--circle-radius ipc-media--base ipc-media--avatar-m ipc-avatar__avatar-image ipc-media--fallback" style="width:100%">
                        <svg width="24" height="24" class="ipc-icon ipc-icon--inline ipc-media__icon" viewBox="0 0 24 24" version="1.1" xmlns="http://www.w3.org/2000/svg">
                        </svg>
                     </div>
                     <a class="ipc-lockup-overlay ipc-focusable" href="/name/nm3618298/?ref_=ttrv_fcr_3_36" aria-label="Go to Philip ten Bosch">
                        <div class="ipc-lockup-overlay__screen"></div>
                     </a>
                  </div>
               </div>
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-big" tabindex="0" aria-disabled="false" href="/name/nm3618298/?ref_=ttrv_fcr_3_36">Cleo</a>
            </div>
            <div class="sc-9eb08875-4 kdgqrT">
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-small" tabindex="0" aria-disabled="false" href="/name/nm3618298/?ref_=ttrv_fcr_3_36">Cleo</a>
               <div class="sc-9eb08875-7 iamtHK">
                  <div class="sc-9eb08875-6 AnTCa"><a class="ipc-link ipc-link--base ipc-link--inherit-color" tabindex="0" aria-disabled="false" href="/title/tt27656365/characters/nm3618298/?ref_=ttrv_fcr_3_36">Single Name Role</a></div>
                  <span>(uncredited)</span>
               </div>
            </div>
         </div>
      </div>
   </div>
</li>

  <!-- stemrol -->
  <li class="ipc-metadata-list-summary-item sc-9eb08875-0 juAIqL full-credits-page-list-item" data-testid="name-credits-list-item">
   <div class="ipc-metadata-list-summary-item__c">
      <div class="ipc-metadata-list-summary-item__tc">
         <span class="ipc-metadata-list-summary-item__t ipc-btn--not-interactable" aria-disabled="false"></span>
         <div class="sc-9eb08875-3 yaTKu">
            <div class="sc-9eb08875-5 eVSCDr">
               <div class="sc-9eb08875-2 kfhiOC">
                  <div class="ipc-avatar ipc-avatar--base ipc-avatar--dynamic-width name-credits--avatar" role="group">
                     <div class="ipc-media ipc-media--avatar ipc-image-media-ratio--avatar ipc-media--circle-radius ipc-media--base ipc-media--avatar-m ipc-avatar__avatar-image ipc-media--fallback" style="width:100%">
                        <svg width="24" height="24" class="ipc-icon ipc-icon--inline ipc-media__icon" viewBox="0 0 24 24" version="1.1" xmlns="http://www.w3.org/2000/svg">
                        </svg>
                     </div>
                     <a class="ipc-lockup-overlay ipc-focusable" href="/name/nm3618298/?ref_=ttrv_fcr_3_36" aria-label="Go to Philip ten Bosch">
                        <div class="ipc-lockup-overlay__screen"></div>
                     </a>
                  </div>
               </div>
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-big" tabindex="0" aria-disabled="false" href="/name/nm3618298/?ref_=ttrv_fcr_3_36">Philip ten Bosch</a>
            </div>
            <div class="sc-9eb08875-4 kdgqrT">
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-small" tabindex="0" aria-disabled="false" href="/name/nm3618298/?ref_=ttrv_fcr_3_36">Philip ten Bosch</a>
               <div class="sc-9eb08875-7 iamtHK">
                  <div class="sc-9eb08875-6 AnTCa"><a class="ipc-link ipc-link--base ipc-link--inherit-color" tabindex="0" aria-disabled="false" href="/title/tt27656365/characters/nm3618298/?ref_=ttrv_fcr_3_36">Kevin</a></div>
                  <span>(voice)</span>
               </div>
            </div>
         </div>
      </div>
   </div>
</li>
</ul>
"""


def _make_li(nm_id: str, name: str, title_id: str, role: str, flags: str = "") -> str:
    """Bouw een correcte IMDb <li> met echte URL-structuur."""
    flags_html = f"<span>{flags}</span>" if flags else ""
    return f"""
  <li class="ipc-metadata-list-summary-item sc-9eb08875-0 juAIqL full-credits-page-list-item" data-testid="name-credits-list-item">
   <div class="ipc-metadata-list-summary-item__c">
      <div class="ipc-metadata-list-summary-item__tc">
         <span class="ipc-metadata-list-summary-item__t ipc-btn--not-interactable" aria-disabled="false"></span>
         <div class="sc-9eb08875-3 yaTKu">
            <div class="sc-9eb08875-5 eVSCDr">
               <div class="sc-9eb08875-2 kfhiOC">
                  <div class="ipc-avatar ipc-avatar--base ipc-avatar--dynamic-width name-credits--avatar" role="group">
                     <div class="ipc-media ipc-media--avatar" style="width:100%">
                        <svg width="24" height="24" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"></svg>
                     </div>
                     <a class="ipc-lockup-overlay ipc-focusable" href="/name/{nm_id}/?ref_=ttrv_fcr_3_1" aria-label="Go to {name}">
                        <div class="ipc-lockup-overlay__screen"></div>
                     </a>
                  </div>
               </div>
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-big" tabindex="0" aria-disabled="false" href="/name/{nm_id}/?ref_=ttrv_fcr_3_1">{name}</a>
            </div>
            <div class="sc-9eb08875-4 kdgqrT">
               <a class="ipc-link ipc-link--base name-credits--title-text name-credits--title-text-small" tabindex="0" aria-disabled="false" href="/name/{nm_id}/?ref_=ttrv_fcr_3_1">{name}</a>
               <div class="sc-9eb08875-7 iamtHK">
                  <div class="sc-9eb08875-6 AnTCa"><a class="ipc-link ipc-link--base ipc-link--inherit-color" tabindex="0" aria-disabled="false" href="/title/{title_id}/characters/{nm_id}/?ref_=ttrv_fcr_3_1">{role}</a></div>
                  {flags_html}
               </div>
            </div>
         </div>
      </div>
   </div>
</li>"""


EXTENDED_TEST_HTML = (
    "<ul>"
    + _make_li("nm101", "Bo Maerten", "tt1", "Role 1")
    + _make_li("nm102", "Cleo", "tt2", "Single Name Role", "(uncredited)")
    + _make_li("nm103", "Philip ten Bosch", "tt3", "Kevin", "(voice)")
    + _make_li("nm104", "Jenny Hsia", "tt4", "Esther", "(as Jenny Hsia)")
    + _make_li("nm105", "Alex", "tt5", "Narrator", "(voice, uncredited)")
    + _make_li("nm106", "Cleo", "tt6", "Solo Role")
    + "</ul>"
)


def test_full_pipeline(tmp_path):
    input_file = tmp_path / "snippet.html"
    csv_out = tmp_path / "out.csv"
    wiki_out = tmp_path / "out.wiki"

    input_file.write_text(TEST_HTML, encoding="utf-8")

    rows, wiki_flags = parse_html(input_file.read_text(encoding="utf-8"))

    assert len(rows) == 3
    assert rows[0]["name"] == "Bo Maerten"
    assert rows[1]["name"] == "Cleo"
    assert rows[1]["uncredited"] is True
    assert rows[2]["name"] == "Philip ten Bosch"
    assert wiki_flags[2]["voice"] is True

    write_csv(rows, csv_out)
    assert csv_out.exists()
    csv_text = csv_out.read_text(encoding="utf-8")
    assert "Bo Maerten" in csv_text
    assert "Cleo" in csv_text

    write_wiki(rows, wiki_flags, wiki_out)
    assert wiki_out.exists()
    wiki_text = wiki_out.read_text(encoding="utf-8")

    cleo_first, cleo_last, _ = split_name("Cleo")
    assert default_sort_name(cleo_first, cleo_last) == "Cleo"

    assert "|-" in wiki_text
    assert "uncredited" in wiki_text


def test_extended_pipeline(tmp_path):
    input_file = tmp_path / "snippet.html"
    csv_out = tmp_path / "out.csv"
    wiki_out = tmp_path / "out.wiki"

    input_file.write_text(EXTENDED_TEST_HTML, encoding="utf-8")
    rows, wiki_flags = parse_html(input_file.read_text(encoding="utf-8"))

    assert len(rows) == 6
    assert rows[1]["uncredited"] is True
    assert wiki_flags[2]["voice"] is True
    assert rows[3]["alias"] == "Jenny Hsia"
    assert rows[4]["uncredited"] is True and wiki_flags[4]["voice"] is True
    assert rows[5]["name"] == "Cleo" and rows[5]["alias"] == "Cleo"

    write_csv(rows, csv_out)
    assert csv_out.exists()

    write_wiki(rows, wiki_flags, wiki_out)
    assert wiki_out.exists()
