from sort import reorder_statements

EXAMPLE_STATEMENTS = [
    {
        "id": "Q1",
        "qualifiers": {
            "P4633": [{"datavalue": {"value": "Alice"}}],
            "P1545": [{"datavalue": {"value": "40"}}],
        },
    },
    {
        "id": "Q2",
        "qualifiers": {
            "P4618": [{"datavalue": {"value": "Jan"}}],
            "P1545": [{"datavalue": {"value": "7"}}],
            "P4633": [{"datavalue": {"value": "Bob"}}],
        },
    },
    {
        "id": "Q3",
        "qualifiers": {
            "P1545": [{"datavalue": {"value": "9"}}],
            "P4633": [{"datavalue": {"value": "Charlie"}}],
        },
    },
    {
        "id": "Q4",
        "qualifiers": {
            "P1545": [{"datavalue": {"value": "41"}}],
            "P4633": [{"datavalue": {"value": "Dave"}}],
        },
    },
]


def test_reorder_statement_ids_only():
    """Controleer dat de statement-volgorde op P1545 correct is, qualifiers-volgorde niet gegarandeerd."""
    sorted_statements = reorder_statements(EXAMPLE_STATEMENTS)
    sorted_ids = [s["id"] for s in sorted_statements]
    assert sorted_ids == ["Q2", "Q3", "Q1", "Q4"]  # 7, 9, 40, 41


def test_reorder_all_qualifiers_preserved():
    """Alle qualifiers blijven aanwezig, volgorde binnen qualifiers is niet gegarandeerd."""
    sorted_statements = reorder_statements(EXAMPLE_STATEMENTS)
    # Maak een lookup op id
    sorted_by_id = {s["id"]: s for s in sorted_statements}

    for orig in EXAMPLE_STATEMENTS:
        sorted_s = sorted_by_id[orig["id"]]
        for key, val in orig["qualifiers"].items():
            assert key in sorted_s["qualifiers"]
            orig_vals = [v["datavalue"]["value"] for v in val]
            sorted_vals = [v["datavalue"]["value"] for v in sorted_s["qualifiers"][key]]
            for v in orig_vals:
                assert v in sorted_vals


def test_empty_list_returns_empty():
    """Lege lijst geeft lege lijst terug."""
    assert reorder_statements([]) == []


def test_statements_without_p1545_go_last():
    """Statements zonder P1545 moeten achteraan geplaatst worden."""
    statements = [
        {"id": "A", "qualifiers": {"P1545": [{"datavalue": {"value": "2"}}]}},
        {"id": "B", "qualifiers": {}},
        {"id": "C", "qualifiers": {"P1545": [{"datavalue": {"value": "1"}}]}},
    ]
    sorted_statements = reorder_statements(statements)
    sorted_ids = [s["id"] for s in sorted_statements]
    assert sorted_ids == ["C", "A", "B"]
