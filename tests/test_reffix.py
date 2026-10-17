import pytest

import reffix

CITE = "{{citeer web|url=https://example.org/|titel=Voorbeeld}}"


def article(infobox_ref: str, body: str) -> str:
    return (
        "{{Infobox artiest\n"
        "| naam    = Iemand\n"
        f"| invloed = [[Iemand Anders]]{infobox_ref}\n"
        "}}\n"
        f"'''Iemand''' is een artiest.\n\n{body}\n"
    )


# --- parse_input -----------------------------------------------------------


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        ("Diggy Dex", ("nl.wikipedia.org", "Diggy Dex")),
        ("  Diggy_Dex  ", ("nl.wikipedia.org", "Diggy Dex")),
        (
            "https://nl.wikipedia.org/wiki/Diggy_Dex",
            ("nl.wikipedia.org", "Diggy Dex"),
        ),
        (
            "https://nl.wikipedia.org/wiki/Caf%C3%A9_de_Paris",
            ("nl.wikipedia.org", "Café de Paris"),
        ),
        (
            "https://en.wikipedia.org/w/index.php?title=Diggy_Dex&action=edit",
            ("en.wikipedia.org", "Diggy Dex"),
        ),
    ],
)
def test_parse_input(page, expected):
    assert reffix.parse_input(page, "nl.wikipedia.org") == expected


def test_parse_input_without_title_exits():
    with pytest.raises(SystemExit):
        reffix.parse_input("https://nl.wikipedia.org/", "nl.wikipedia.org")


# --- fix_refs --------------------------------------------------------------


def test_moves_full_ref_to_first_use_in_body():
    old = article(
        f'<ref name="Sterk">{CITE}</ref>',
        'Eerste.<ref name="Sterk"/> Tweede.<ref name="Sterk" />',
    )
    new, messages = reffix.fix_refs(old)

    assert '[[Iemand Anders]]<ref name="Sterk"/>\n' in new
    assert f'Eerste.<ref name="Sterk">{CITE}</ref> Tweede.<ref name="Sterk" />' in new
    assert new.count(CITE) == 1
    assert len(messages) == 1


def test_unquoted_and_spaced_name_is_matched():
    old = article(f"<ref name=Sterk>{CITE}</ref>", 'Tekst.<ref name = "Sterk" />')
    new, _ = reffix.fix_refs(old)

    assert f'Tekst.<ref name = "Sterk">{CITE}</ref>' in new
    assert "[[Iemand Anders]]<ref name=Sterk/>" in new


def test_ref_already_full_in_body_is_untouched():
    old = article('<ref name="Sterk"/>', f'Tekst.<ref name="Sterk">{CITE}</ref>')
    new, messages = reffix.fix_refs(old)

    assert new == old
    assert messages == []


def test_ref_defined_twice_is_skipped():
    old = article(
        f'<ref name="Sterk">{CITE}</ref>', f'Tekst.<ref name="Sterk">{CITE}</ref>'
    )
    new, messages = reffix.fix_refs(old)

    assert new == old
    assert "al volledig" in messages[0]


def test_ref_not_reused_in_body_is_skipped():
    old = article(f'<ref name="Sterk">{CITE}</ref>', "Tekst zonder bronnen.")
    new, messages = reffix.fix_refs(old)

    assert new == old
    assert "niet hergebruikt" in messages[0]


def test_unnamed_ref_in_infobox_is_untouched():
    old = article(f"<ref>{CITE}</ref>", "Tekst.")
    new, messages = reffix.fix_refs(old)

    assert new == old
    assert messages == []


def test_ref_nested_in_template_inside_infobox():
    old = article(
        f'{{{{nowrap|x<ref name="Sterk">{CITE}</ref>}}}}', 'Tekst.<ref name="Sterk"/>'
    )
    new, _ = reffix.fix_refs(old)

    assert f'Tekst.<ref name="Sterk">{CITE}</ref>' in new
    assert '{{nowrap|x<ref name="Sterk"/>}}' in new


def test_multiple_refs_are_all_fixed():
    old = article(
        f'<ref name="A">{CITE}</ref><ref name="B">{{{{citeer boek}}}}</ref>',
        'Een.<ref name="B"/> Twee.<ref name="A"/>',
    )
    new, messages = reffix.fix_refs(old)

    assert '<ref name="A"/><ref name="B"/>' in new
    assert 'Een.<ref name="B">{{citeer boek}}</ref>' in new
    assert f'Twee.<ref name="A">{CITE}</ref>' in new
    assert len(messages) == 2


def test_page_without_infobox():
    old = 'Tekst.<ref name="Sterk"/>'
    new, messages = reffix.fix_refs(old)

    assert new == old
    assert messages == ["Geen infobox gevonden."]


# --- WikiClient / main (zonder netwerk) -------------------------------------


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class FakeSession:
    """Bootst de MediaWiki-API na en onthoudt alle aanroepen."""

    def __init__(self, content="tekst", title="Iemand", login_result="Success"):
        self.headers = {}
        self.calls = []
        self.content = content
        self.title = title
        self.login_result = login_result

    def get(self, url, params, timeout):
        self.calls.append(("GET", params))
        if params.get("meta") == "tokens":
            kind = params["type"]
            return FakeResponse({"query": {"tokens": {f"{kind}token": f"{kind}-tok"}}})
        if self.content is None:
            return FakeResponse(
                {"query": {"pages": [{"title": self.title, "missing": True}]}}
            )
        return FakeResponse(
            {
                "curtimestamp": "2026-10-17T10:00:00Z",
                "query": {
                    "pages": [
                        {
                            "title": self.title,
                            "revisions": [
                                {
                                    "revid": 123,
                                    "timestamp": "2026-01-01T00:00:00Z",
                                    "slots": {"main": {"content": self.content}},
                                }
                            ],
                        }
                    ]
                },
            }
        )

    def post(self, url, data, timeout):
        self.calls.append(("POST", data))
        if data["action"] == "login":
            return FakeResponse({"login": {"result": self.login_result}})
        if data["action"] == "clientlogin":
            return FakeResponse({"clientlogin": {"status": "PASS"}})
        if data["action"] == "edit":
            return FakeResponse(
                {"edit": {"result": "Success", "oldrevid": 123, "newrevid": 124}}
            )
        return FakeResponse({"error": {"code": "unknown", "info": "?"}})

    def posts(self, action):
        return [
            data
            for method, data in self.calls
            if method == "POST" and data["action"] == action
        ]


def test_fetch():
    session = FakeSession(content="tekst", title="Diggy Dex")
    client = reffix.WikiClient("nl.wikipedia.org", session)

    page = client.fetch("Diggy_Dex")

    assert (page.title, page.text, page.revid) == ("Diggy Dex", "tekst", 123)
    assert session.calls[0][1]["titles"] == "Diggy_Dex"
    assert session.headers["User-Agent"] == reffix.USER_AGENT


def test_fetch_missing_page():
    client = reffix.WikiClient("nl.wikipedia.org", FakeSession(content=None))
    with pytest.raises(reffix.WikiError):
        client.fetch("Bestaat Niet")


def test_login_with_bot_password():
    session = FakeSession()
    reffix.WikiClient("nl.wikipedia.org", session).login("Naam@bot", "geheim")

    (login,) = session.posts("login")
    assert login["lgname"] == "Naam@bot"
    assert login["lgtoken"] == "login-tok"


def test_login_with_main_account_uses_clientlogin():
    session = FakeSession()
    reffix.WikiClient("nl.wikipedia.org", session).login("Naam", "geheim")

    assert session.posts("clientlogin")[0]["username"] == "Naam"


def test_login_failure():
    session = FakeSession(login_result="Failed")
    with pytest.raises(reffix.WikiError):
        reffix.WikiClient("nl.wikipedia.org", session).login("Naam@bot", "fout")


def test_api_error_raises():
    session = FakeSession()
    with pytest.raises(reffix.WikiError, match="unknown"):
        reffix.WikiClient("nl.wikipedia.org", session).post(action="iets")


def test_edit_sends_conflict_protection():
    session = FakeSession()
    client = reffix.WikiClient("nl.wikipedia.org", session)
    page = client.fetch("Iemand")

    client.edit(page, "nieuw", "samenvatting", minor=True)

    (edit,) = session.posts("edit")
    assert edit["text"] == "nieuw"
    assert edit["baserevid"] == "123"
    assert edit["basetimestamp"] == "2026-01-01T00:00:00Z"
    assert edit["starttimestamp"] == "2026-10-17T10:00:00Z"
    assert edit["token"] == "csrf-tok"
    assert edit["assert"] == "user"
    assert edit["minor"] == "1"


# --- main -------------------------------------------------------------------

FIXABLE = article(f'<ref name="Sterk">{CITE}</ref>', 'Tekst.<ref name="Sterk"/>')


@pytest.fixture
def run(monkeypatch):
    """Draai main() met een nep-API; geeft de FakeSession terug."""
    monkeypatch.setenv("WIKI_USER", "Naam@bot")
    monkeypatch.setenv("WIKI_PASS", "geheim")
    monkeypatch.setattr(reffix, "load_dotenv", lambda *a, **k: None)

    def _run(argv, content=FIXABLE, answers=()):
        session = FakeSession(content=content)
        monkeypatch.setattr(reffix.requests, "Session", lambda: session)
        inputs = iter(answers)
        monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))
        monkeypatch.setattr("sys.argv", ["reffix.py", *argv])
        reffix.main()
        return session

    return _run


def test_main_prompts_for_page_and_saves_after_confirmation(run, capsys):
    session = run([], answers=["Iemand", "j"])

    (edit,) = session.posts("edit")
    assert edit["text"] == reffix.fix_refs(FIXABLE)[0]
    assert edit["summary"] == reffix.DEFAULT_SUMMARY
    assert "diff=124&oldid=123" in capsys.readouterr().out


def test_main_declined_does_not_login(run):
    session = run(["Iemand"], answers=["n"])

    assert session.posts("login") == []
    assert session.posts("edit") == []


def test_main_yes_saves_without_question(run):
    session = run(["Iemand", "-y", "-m", "Eigen samenvatting"])

    assert session.posts("edit")[0]["summary"] == "Eigen samenvatting"


def test_main_dry_run_writes_output_only(run, tmp_path, capsys):
    output = tmp_path / "out.wiki"
    session = run(["Iemand", "--dry-run", "-o", str(output)])

    assert output.read_text(encoding="utf-8") == reffix.fix_refs(FIXABLE)[0]
    assert session.posts("login") == []
    assert "Dry run" in capsys.readouterr().out


def test_main_no_changes(run, capsys):
    session = run(["Iemand", "-y"], content="Geen infobox.")

    assert session.posts("edit") == []
    assert "Geen wijzigingen nodig" in capsys.readouterr().out


def test_main_missing_credentials(run, monkeypatch):
    monkeypatch.delenv("WIKI_PASS")
    with pytest.raises(SystemExit, match="WIKI_PASS"):
        run(["Iemand", "-y"])
