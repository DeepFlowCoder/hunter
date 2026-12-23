"""Where a person searches (country and cities replace the CDMX/Madrid defaults)."""
import zoneinfo

import pytest

from tooling import geography


def test_the_bienvenida_fields_become_one_country_and_distinct_cities():
    assert geography.parse_location("co", "Bogotá\nMedellín, bogotá;  Cali ") == {
        "country": "CO", "cities": ["Bogotá", "Medellín", "Cali"]}
    assert geography.parse_location("MX", "") == {"country": "MX", "cities": []}
    for bad in ("", "ZZ", None):
        with pytest.raises(ValueError, match="elige tu país"):
            geography.parse_location(bad, "Quito")


@pytest.mark.parametrize("geos,home,expected", [
    (["Bogotá"], {"country": "CO"}, [("CO", "bogota", False)]),
    (["Bogotá, Colombia"], None, [("CO", "bogota", False)]),
    (["Remote Perú"], None, [("PE", "*", True)]),
    (["Lima/Arequipa"], {"country": "PE"}, [("PE", "lima", False), ("PE", "arequipa", False)]),
    (["Remote"], {"country": "AR", "cities": ["Rosario"]}, [("AR", "*", True)]),
    ([], {"country": "UY", "cities": ["Montevideo"]}, [("UY", "montevideo", False), ("UY", "*", True)]),
    (["CDMX"], None, [("MX", "mexico city", False)]),
    (["Madrid", "Remote Spain/Mexico"], None, [("ES", "madrid", False), ("ES", "*", True), ("MX", "*", True)]),
])
def test_geos_become_rules_for_the_country_they_name_or_the_persons_own(geos, home, expected):
    assert geography.geo_rules(geos, home) == expected


@pytest.mark.parametrize("geos,home,message", [
    ([], None, "no geography"),
    (["Atlantis"], None, "unsupported geos: Atlantis"),
    (["Remote"], None, "unsupported geos"),
    (["Remote"], {"country": "ZZ"}, "unsupported geos"),
])
def test_unknown_or_missing_geography_fails_closed(geos, home, message):
    with pytest.raises(geography.GeoError, match=message):
        geography.geo_rules(geos, home)


def test_a_two_letter_code_is_not_a_country_word_for_new_countries():
    # "co" and "de" appear in real locations ("Ciudad de México", "Bogotá D.C.") and must not name Colombia or Germany.
    assert not geography.has("ciudad de mexico", geography.country_words("DE"))
    assert not geography.has("bogota, d.c., co", geography.country_words("CO"))


def test_every_country_offers_invitation_cities_this_python_knows_by_one_name_each():
    assert set(geography.TIME_ZONES) == set(geography.COUNTRIES)
    zones = [zone for cities in geography.TIME_ZONES.values() for zone, _ in cities]
    names = [name for cities in geography.TIME_ZONES.values() for _, name in cities]
    assert set(zones) <= zoneinfo.available_timezones()
    assert len(set(zones)) == len(zones) and len(set(names)) == len(names)
    assert geography.zone_name("America/Mexico_City") == "Ciudad de México"
    assert geography.zone_name("America/Argentina/Buenos_Aires") == "Buenos Aires"
    assert geography.zone_name("America/Port_of_Spain") == "Port of Spain"  # outside the list: its own city word
