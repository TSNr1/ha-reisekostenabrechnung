"""Rückfrage-Ablauf (Wizard) nach einer Reise. Reines Python, ohne Home Assistant."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from .engine import Trip, per_diem
from .foreign import day_rates, parse_countries
from .rules import Rules

STEPS = ("activity", "name", "country", "purpose", "km", "overnight", "lodging", "frist", "meals")
SKIP = {"", "-", "nein", "keine", "0"}
MEAL_LETTERS = {"F": "breakfast", "M": "lunch", "A": "dinner"}


@dataclass
class Pending:
    id: str
    start: datetime
    end: datetime
    name: str | None = None
    purpose: str | None = None
    km_car: Decimal | None = None
    overnight: bool | None = None
    meals: dict[date, set[str]] | None = None
    lodging: Decimal | None = None       # Übernachtungskosten laut Beleg; None = noch nicht gefragt
    lodging_note: str = ""               # Hotel / Rechnungsnummer als Verweis auf den Beleg
    # Auslandsreisen: [[Datum ISO, Land, Ort, Zusatz], ...] (Land gilt ab dem Datum); [] = Inland; None = noch nicht gefragt
    countries: list[list[str]] | None = None
    note: str = ""
    away_minutes: int | None = None      # Summe mehrerer Abwesenheiten am selben Tag
    activity: str | None = "self"        # "self" (selbstständig) | "employee" (angestellt); None = noch fragen
    # Dreimonatsfrist: Aufenthalte je Tag {ISO-Tag: {Adress-Schlüssel: Adresse}} aus dem Kalender (None = noch nicht
    # gelesen), Ketten mit Tagen nach Fristende (siehe core.chain.chains_for_trip) und die Entscheidung dazu
    # (None = noch offen, True = keine Pauschale ab Fristende, False = ohne Kürzung abrechnen).
    stays: dict[str, dict[str, str]] | None = None
    chains: list[dict] = field(default_factory=list)
    frist: bool | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id, "start": self.start.isoformat(), "end": self.end.isoformat(),
            "name": self.name, "purpose": self.purpose,
            "km_car": None if self.km_car is None else str(self.km_car),
            "overnight": self.overnight,
            "meals": None if self.meals is None else
            {d.isoformat(): sorted(v) for d, v in self.meals.items()},
            "lodging": None if self.lodging is None else str(self.lodging), "lodging_note": self.lodging_note,
            "countries": self.countries,
            "note": self.note, "away_minutes": self.away_minutes, "activity": self.activity,
            "stays": self.stays, "chains": self.chains, "frist": self.frist,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Pending":
        meals = data.get("meals")
        return cls(
            id=data["id"],
            start=datetime.fromisoformat(data["start"]),
            end=datetime.fromisoformat(data["end"]),
            name=data.get("name"), purpose=data.get("purpose"),
            km_car=None if data.get("km_car") is None else Decimal(data["km_car"]),
            overnight=data.get("overnight"),
            meals=None if meals is None else
            {date.fromisoformat(k): set(v) for k, v in meals.items()},
            lodging=None if data.get("lodging") is None else Decimal(data["lodging"]),
            lodging_note=data.get("lodging_note", ""),
            countries=data.get("countries"),
            note=data.get("note", ""), away_minutes=data.get("away_minutes"),
            activity=data.get("activity", "self"),
            stays=data.get("stays"), chains=data.get("chains") or [], frist=data.get("frist"),
        )


def crosses_midnight(p: Pending) -> bool:
    return p.start.date() != p.end.date()


def frist_days(p: Pending) -> frozenset[date]:
    """Tage ohne Verpflegungspauschale wegen Dreimonatsfrist (nur wenn so entschieden)."""
    if not p.frist:
        return frozenset()
    return frozenset(date.fromisoformat(d) for c in p.chains for d in c["over"])


def frist_note(p: Pending) -> str:
    """Begründung für die Abrechnung: Adresse und Beginn der Kette."""
    if not p.frist:
        return ""
    return "; ".join(f"{c['label']}, seit {date.fromisoformat(c['start']):%d.%m.%Y} (Nachweis liegt bei)"
                     for c in p.chains)


def to_trip(p: Pending) -> Trip:
    km = {"car": p.km_car} if p.km_car and p.km_car > 0 else {}
    away = timedelta(minutes=p.away_minutes) if p.away_minutes is not None and not crosses_midnight(p) else None
    return Trip(p.start, p.end, overnight=bool(p.overnight), meals=p.meals or {}, km=km, away=away,
                lodging=p.lodging or Decimal(0), lodging_note=p.lodging_note,
                day_rates=day_rates(p.countries, p.start, p.end, p.end.year) if p.countries else {},
                frist_days=frist_days(p), frist_note=frist_note(p))


def qualifies(start: datetime, end: datetime, rules: Rules) -> bool:
    """Gibt es für diese Abwesenheit überhaupt eine Verpflegungspauschale?"""
    return qualifies_span(end - start, rules)


def qualifies_span(span: timedelta, rules: Rules) -> bool:
    if span <= timedelta(0):
        return False
    limit = timedelta(hours=float(rules.min_hours))
    return span > limit if rules.strictly_more_than else span >= limit


def next_step(p: Pending, rules: Rules, ask_lodging: bool = False, ask_foreign: bool = False) -> str | None:
    if p.activity is None:
        return "activity"
    if p.name is None:
        return "name"
    if p.countries is None:
        if ask_foreign:
            return "country"
        p.countries = []                 # Auslandsreisen werden nicht abgefragt: alles Inland
    if p.purpose is None:
        return "purpose"
    if p.km_car is None:
        if rules.km_enabled:
            return "km"
        p.km_car = Decimal(0)            # Kilometer werden nicht abgerechnet
    if p.overnight is None:
        days = (p.end.date() - p.start.date()).days
        if days == 1:
            return "overnight"
        p.overnight = days >= 2          # eintägig: nein, ab zwei Mitternächten: ja
    if p.lodging is None:
        if ask_lodging and p.overnight:
            return "lodging"
        p.lodging = Decimal(0)           # keine Übernachtung oder Hotelkosten werden nicht erfasst
    if p.chains and p.frist is None:
        return "frist"                   # Tätigkeitsstätte länger als drei Monate: Kürzung bestätigen lassen
    if p.meals is None:
        if per_diem(to_trip(p), rules):
            return "meals"
        p.meals = {}
    return None


def parse_km(text: str) -> Decimal:
    t = text.strip().lower().replace("km", "").replace(",", ".").strip()
    if t in SKIP:
        return Decimal("0")
    try:
        value = Decimal(t)
    except InvalidOperation as err:
        raise ValueError("Bitte eine Zahl eingeben, z. B. 123,5") from err
    if value < 0:
        raise ValueError("Kilometer dürfen nicht negativ sein")
    return value


def parse_lodging(text: str) -> tuple[Decimal, str]:
    """'189,90 Hotel Mercure, RE 4711' -> (189.90, 'Hotel Mercure, RE 4711'); 'Keine' -> (0, '')."""
    t = text.strip()
    if t.lower() in SKIP:
        return Decimal("0"), ""
    m = re.match(r"^(\d[\d.,]*)\s*(?:€|eur|euro)?\s*(.*)$", t, re.I | re.S)
    if not m:
        raise ValueError("Bitte den Betrag zuerst eingeben, z. B. 189,90 Hotel Mercure")
    num = m[1].rstrip(".,")
    if "," in num:
        num = num.replace(".", "").replace(",", ".")
    elif num.count(".") > 1 or re.search(r"\.\d{3}$", num):
        num = num.replace(".", "")                # 1.234 / 1.234.567 = Tausenderpunkt
    try:
        value = Decimal(num).quantize(Decimal("0.01"))
    except InvalidOperation as err:
        raise ValueError("Bitte einen gültigen Betrag eingeben, z. B. 189,90") from err
    if value > Decimal("100000"):
        raise ValueError("Der Betrag ist zu hoch – bitte prüfen")
    return value, " ".join(m[2].split())[:120]


_MEAL_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\s*([FMA]*)$", re.I)


def meals_to_text(meals: dict[date, set[str]] | None) -> str:
    """Umkehrung von parse_meals: {8.1.: {Frühstück, Abend}} -> '08.01 FA'."""
    parts = []
    for d in sorted(meals or {}):
        letters = "".join(c for c, name in MEAL_LETTERS.items() if name in meals[d])
        if letters:
            parts.append(f"{d:%d.%m}" + ("" if len(letters) == 3 else f" {letters}"))
    return ", ".join(parts)


def parse_meals(text: str, start: datetime, end: datetime) -> dict[date, set[str]]:
    """'08.01 FA, 09.01 M' -> {8.1.: {Frühstück, Abend}, 9.1.: {Mittag}}.
    F = Frühstück, M = Mittag, A = Abend. Ohne Buchstaben: alle drei Mahlzeiten."""
    if text.strip().lower() in SKIP:
        return {}
    result: dict[date, set[str]] = {}
    for part in re.split(r"[,;]", text):
        part = part.strip()
        if not part:
            continue
        m = _MEAL_RE.match(part)
        if not m:
            raise ValueError(f"'{part}' nicht verständlich. Beispiel: 08.01 FA, 09.01 M")
        day, month, year, letters = int(m[1]), int(m[2]), m[3], m[4].upper()
        year_i = start.year if not year else (int(year) + 2000 if len(year) == 2 else int(year))
        try:
            d = date(year_i, month, day)
        except ValueError as err:
            raise ValueError(f"'{part}' ist kein gültiges Datum") from err
        if not (start.date() <= d <= end.date()):
            raise ValueError(f"{d:%d.%m.%Y} liegt nicht im Reisezeitraum")
        meals = {MEAL_LETTERS[c] for c in letters} or set(MEAL_LETTERS.values())
        result.setdefault(d, set()).update(meals)
    return result


def apply_answer(p: Pending, step: str, text: str) -> None:
    """Übernimmt eine Antwort. Wirft ValueError bei Eingabefehlern."""
    text = (text or "").strip()
    if step == "activity":
        if text.lower() not in ("self", "employee"):
            raise ValueError("Bitte Selbstständig oder Angestellt wählen")
        p.activity = text.lower()
    elif step == "name":
        p.name = "Dienstreise" if text in ("", "-") else text
    elif step == "purpose":
        p.purpose = "Dienstreise" if text in ("", "-") else text
    elif step == "country":
        p.countries = parse_countries(text, p.start, p.end, p.end.year)
    elif step == "km":
        p.km_car = parse_km(text)
    elif step == "overnight":
        p.overnight = text.lower() in ("yes", "ja", "j", "true")
    elif step == "lodging":
        p.lodging, p.lodging_note = parse_lodging(text)
    elif step == "frist":
        p.frist = text.lower() in ("yes", "ja", "j", "true")
    elif step == "meals":
        p.meals = parse_meals(text, p.start, p.end)
    else:
        raise ValueError(f"Unbekannter Schritt: {step}")
