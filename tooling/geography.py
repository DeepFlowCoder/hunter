"""Where a person searches: countries, city words and the rules discovery filters by.

The person's own country and cities come from the Bienvenida and live under `location:` in
the private targets file; nothing here defaults to a city. Unknown geography fails closed
(`GeoError`), never broadens a search.
"""
import re
import unicodedata

# code -> (name the company sites search by, ISO 3166 alpha-3 their APIs take)
COUNTRIES = {
    "AR": ("Argentina", "ARG"), "BR": ("Brazil", "BRA"), "CA": ("Canada", "CAN"), "CL": ("Chile", "CHL"),
    "CO": ("Colombia", "COL"), "CR": ("Costa Rica", "CRI"), "DE": ("Germany", "DEU"),
    "DO": ("Dominican Republic", "DOM"), "EC": ("Ecuador", "ECU"), "ES": ("Spain", "ESP"),
    "FR": ("France", "FRA"), "GB": ("United Kingdom", "GBR"), "GT": ("Guatemala", "GTM"),
    "IT": ("Italy", "ITA"), "MX": ("Mexico", "MEX"), "NL": ("Netherlands", "NLD"), "PA": ("Panama", "PAN"),
    "PE": ("Peru", "PER"), "PT": ("Portugal", "PRT"), "PY": ("Paraguay", "PRY"),
    "US": ("United States", "USA"), "UY": ("Uruguay", "URY"),
}
# How the app names each country. Locations are matched by whole word, so a code such as
# "co" or "it" is never a country word: only the extras below, besides the English name.
COUNTRY_NAMES_ES = {
    "AR": "Argentina", "BR": "Brasil", "CA": "Canadá", "CL": "Chile", "CO": "Colombia", "CR": "Costa Rica",
    "DE": "Alemania", "DO": "República Dominicana", "EC": "Ecuador", "ES": "España", "FR": "Francia",
    "GB": "Reino Unido", "GT": "Guatemala", "IT": "Italia", "MX": "México", "NL": "Países Bajos",
    "PA": "Panamá", "PE": "Perú", "PT": "Portugal", "PY": "Paraguay", "US": "Estados Unidos", "UY": "Uruguay",
}
# The money a country's salaries are quoted in; Bienvenida saves it with the minimum salary.
CURRENCY = {"AR": "ARS", "BR": "BRL", "CA": "CAD", "CL": "CLP", "CO": "COP", "CR": "CRC", "DE": "EUR", "DO": "DOP",
            "EC": "USD", "ES": "EUR", "FR": "EUR", "GB": "GBP", "GT": "GTQ", "IT": "EUR", "MX": "MXN", "NL": "EUR",
            "PA": "USD", "PE": "PEN", "PT": "EUR", "PY": "PYG", "US": "USD", "UY": "UYU"}
_EXTRA_WORDS = {
    "ES": ("es", "esp", "espana"), "MX": ("mx", "mex"), "BR": ("brasil",), "DE": ("alemania",),
    "DO": ("republica dominicana",), "FR": ("francia",), "GB": ("uk", "reino unido", "gran bretana"),
    "IT": ("italia",), "NL": ("paises bajos",), "US": ("usa", "estados unidos", "eeuu"),
}
# Well-known city names that sites spell several ways. Not defaults: only recognized when asked for.
CITY_ALIASES = {
    "mexico city": ("MX", ("cdmx", "mexico city", "ciudad de mexico", "distrito federal", "mexico d.f.")),
    "monterrey": ("MX", ("monterrey",)),
    "madrid": ("ES", ("madrid",)),
    "barcelona": ("ES", ("barcelona",)),
}
REMOTE_WORDS = ("remote", "remoto", "remota", "teletrabajo")
# The cities an interview invitation can name, per country: (IANA zone, the app's name for it), the main business
# city first, then east to west. Only cities that name a zone: one sharing a listed city's clock, such as
# Guadalajara or Barcelona, picks that city.
TIME_ZONES = {
    "AR": (("America/Argentina/Buenos_Aires", "Buenos Aires"),),
    "BR": (("America/Sao_Paulo", "São Paulo"),),
    "CA": (("America/Toronto", "Toronto"), ("America/Halifax", "Halifax"), ("America/Winnipeg", "Winnipeg"),
           ("America/Edmonton", "Edmonton"), ("America/Vancouver", "Vancouver")),
    "CL": (("America/Santiago", "Santiago"),),
    "CO": (("America/Bogota", "Bogotá"),),
    "CR": (("America/Costa_Rica", "San José"),),
    "DE": (("Europe/Berlin", "Berlín"),),
    "DO": (("America/Santo_Domingo", "Santo Domingo"),),
    "EC": (("America/Guayaquil", "Quito y Guayaquil"),),
    "ES": (("Europe/Madrid", "Madrid"), ("Atlantic/Canary", "Canarias")),
    "FR": (("Europe/Paris", "París"),),
    "GB": (("Europe/London", "Londres"),),
    "GT": (("America/Guatemala", "Ciudad de Guatemala"),),
    "IT": (("Europe/Rome", "Roma"),),
    "MX": (("America/Mexico_City", "Ciudad de México"), ("America/Cancun", "Cancún"), ("America/Monterrey", "Monterrey"),
           ("America/Merida", "Mérida"), ("America/Chihuahua", "Chihuahua"), ("America/Mazatlan", "Mazatlán"),
           ("America/Hermosillo", "Hermosillo"), ("America/Tijuana", "Tijuana")),
    "NL": (("Europe/Amsterdam", "Ámsterdam"),),
    "PA": (("America/Panama", "Ciudad de Panamá"),),
    "PE": (("America/Lima", "Lima"),),
    "PT": (("Europe/Lisbon", "Lisboa"),),
    "PY": (("America/Asuncion", "Asunción"),),
    "US": (("America/New_York", "Nueva York"), ("America/Chicago", "Chicago"), ("America/Denver", "Denver"),
           ("America/Phoenix", "Phoenix"), ("America/Los_Angeles", "Los Ángeles"), ("America/Anchorage", "Anchorage"),
           ("Pacific/Honolulu", "Honolulu")),
    "UY": (("America/Montevideo", "Montevideo"),),
}
ZONE_NAMES = {zone: name for zones in TIME_ZONES.values() for zone, name in zones} | {"UTC": "UTC (tiempo universal)"}


class GeoError(ValueError):
    pass


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower())
                   if not unicodedata.combining(c))


def has(text, words):
    return any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text) for w in words)


def country_words(code):
    return (fold(COUNTRIES[code][0]),) + _EXTRA_WORDS.get(code, ())


def city_words(city):
    """Words a posting's location can spell the rule's city key with."""
    return CITY_ALIASES[city][1] if city in CITY_ALIASES else (city,)


def zone_name(zone):
    """How the app names an IANA zone: its city in Spanish; a zone outside TIME_ZONES keeps its own city word."""
    return ZONE_NAMES.get(zone) or str(zone).rsplit("/", 1)[-1].replace("_", " ")


def home_country(home):
    code = str((home or {}).get("country") or "").upper()
    return code if code in COUNTRIES else None


def home_geos(home):
    """The person's own geography in `geo_rules` words: their cities, plus remote work in their country."""
    code = home_country(home)
    if not code:
        return []
    return [str(c) for c in (home.get("cities") or []) if str(c).strip()] + [f"Remote {COUNTRIES[code][0]}"]


def _remove(text, words):
    for word in sorted(words, key=len, reverse=True):
        text = re.sub(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", " ", text)
    return text


def geo_rules(geos, home=None):
    """(country, city or '*', remote required). With no `geos`, the person's own geography."""
    geos = [str(g) for g in (geos if isinstance(geos, list) else [geos] if geos else []) if str(g).strip()]
    rules = []
    for geo in geos or home_geos(home):
        text = fold(geo)
        remote = has(text, REMOTE_WORDS)
        found = [(city, country) for city, (country, aliases) in CITY_ALIASES.items() if has(text, aliases)]
        rest = _remove(text, [a for city, _ in found for a in CITY_ALIASES[city][1]])
        countries = [code for code in COUNTRIES if has(rest, country_words(code))]
        rest = _remove(rest, REMOTE_WORDS + tuple(w for code in COUNTRIES for w in country_words(code)))
        free = [re.sub(r"[^a-z0-9 ]+", " ", part).split() for part in re.split(r"[,/;]", rest)]
        free = [" ".join(words) for words in free if words]
        where = (countries or [home_country(home)])[0]
        if free and not where:
            raise GeoError(f"unsupported geos: {geo}")
        rules.extend((country, city, remote) for city, country in found)
        rules.extend((where, city, remote) for city in free)
        if found or free:
            continue
        if countries:
            rules.extend((code, "*", remote) for code in countries)
        elif remote and home_country(home):
            rules.append((home_country(home), "*", True))
        else:
            raise GeoError(f"unsupported geos: {geo}")
    if not rules:
        raise GeoError("no geography: set your country and cities")
    return list(dict.fromkeys(rules))


def in_geo(role, rules, *, pending_detail=False):
    country_names = {w for code in COUNTRIES for w in country_words(code)}
    for loc in role.location.split(";"):
        text = fold(loc)
        parts = [part.strip() for part in text.split(",")]
        # Amazon/Google normally put the city first; pcsx puts it last.
        city_text = parts[-1] if len(parts) > 1 and parts[0] in country_names else parts[0]
        country_text = re.sub(r"\b(?:new|nuevo) mexico\b", "", text)
        # Amazon publishes eligibility per location, not necessarily for all
        # countries on the posting. Its normalized locations retain that marker.
        eligible_remote = (has(text, ("remote",)) if role.board == "amazon" and role.remote is True
                           else role.remote)
        for code, city, remote in rules:
            country = has(country_text, country_words(code))
            city_hit = city != "*" and has(city_text, city_words(city))
            # A named city can establish its country when a source omits it.
            if ((city_hit and (country or text.strip() in city_words(city)))
                    or (city == "*" and country)) and (
                    not remote or eligible_remote is True or (pending_detail and role.remote is None)):
                return True
    return False


def parse_location(country, cities):
    """The `location:` mapping from the Bienvenida's fields; cities are one per line or comma-separated."""
    code = str(country or "").strip().upper()
    if code not in COUNTRIES:
        raise ValueError("elige tu país")
    names = []
    for part in re.split(r"[\n,;]", str(cities or "")):
        part = " ".join(part.split())
        if part and part.lower() not in (n.lower() for n in names):
            names.append(part)
    return {"country": code, "cities": names[:12]}
