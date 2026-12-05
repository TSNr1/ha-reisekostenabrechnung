"""Monats- und Jahresübersicht über die erstellten Abrechnungen (reines Python, ohne Home-Assistant-Abhängigkeit)."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from .engine import ZERO, Statement

MONTH_NAMES = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
               "Oktober", "November", "Dezember")
FILE_PREFIX = "Reisekostenuebersicht_"
FILE_PATTERN = re.compile(rf"^{FILE_PREFIX}\d{{4}}(-\d{{2}})?\.(pdf|csv)$")
CSV_HEADER = ("Nummer", "Start", "Ende", "Reise", "Zweck", "Tage", "Verpflegung EUR", "Kilometer",
              "Fahrtkosten EUR", "Übernachtung EUR", "Summe EUR", "Länder")


@dataclass(frozen=True)
class SummaryRow:
    number: str
    start: datetime
    end: datetime
    name: str
    purpose: str
    total: Decimal
    days: int | None = None              # None: Abrechnung aus einer älteren Version, ohne Aufschlüsselung
    per_diem: Decimal | None = None
    km: Decimal | None = None
    km_amount: Decimal | None = None
    lodging: Decimal | None = None       # Übernachtungskosten laut Beleg
    countries: str = ""                  # Auslandsorte der Reise, durch „; “ getrennt (leer = Inland)


@dataclass(frozen=True)
class Summary:
    year: int
    month: int | None                    # None = ganzes Jahr
    person: str
    company: str
    rows: list[SummaryRow]

    @property
    def label(self) -> str:
        return period_label(self.year, self.month)

    @property
    def total(self) -> Decimal:
        return sum((r.total for r in self.rows), ZERO)

    @property
    def per_diem_total(self) -> Decimal:
        return sum((r.per_diem or ZERO for r in self.rows), ZERO)

    @property
    def km_amount_total(self) -> Decimal:
        return sum((r.km_amount or ZERO for r in self.rows), ZERO)

    @property
    def lodging_total(self) -> Decimal:
        return sum((r.lodging or ZERO for r in self.rows), ZERO)

    @property
    def km_total(self) -> Decimal:
        return sum((r.km or ZERO for r in self.rows), ZERO)

    @property
    def has_gaps(self) -> bool:
        """Mindestens eine Abrechnung ohne Aufschlüsselung (ältere Version)."""
        return any(r.per_diem is None for r in self.rows)


def period_label(year: int, month: int | None) -> str:
    return f"{MONTH_NAMES[month - 1]} {year}" if month else str(year)


def period_key(year: int, month: int | None) -> str:
    return f"{year}-{month:02d}" if month else str(year)


def in_period(end: datetime, year: int, month: int | None) -> bool:
    """Eine Reise gehört in den Zeitraum, in dem sie endet (wie die Summen-Sensoren und die Nummernvergabe)."""
    return end.year == year and (month is None or end.month == month)


def row_from_statement(number: str, st: Statement, stored_total: Decimal) -> SummaryRow | None:
    """Zeile mit Aufschlüsselung. None, wenn die Neuberechnung nicht zur ausgestellten Abrechnung passt
    (z. B. weil sich die Sätze danach geändert haben): dann gilt die ausgestellte Summe ohne Aufschlüsselung."""
    if st.total != stored_total:
        return None
    per_diem = st.per_diem_total
    lodging = st.lodging_total
    return SummaryRow(
        number=number, start=st.trip.start, end=st.trip.end, name=st.meta.trip_name, purpose=st.meta.purpose,
        total=st.total, days=st.calendar_days, per_diem=per_diem,
        km=sum((Decimal(str(v)) for v in st.trip.km.values()), ZERO), km_amount=st.total - per_diem - lodging,
        lodging=lodging, countries="; ".join(st.foreign_places))


def _money(value: Decimal | None) -> str:
    return "" if value is None else f"{value:.2f}".replace(".", ",")


def _text(value: str | None) -> str:
    """Schutz vor Formeln: Tabellenprogramme führen Zellen aus, die mit = + - @ beginnen."""
    value = value or ""
    return "'" + value if value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def render_csv(summary: Summary) -> str:
    """Semikolon-getrennt mit Dezimalkomma, so öffnet Excel die Datei in einer deutschen Einstellung direkt."""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(CSV_HEADER)
    for r in summary.rows:
        km = "" if r.km is None else (f"{r.km.normalize():f}".replace(".", ",") if r.km else "0")
        w.writerow([r.number, f"{r.start:%d.%m.%Y %H:%M}", f"{r.end:%d.%m.%Y %H:%M}", _text(r.name),
                    _text(r.purpose), "" if r.days is None else r.days, _money(r.per_diem), km,
                    _money(r.km_amount), _money(r.lodging), _money(r.total), _text(r.countries)])
    if summary.has_gaps:       # Teilsummen wären neben der Gesamtsumme irreführend
        w.writerow(["Summe", "", "", "", "", "", "", "", "", "", _money(summary.total), ""])
    else:
        w.writerow(["Summe", "", "", "", "", "", _money(summary.per_diem_total),
                    f"{summary.km_total.normalize():f}".replace(".", ",") if summary.km_total else "0",
                    _money(summary.km_amount_total), _money(summary.lodging_total), _money(summary.total), ""])
    return buf.getvalue()
