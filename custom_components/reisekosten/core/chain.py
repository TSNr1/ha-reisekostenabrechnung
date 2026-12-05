"""Dreimonatsfrist für Verpflegungspauschalen (§ 9 Abs. 4a Satz 6 und 7 EStG). Reines Python.

Eine „Kette“ ist die Folge der Aufenthalte an derselben Adresse:

* Sie beginnt, sobald innerhalb von 7 aufeinanderfolgenden Tagen mindestens 3 Tage an der Adresse liegen
  (auch über den Wochenwechsel hinweg, z. B. Samstag bis Montag).
* Sie bleibt bestehen, solange zwischen zwei Aufenthalten höchstens 28 Tage (4 Wochen) liegen. Wochen mit
  weniger als 3 Tagen unterbrechen sie nicht, erst 28 Tage am Stück ohne Aufenthalt beenden sie.
* Die Pauschale gibt es für die ersten drei Monate ab Beginn der Kette; danach entfällt sie für diese Adresse.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, timedelta

MIN_DAYS = 3        # so viele Aufenthaltstage ...
WINDOW_DAYS = 7     # ... innerhalb von 7 aufeinanderfolgenden Tagen lassen die Kette beginnen
GAP_DAYS = 28       # mehr Tage zwischen zwei Aufenthalten (also 28 Tage ohne Aufenthalt) beenden die Kette
MONTHS = 3          # Dauer der Frist
WARN_MONTHS = 2     # ab dieser Kettenlänge gibt es den Hinweis „Frist läuft bald ab“

_PLZ = re.compile(r"\b(\d{5})\b")
_COUNTRY_TAIL = re.compile(r"(?:,\s*(?:deutschland|germany|de)|\s+deutschland)\s*$", re.I)
# „Hauptstr. 1“, „Am Markt 3-5“, „Bahnhofstraße 12a“ (Straße mit Hausnummer), nicht „2. OG“
_STREET = re.compile(r"^[^\W\d_][^\d]*?\s*\d+\s*[a-zA-Z]?(?:\s*[-/]\s*\d+\s*[a-zA-Z]?)?$")


def _flat(text: str) -> str:
    """Kleinschreibung ohne Satz- und Leerzeichen; „Straße“, „Strasse“ und „Str.“ werden gleich."""
    t = text.casefold().replace("ß", "ss").replace("strasse", "str")
    return re.sub(r"[\W_]+", "", t)


def address_key(location: str | None) -> str:
    """Vergleichsschlüssel einer Adresse: Straße mit Hausnummer und Postleitzahl, sonst der ganze Text.

    „Kurszentrum, Hauptstr. 1, 70734 Fellbach“ und „Hauptstraße 1, 70734 Fellbach“ ergeben denselben Schlüssel.
    """
    raw = (location or "").strip()
    if not raw:
        return ""
    raw = _COUNTRY_TAIL.sub("", raw)
    m = _PLZ.search(raw)
    if not m:
        return _flat(raw)
    parts = [p.strip() for p in re.split(r"[,\n;]", raw[:m.start()]) if p.strip()]
    street = next((p for p in parts if _STREET.match(p)), parts[-1] if parts else "")
    return f"{_flat(street)}|{m.group(1)}"


def address_label(location: str | None, limit: int = 100) -> str:
    """Lesbare Kurzform der Adresse für Frage und Nachweis (eine Zeile)."""
    return " ".join((location or "").split())[:limit]


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def deadline_for(start: date) -> date:
    """Letzter Tag mit Verpflegungspauschale: drei Monate ab dem ersten Tag der Kette."""
    return add_months(start, MONTHS) - timedelta(days=1)


@dataclass(frozen=True)
class Chain:
    key: str
    label: str
    start: date
    days: tuple[date, ...]

    @property
    def id(self) -> str:
        return f"{self.key}@{self.start.isoformat()}"

    @property
    def last(self) -> date:
        return self.days[-1]

    @property
    def deadline(self) -> date:
        return deadline_for(self.start)


def find_chains(stays: dict[str, dict[str, str]]) -> list[Chain]:
    """Alle Ketten aus den Aufenthalten {ISO-Tag: {Adress-Schlüssel: Bezeichnung}}."""
    by_key: dict[str, dict[date, str]] = {}
    for iso, entries in stays.items():
        day = date.fromisoformat(iso)
        for key, label in (entries or {}).items():
            if key:
                by_key.setdefault(key, {})[day] = label
    chains: list[Chain] = []
    for key, dated in by_key.items():
        days = sorted(dated)
        i, n = 0, len(days)
        while i < n:
            s = next((k for k in range(i, n - MIN_DAYS + 1)
                      if (days[k + MIN_DAYS - 1] - days[k]).days < WINDOW_DAYS), None)
            if s is None:
                break
            e = s
            while e + 1 < n and (days[e + 1] - days[e]).days <= GAP_DAYS:
                e += 1
            chains.append(Chain(key, dated[days[e]], days[s], tuple(days[s:e + 1])))
            i = e + 1
    return sorted(chains, key=lambda c: (c.start, c.key))


def chains_for_trip(stays: dict[str, dict[str, str]], first: date, last: date) -> list[dict]:
    """Ketten, die in die Reise [first, last] hineinreichen, als speicherbare Daten.

    `days`: alle Aufenthaltstage der Kette bis zum Reiseende; `over`: Tage dieser Reise nach Ablauf der Frist.
    """
    out = []
    for c in find_chains(stays):
        if not any(first <= d <= last for d in c.days):
            continue
        deadline = c.deadline
        out.append({
            "id": c.id, "key": c.key, "label": c.label,
            "start": c.start.isoformat(), "deadline": deadline.isoformat(),
            "days": [d.isoformat() for d in c.days if d <= last],
            "over": [d.isoformat() for d in c.days if first <= d <= last and d > deadline],
        })
    return out


def week_counts(days: list[date]) -> list[tuple[int, int, int]]:
    """(ISO-Jahr, Kalenderwoche, Anzahl Aufenthaltstage) in zeitlicher Reihenfolge."""
    counts: dict[tuple[int, int], int] = {}
    for d in sorted(set(days)):
        iso = d.isocalendar()
        counts[(iso[0], iso[1])] = counts.get((iso[0], iso[1]), 0) + 1
    return [(y, w, n) for (y, w), n in sorted(counts.items())]
