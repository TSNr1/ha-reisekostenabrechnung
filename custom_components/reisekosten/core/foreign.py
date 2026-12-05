"""Auslandsreisen: Land und Ort erkennen, Tage zuordnen, Pauschalen nachschlagen. Reines Python.

Die Sätze stehen in `foreign_rates.py` (BMF-Schreiben, je Jahr ein Block). Maßgebend ist je Kalendertag der Ort,
den man vor 24 Uhr Ortszeit erreicht (An-/Zwischentage) bzw. der letzte Tätigkeitsort (Abreisetag, eintägige
Reisen). Die Integration fragt deshalb das Land je Tag ab: „Schweiz“ oder „03.05 Deutschland, 04.05 USA New York“
(Land gilt ab dem Datum bis zum nächsten Eintrag).
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache

from .foreign_rates import RATES_BY_YEAR

INLAND = "Deutschland"
OTHER = "Sonstiges Land"                       # nicht in der BMF-Liste: Satz von Luxemburg (BMF-Schreiben)
OTHER_RATES_FROM = "Luxemburg"
INLAND_WORDS = {"deutschland", "inland", "germany", "de", "-", "keine", "nein", "0", ""}

# Weitere Schreibweisen: Alias -> Land der BMF-Liste
COUNTRY_ALIASES = {
    "usa": "USA", "us": "USA", "vereinigte staaten": "USA", "vereinigte staaten von amerika": "USA",
    "united states": "USA", "amerika": "USA", "america": "USA",
    "grossbritannien": "Vereinigtes Königreich", "england": "Vereinigtes Königreich",
    "schottland": "Vereinigtes Königreich", "wales": "Vereinigtes Königreich", "nordirland": "Vereinigtes Königreich",
    "uk": "Vereinigtes Königreich", "gb": "Vereinigtes Königreich", "great britain": "Vereinigtes Königreich",
    "vereinigtes konigreich": "Vereinigtes Königreich",
    "holland": "Niederlande", "tschechien": "Tschechische Republik", "tschechei": "Tschechische Republik",
    "slowakei": "Slowakische Republik", "russland": "Russische Föderation", "suedkorea": "Korea, Republik",
    "korea": "Korea, Republik", "belarus": "Weißrussland", "elfenbeinkueste": "Côte d’Ivoire",
    "moldawien": "Moldau, Republik", "kapverden": "Kap Verde", "birma": "Myanmar", "vatikan": "Vatikanstaat",
    "tuerkei": "Türkei", "turkiye": "Türkei", "kongo": "Kongo, Republik", "dr kongo": "Kongo, Demokratische Republik",
    "ddr kongo": "Kongo, Demokratische Republik", "vae": "Vereinigte Arabische Emirate", "emirate": "Vereinigte Arabische Emirate",
    "dubai": "Vereinigte Arabische Emirate", "abu dhabi": "Vereinigte Arabische Emirate",
    "sao tome": "São Tomé – Príncipe", "marshallinseln": "Marshall Inseln", "bosnien": "Bosnien und Herzegowina",
    "trinidad": "Trinidad und Tobago",
    # Gleichstellungen laut BMF-Schreiben
    "mikronesien": "Philippinen", "antigua und barbuda": "Trinidad und Tobago", "dominica": "Trinidad und Tobago",
    "grenada": "Trinidad und Tobago", "guyana": "Trinidad und Tobago", "st kitts und nevis": "Trinidad und Tobago",
    "st lucia": "Trinidad und Tobago", "st vincent und die grenadinen": "Trinidad und Tobago",
    "st vincent und grenadinen": "Trinidad und Tobago", "suriname": "Trinidad und Tobago",
    "sonstiges land": OTHER, "anderes land": OTHER, "sonstige": OTHER, "andere": OTHER,
}

# Schreibweisen der Orte mit eigenem Satz: Alias -> (Land, Ort)
PLACE_ALIASES = {
    "rio": ("Brasilien", "Rio de Janeiro"), "sao paulo": ("Brasilien", "Sao Paulo"),
    "kalkutta": ("Indien", "Kalkutta"), "calcutta": ("Indien", "Kalkutta"), "kolkata": ("Indien", "Kalkutta"),
    "bombay": ("Indien", "Mumbai"), "new delhi": ("Indien", "Neu Delhi"), "delhi": ("Indien", "Neu Delhi"),
    "bengaluru": ("Indien", "Bangalore"), "beijing": ("China", "Peking"), "hong kong": ("China", "Hongkong"),
    "tokyo": ("Japan", "Tokio"), "milano": ("Italien", "Mailand"), "milan": ("Italien", "Mailand"),
    "roma": ("Italien", "Rom"), "rome": ("Italien", "Rom"), "athens": ("Griechenland", "Athen"),
    "warsaw": ("Polen", "Warschau"), "wroclaw": ("Polen", "Breslau"), "moscow": ("Russische Föderation", "Moskau"),
    "sankt petersburg": ("Russische Föderation", "St. Petersburg"), "saint petersburg": ("Russische Föderation", "St. Petersburg"),
    "jeddah": ("Saudi-Arabien", "Djidda"), "dschidda": ("Saudi-Arabien", "Djidda"), "riyadh": ("Saudi-Arabien", "Riad"),
    "geneva": ("Schweiz", "Genf"), "geneve": ("Schweiz", "Genf"), "cape town": ("Südafrika", "Kapstadt"),
    "palma": ("Spanien", "Palma de Mallorca"), "mallorca": ("Spanien", "Palma de Mallorca"),
    "teneriffa": ("Spanien", "Kanarische Inseln"), "gran canaria": ("Spanien", "Kanarische Inseln"),
    "las palmas": ("Spanien", "Kanarische Inseln"), "lanzarote": ("Spanien", "Kanarische Inseln"),
    "fuerteventura": ("Spanien", "Kanarische Inseln"), "kanaren": ("Spanien", "Kanarische Inseln"),
    "washington": ("USA", "Washington, D. C."), "washington dc": ("USA", "Washington, D. C."),
    "new york": ("USA", "New York City"), "nyc": ("USA", "New York City"), "la": ("USA", "Los Angeles"),
    "san fransisco": ("USA", "San Francisco"),
}

# Bekannte Städte ohne eigenen Satz (nur für Vorschläge und als Eingabehilfe): Stadt -> Land
EXTRA_CITIES = {
    "wien": "Österreich", "salzburg": "Österreich", "graz": "Österreich", "innsbruck": "Österreich", "linz": "Österreich",
    "zuerich": "Schweiz", "basel": "Schweiz", "luzern": "Schweiz", "lausanne": "Schweiz", "st gallen": "Schweiz",
    "amsterdam": "Niederlande", "rotterdam": "Niederlande", "den haag": "Niederlande", "utrecht": "Niederlande",
    "bruessel": "Belgien", "brussels": "Belgien", "antwerpen": "Belgien", "kopenhagen": "Dänemark",
    "copenhagen": "Dänemark", "stockholm": "Schweden", "goeteborg": "Schweden", "oslo": "Norwegen",
    "helsinki": "Finnland", "prag": "Tschechische Republik", "prague": "Tschechische Republik",
    "budapest": "Ungarn", "lissabon": "Portugal", "lisbon": "Portugal", "porto": "Portugal", "dublin": "Irland",
    "reykjavik": "Island", "bratislava": "Slowakische Republik", "ljubljana": "Slowenien", "zagreb": "Kroatien",
    "bukarest": "Rumänien", "sofia": "Bulgarien", "istanbul": "Türkei", "tel aviv": "Israel", "jerusalem": "Israel",
    "strassburg": "Frankreich", "lyon": "Frankreich", "marseille": "Frankreich", "nizza": "Frankreich",
    "florenz": "Italien", "venedig": "Italien", "neapel": "Italien", "turin": "Italien", "bozen": "Italien",
    "valencia": "Spanien", "sevilla": "Spanien", "edinburgh": "Vereinigtes Königreich",
    "manchester": "Vereinigtes Königreich", "seoul": "Korea, Republik", "bangkok": "Thailand", "kairo": "Ägypten",
    "marrakesch": "Marokko", "tallinn": "Estland", "riga": "Lettland", "vilnius": "Litauen", "luxemburg": "Luxemburg",
}


def norm(text: str) -> str:
    """Kleinschreibung ohne Umlaute/Akzente/Satzzeichen, ein Leerzeichen zwischen Wörtern."""
    s = unicodedata.normalize("NFKD", text.casefold().replace("ß", "ss").replace("ä", "ae").replace("ö", "oe")
                              .replace("ü", "ue")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


@dataclass(frozen=True)
class Place:
    country: str                          # Name wie in der BMF-Liste (oder OTHER)
    place: str = "*"                      # Ort mit eigenem Satz, "*" = Land bzw. „im Übrigen“
    note: str = ""                        # freier Zusatz, z. B. die Stadt ohne eigenen Satz

    @property
    def label(self) -> str:
        shown = self.country if self.country != OTHER else "Sonstiges Land (Satz Luxemburg)"
        if self.place != "*":
            return f"{shown}, {self.place}"
        return f"{shown}, {self.note}" if self.note else shown


@dataclass(frozen=True)
class Rate:
    label: str
    p24: Decimal
    p8: Decimal


def table_for(year: int) -> dict[str, dict]:
    """Satztabelle des Jahres (bei fehlendem Jahr der nächstkleinere Eintrag)."""
    years = [y for y in sorted(RATES_BY_YEAR) if y <= year]
    if not years:
        raise ValueError(f"Für {year} sind keine Auslandssätze hinterlegt (frühestens {min(RATES_BY_YEAR)}).")
    return RATES_BY_YEAR[years[-1]]


@lru_cache(maxsize=8)
def _index(year: int) -> dict:
    table = table_for(year)
    countries: dict[str, str] = {}
    places: dict[str, tuple[str, str]] = {}
    for name, info in table.items():
        for alias in (name, info.get("en", "")):
            if alias:
                countries[norm(alias)] = name
        for place in info["rates"]:
            if place != "*":
                places[norm(place)] = (name, place)
                places.setdefault(norm(place.replace(", D. C.", "")), (name, place))
    for alias, name in COUNTRY_ALIASES.items():
        countries[norm(alias)] = name
    countries[norm(OTHER)] = OTHER
    for alias, target in PLACE_ALIASES.items():
        places[norm(alias)] = target
    cities = {norm(c): country for c, country in EXTRA_CITIES.items()}
    return {"countries": countries, "places": places, "cities": cities}


def _place_in(country: str, rest: str, idx: dict, table: dict) -> Place:
    """Ort innerhalb eines Landes: Ort mit eigenem Satz oder „im Übrigen“ mit der Stadt als Zusatz."""
    key = norm(rest)
    if not key:
        return Place(country)
    own = {norm(p): p for p in table.get(country, {}).get("rates", {}) if p != "*"}
    if key in idx["places"] and idx["places"][key][0] == country:
        return Place(country, idx["places"][key][1])
    if key in own:
        return Place(country, own[key])
    close = difflib.get_close_matches(key, list(own), n=1, cutoff=0.8)
    if close:
        return Place(country, own[close[0]])
    elsewhere = ((key in idx["countries"] and idx["countries"][key] != country)
                 or (key in idx["places"] and idx["places"][key][0] != country)
                 or (key in idx["cities"] and idx["cities"][key] != country))
    if elsewhere:
        raise ValueError(f"„{' '.join(rest.split())}“ gehört nicht zu {country}. Mehrere Länder bitte mit Datum "
                         "angeben, z. B. 03.05 Schweiz, 04.05 Österreich")
    return Place(country, "*", " ".join(rest.split()))


def lookup(text: str, year: int) -> Place | None:
    """Text -> Ort mit Satz. None = Inland. ValueError, wenn nichts passt."""
    key = norm(text)
    if key in INLAND_WORDS:
        return None
    idx, table = _index(year), table_for(year)
    countries, places, cities = idx["countries"], idx["places"], idx["cities"]
    if key in countries:
        return Place(countries[key])
    if key in places:
        country, place = places[key]
        return Place(country, place)
    if key in cities:
        return Place(cities[key])
    tokens = text.replace(",", " ").split()
    for k in range(len(tokens) - 1, 0, -1):               # „Schweiz Zürich“: Land vorn, Rest = Ort
        head = norm(" ".join(tokens[:k]))
        if head in countries:
            return _place_in(countries[head], " ".join(tokens[k:]), idx, table)
    for k in range(1, len(tokens)):                        # „Zürich, Schweiz“: Land hinten
        tail = norm(" ".join(tokens[k:]))
        if tail in countries:
            return _place_in(countries[tail], " ".join(tokens[:k]), idx, table)
    close = difflib.get_close_matches(key, list(countries) + list(places) + list(cities), n=3, cutoff=0.7)
    names = []
    for c in close:
        n = countries.get(c) or (places[c][0] if c in places else cities.get(c))
        if n and n not in names:
            names.append(n)
    hint = f" Meintest du: {', '.join(names)}?" if names else ""
    raise ValueError(f"„{' '.join(text.split())}“ kenne ich nicht.{hint} Länder, die nicht in der BMF-Liste "
                     "stehen, bitte als „Sonstiges Land“ angeben.")


_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.?(?:(\d{4}|\d{2})(?!\d))?")


def parse_countries(text: str, start: datetime, end: datetime, year: int) -> list[list[str]]:
    """Antwort -> Liste [Datum ISO, Land, Ort, Zusatz], sortiert. Leer = Inland.

    „Schweiz“ gilt für die ganze Reise. Mit Datum gilt ein Land ab diesem Tag bis zum nächsten Eintrag, Tage vor dem
    ersten Datum wie der erste Eintrag: „03.05 Deutschland, 04.05 USA New York, 08.05 Österreich“.
    """
    text = (text or "").strip()
    if norm(text) in INLAND_WORDS:
        return []
    marks = list(_DATE_RE.finditer(text))
    entries: list[tuple[date, Place | None]] = []
    if not marks:
        place = lookup(text, year)
        if place is None:
            return []
        entries.append((start.date(), place))
    else:
        if text[:marks[0].start()].strip(" ,;"):
            raise ValueError("Bitte jede Angabe mit Datum beginnen, z. B. 03.05 Deutschland, 04.05 Schweiz")
        for i, m in enumerate(marks):
            seg_end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            rest = text[m.end():seg_end].strip(" ,;")
            if not rest:
                raise ValueError(f"Zu {m.group(0)} fehlt das Land")
            day, month, yr = int(m[1]), int(m[2]), m[3]
            y = start.year if not yr else (int(yr) + 2000 if len(yr) == 2 else int(yr))
            try:
                d = date(y, month, day)
            except ValueError as err:
                raise ValueError(f"'{m.group(0)}' ist kein gültiges Datum") from err
            if not (start.date() <= d <= end.date()):
                raise ValueError(f"{d:%d.%m.%Y} liegt nicht im Reisezeitraum")
            entries.append((d, lookup(rest, year)))
    entries.sort(key=lambda e: e[0])
    if len({d for d, _ in entries}) != len(entries):
        raise ValueError("Ein Datum steht doppelt in der Angabe")
    if all(p is None for _, p in entries):
        return []
    return [[d.isoformat(), p.country if p else INLAND, p.place if p else "*", p.note if p else ""]
            for d, p in entries]


def countries_to_text(entries: list[list[str]] | None) -> str:
    """Umkehrung von parse_countries (für Korrekturfelder und Vorschläge)."""
    if not entries:
        return "Inland"
    parts = []
    for d, country, place, note in entries:
        name = country if place == "*" else f"{country} {place}"
        if note:
            name += f" {note}"
        parts.append(f"{date.fromisoformat(d):%d.%m.} {name}")
    if len(entries) == 1 and entries[0][1] != INLAND:
        return parts[0].split(" ", 1)[1]
    return ", ".join(parts)


def day_places(entries: list[list[str]] | None, start: datetime, end: datetime) -> dict[date, Place | None]:
    """Je Kalendertag der Reise der maßgebende Ort (None = Inland)."""
    out: dict[date, Place | None] = {}
    if not entries:
        return out
    parsed = [(date.fromisoformat(e[0]), None if e[1] == INLAND else Place(e[1], e[2], e[3] if len(e) > 3 else ""))
              for e in entries]
    day = start.date()
    while day <= end.date():
        chosen = parsed[0][1]
        for d, place in parsed:
            if d <= day:
                chosen = place
        out[day] = chosen
        day += timedelta(days=1)
    return out


def rate_for(place: Place, year: int) -> Rate:
    table = table_for(year)
    country = OTHER_RATES_FROM if place.country == OTHER else place.country
    rates = table[country]["rates"]
    p24, p8, _ = rates.get(place.place) or rates["*"]
    return Rate(place.label, Decimal(p24), Decimal(p8))


def day_rates(entries: list[list[str]] | None, start: datetime, end: datetime, year: int) -> dict[date, Rate | None]:
    return {d: (rate_for(p, year) if p else None) for d, p in day_places(entries, start, end).items()}


def suggest_from_text(text: str | None, year: int) -> str | None:
    """Land aus einem Ortstext (z. B. Kalendertermin) erkennen. Nur Ausland wird vorgeschlagen."""
    if not text:
        return None
    t = norm(text)
    if not t:
        return None
    idx = _index(year)
    padded = f" {t} "
    best: tuple[int, str] | None = None
    for alias, name in idx["countries"].items():
        if (len(alias) >= 4 or alias == "usa") and f" {alias} " in padded and (best is None or len(alias) > best[0]):
            best = (len(alias), name)
    for alias, (country, place) in idx["places"].items():
        if len(alias) >= 4 and f" {alias} " in padded and (best is None or len(alias) > best[0]):
            best = (len(alias), country if place == "*" else f"{country} {place}")
    for alias, country in idx["cities"].items():
        if len(alias) >= 4 and f" {alias} " in padded and (best is None or len(alias) > best[0]):
            best = (len(alias), country)
    if best is None:
        return None
    return None if best[1] == INLAND else best[1]


def country_from_iso(code: str | None, year: int) -> str | None:
    """ISO-Ländercode (z. B. vom Standort-Sensor der Companion-App) -> Land der BMF-Liste. 'DE' -> INLAND."""
    code = (code or "").strip().upper()
    if not code:
        return None
    if code == "DE":
        return INLAND
    for name, info in table_for(year).items():
        if info.get("iso") == code:
            return name
    return OTHER


def geo_entity_ids(states, keep: str | None = None) -> list[str]:
    """Sensoren, die einen ISO-Ländercode liefern (Companion-App „Geocoded Location“), für die Auswahl in den Optionen.

    `states` sind Zustände mit entity_id und attributes; `keep` ist die bereits gewählte Entität (bleibt immer wählbar).
    """
    found = {s.entity_id for s in states
             if s.entity_id.startswith("sensor.") and ((s.attributes or {}).get("iso_country_code")
                                                       or (s.attributes or {}).get("country_code"))}
    if keep:
        found.add(keep)
    return sorted(found)
