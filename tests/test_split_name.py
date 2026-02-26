import pytest

from cast import split_name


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
def test_split_name(full_name, expected):
    assert split_name(full_name) == expected


def test_single_name_no_crash():
    first, last, sort = split_name("Cleo")
    # simuleer wikipedia output logica
    parts = last.split() if last else []
    assert (parts[-1] if parts else "") == ""
