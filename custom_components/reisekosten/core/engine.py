"""Rechenkern der Reisekostenabrechnung (reines Python, ohne Home-Assistant-Abhängigkeit)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from .foreign import Rate
from .rules import Rules

CENT = Decimal("0.01")
ZERO = Decimal("0")

MEAL_NAMES = {"breakfast": "Frühstück", "lunch": "Mittagessen", "dinner": "Abendessen"}
VEHICLE_NAMES = {"car": "Pkw", "motorcycle": "Motorrad", "scooter": "Motorroller"}


def money(value) -> Decimal:
    return Decimal(value).quantize(CENT, ROUND_HALF_UP)


def fmt_money(value: Decimal) -> str:
    """14.5 -> '14,50 EUR' (deutsches Format, Tausenderpunkt)."""
    s = f"{money(value):,.2f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " EUR"


def fmt_hours(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def fmt_date(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def _elapsed(a: datetime, b: datetime) -> timedelta:
    """Echte verstrichene Zeit (auch über Zeitumstellungen hinweg)."""
    return b.astimezone(timezone.utc) - a.astimezone(timezone.utc)


@dataclass
class Trip:
    """Eine Reise: Abfahrt, Rückkehr und alles, was Home Assistant nicht wissen kann."""

    start: datetime
    end: datetime
    overnight: bool = False                      # Auswärtsübernachtung?
    meals: dict[date, set[str]] = field(default_factory=dict)   # gestellte Mahlzeiten
    km: dict[str, Decimal] = field(default_factory=dict)        # car | motorcycle | scooter
    # Nur eintägig: tatsächlich abwesende Zeit, wenn mehrere Abwesenheiten desselben
    # Kalendertages zusammengerechnet werden (sonst: Ende minus Start).
    away: timedelta | None = None
    # Übernachtungskosten laut Beleg (Gesamtbetrag brutto) und ein Hinweis, z. B. Hotel und Rechnungsnummer.
    lodging: Decimal = ZERO
    lodging_note: str = ""
    # Auslandsreisen: Satz je Kalendertag (fehlt der Tag oder ist None: Inlandssätze aus den Regeln).
    day_rates: dict[date, Rate | None] = field(default_factory=dict)
    # Dreimonatsfrist: an diesen Tagen gibt es keine Verpflegungspauschale (Tätigkeitsstätte länger als drei Monate);
    # `frist_note` nennt Adresse und Fristbeginn für die Begründung auf der Abrechnung.
    frist_days: frozenset[date] = frozenset()
    frist_note: str = ""

    def __post_init__(self) -> None:
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise ValueError("start und end brauchen eine Zeitzone")
        self.end = self.end.astimezone(self.start.tzinfo)
        if self.end <= self.start:
            raise ValueError("Ende muss nach dem Start liegen")
        if (self.end.date() - self.start.date()).days >= 2:
            self.overnight = True                # mehr als eine Mitternacht => mehrtägig


@dataclass(frozen=True)
class DayAmount:
    day: date
    kind: str                    # single | arrival | full | departure
    shown: timedelta             # angezeigte Abwesenheit an diesem Tag
    gross: Decimal               # Pauschale vor Kürzung
    cut: Decimal = ZERO          # Kürzung (positiv)
    meals: tuple[str, ...] = ()
    place: str | None = None     # Ausland: Land/Ort dieses Tages; None = Inland
    p24: Decimal = ZERO          # Pauschale für 24 Stunden an diesem Tag (Grundlage der Kürzung)
    frist: bool = False          # keine Pauschale wegen Dreimonatsfrist

    @property
    def net(self) -> Decimal:
        return self.gross - self.cut


@dataclass(frozen=True)
class Line:
    day: date
    text: str
    sub: str | None
    net: Decimal
    tax: Decimal = ZERO

    @property
    def gross(self) -> Decimal:
        return self.net + self.tax


@dataclass(frozen=True)
class Accounts:
    per_diem: str = "4664"
    per_diem_label: str = "Mahlzeiten-Pauschale DE"
    km: str = ""
    km_label: str = "Fahrtkosten-Pauschale DE"
    lodging: str = ""
    lodging_label: str = "Übernachtungskosten laut Beleg"
    contra: str = ""
    payment: str = "Bar"


@dataclass(frozen=True)
class Meta:
    company: str
    person: str
    street: str
    city: str
    trip_name: str = ""
    purpose: str = ""
    route: str = ""
    number: str = ""
    user: str = ""
    status: str = "erstellt"
    note: str = ""
    accounts: Accounts = field(default_factory=Accounts)


@dataclass(frozen=True)
class Booking:
    label: str
    payment: str
    tax_rate: str
    account: str
    contra: str
    gross: Decimal
    tax: Decimal
    net: Decimal


@dataclass(frozen=True)
class Statement:
    trip: Trip
    meta: Meta
    rules: Rules
    days: list[DayAmount]
    lines: list[Line]
    bookings: list[Booking]
    calendar_days: int

    @property
    def total(self) -> Decimal:
        return sum((l.gross for l in self.lines), ZERO)

    @property
    def foreign_places(self) -> list[str]:
        """Orte im Ausland in der Reihenfolge der Reise (ohne Wiederholung)."""
        out: list[str] = []
        for d in self.days:
            if d.place and d.place not in out:
                out.append(d.place)
        return out

    @property
    def lodging_total(self) -> Decimal:
        return sum((l.net for l in self.lines if l.text == "Übernachtungskosten laut Beleg"), ZERO)

    @property
    def per_diem_total(self) -> Decimal:
        return sum((d.net for d in self.days), ZERO)


def _qualifies(span: timedelta, rules: Rules) -> bool:
    limit = timedelta(hours=float(rules.min_hours))
    return span > limit if rules.strictly_more_than else span >= limit


def _cut_for(meals: set[str], rules: Rules, p24: Decimal | None = None) -> Decimal:
    """Kürzung für gestellte Mahlzeiten: Anteil der 24-Stunden-Pauschale des Reisetages (Ausland: des Landes)."""
    base = rules.p24 if p24 is None else p24
    pct = {"breakfast": rules.cut_breakfast, "lunch": rules.cut_lunch,
           "dinner": rules.cut_dinner}
    return money(sum((base * pct[m] for m in meals), ZERO))


def per_diem(trip: Trip, rules: Rules) -> list[DayAmount]:
    """Verpflegungspauschale je Kalendertag, inklusive Kürzung für gestellte Mahlzeiten."""
    s, e = trip.start, trip.end
    d0, d1 = s.date(), e.date()
    raw: list[DayAmount] = []

    def rates(day: date) -> tuple[Decimal, Decimal, Decimal, str | None]:
        """(24 Stunden, An-/Abreise bzw. mehr als 8 Stunden, 24 Stunden für die Kürzung, Ort) des Tages."""
        r = trip.day_rates.get(day)
        if r is None:
            return rules.p24, rules.arrival_departure, rules.p24, None
        return r.p24, r.p8, r.p24, r.label

    def single_rate(day: date) -> Decimal:
        r = trip.day_rates.get(day)
        return rules.p8 if r is None else r.p8

    if d0 == d1:
        span = trip.away if trip.away is not None else _elapsed(s, e)
        if _qualifies(span, rules):
            raw.append(DayAmount(d0, "single", span, single_rate(d0)))

    elif trip.overnight:
        tz = s.tzinfo
        arrival_shown = datetime.combine(d0 + timedelta(days=1), time(0, 0), tz) - s
        departure_shown = e - datetime.combine(d1, time(0, 0), tz)
        raw.append(DayAmount(d0, "arrival", arrival_shown, rates(d0)[1]))
        day = d0 + timedelta(days=1)
        while day < d1:
            raw.append(DayAmount(day, "full", timedelta(hours=24), rates(day)[0]))
            day += timedelta(days=1)
        raw.append(DayAmount(d1, "departure", departure_shown, rates(d1)[1]))

    else:  # über Mitternacht, aber ohne Übernachtung
        span = _elapsed(s, e)
        if _qualifies(span, rules):
            midnight = datetime.combine(d1, time(0, 0), s.tzinfo)
            before, after = _elapsed(s, midnight), _elapsed(midnight, e)
            if rules.midnight_rule == "end_day":
                day = d1
            elif rules.midnight_rule == "start_day":
                day = d0
            else:
                day = d0 if before > after else d1
            raw.append(DayAmount(day, "single", span, single_rate(day)))

    result = []
    for d in raw:
        meals = trip.meals.get(d.day, set())
        r = trip.day_rates.get(d.day)
        p24 = rules.p24 if r is None else r.p24
        if d.day in trip.frist_days:
            result.append(DayAmount(d.day, d.kind, d.shown, ZERO, ZERO, (), None if r is None else r.label, p24, True))
            continue
        cut = min(_cut_for(meals, rules, p24), d.gross)
        result.append(DayAmount(d.day, d.kind, d.shown, d.gross, cut,
                                tuple(m for m in MEAL_NAMES if m in meals),
                                None if r is None else r.label, p24))
    return result


def _km_text(km: Decimal) -> str:
    return f"{km.normalize():f}".replace(".", ",")


def build_statement(trip: Trip, meta: Meta, rules: Rules) -> Statement:
    days = per_diem(trip, rules)
    lines: list[Line] = []

    run: list[DayAmount] = []
    frist_run: list[DayAmount] = []

    def where(d: DayAmount) -> str:
        return f" – {d.place}" if d.place else ""

    def flush_frist() -> None:
        """Tage ohne Pauschale wegen Dreimonatsfrist: eine Zeile je zusammenhängendem Abschnitt, mit Begründung."""
        if not frist_run:
            return
        a, b = frist_run[0].day, frist_run[-1].day
        span = fmt_date(a) if a == b else f"{fmt_date(a)} - {fmt_date(b)}"
        sub = "Dreimonatsfrist (§ 9 Abs. 4a Satz 6 EStG): Tätigkeitsstätte länger als drei Monate"
        if trip.frist_note:
            sub += f" – {trip.frist_note}"
        lines.append(Line(a, f"Verpflegungspausch. {span}: keine Pauschale", sub, ZERO))
        frist_run.clear()

    def flush_run() -> None:
        if not run:
            return
        first = run[0]
        if len(run) == 1:
            text = f"Verpflegungspausch. {fmt_date(first.day)} voller Tag{where(first)}"
        else:
            text = (f"Verpflegungspausch. {len(run)} Tage ab {fmt_date(first.day)} "
                    f"x {int(first.gross) if first.gross == int(first.gross) else first.gross} EUR{where(first)}")
        lines.append(Line(first.day, text, None, sum((d.net for d in run), ZERO)))
        run.clear()

    for d in days:
        if d.frist:
            flush_run()
            frist_run.append(d)
            continue
        flush_frist()
        if d.kind == "full" and not d.meals and (not run or (run[0].place, run[0].gross) == (d.place, d.gross)):
            run.append(d)
            continue
        flush_run()
        if d.kind == "full" and not d.meals:                    # anderes Land: neue Gruppe beginnen
            run.append(d)
            continue
        stamp = fmt_date(d.day)
        hours = fmt_hours(d.shown)
        if d.kind == "arrival":
            lines.append(Line(d.day, f"Verpflegungspausch. {stamp} Anreisetag ({hours} Std.){where(d)}",
                              f"Abreise: {trip.start:%H:%M}", d.gross))
        elif d.kind == "departure":
            lines.append(Line(d.day, f"Verpflegungspausch. {stamp} Abreisetag ({hours} Std.){where(d)}",
                              f"Rückkehr: {trip.end:%H:%M}", d.gross))
        elif d.kind == "single":
            lines.append(Line(d.day, f"Verpflegungspausch. {stamp} ({hours} Std.){where(d)}",
                              f"Abreise: {trip.start:%H:%M}, Rückkehr: {trip.end:%H:%M}", d.gross))
        else:  # voller Tag mit Kürzung
            lines.append(Line(d.day, f"Verpflegungspausch. {stamp} voller Tag{where(d)}", None, d.gross))
        if d.cut:
            names = ", ".join(MEAL_NAMES[m] for m in d.meals)
            lines.append(Line(d.day, f"Kürzung gestellte Mahlzeiten {stamp}: {names}", None, -d.cut))
    flush_run()
    flush_frist()

    km_total = ZERO
    for key, rate in (("car", rules.km_car), ("motorcycle", rules.km_motorcycle),
                      ("scooter", rules.km_scooter)):
        km = Decimal(str(trip.km.get(key, 0)))
        if km > 0:
            amount = money(km * rate)
            km_total += amount
            lines.append(Line(trip.start.date(),
                              f"Fahrtkosten {VEHICLE_NAMES[key]}: {_km_text(km)} km x {fmt_money(rate)}",
                              None, amount))

    lodging = money(trip.lodging) if trip.lodging and trip.lodging > 0 else ZERO
    if lodging:
        lines.append(Line(trip.start.date(), "Übernachtungskosten laut Beleg", trip.lodging_note or None, lodging))

    acc = meta.accounts
    bookings: list[Booking] = []
    pd_home = sum((d.net for d in days if not d.place), ZERO)
    pd_abroad = sum((d.net for d in days if d.place), ZERO)
    if pd_home:
        bookings.append(Booking(acc.per_diem_label, acc.payment, "0.0", acc.per_diem,
                                acc.contra, pd_home, ZERO, pd_home))
    if pd_abroad:
        bookings.append(Booking(acc.per_diem_label.replace(" DE", " Ausland"), acc.payment, "0.0", acc.per_diem,
                                acc.contra, pd_abroad, ZERO, pd_abroad))
    if km_total:
        bookings.append(Booking(acc.km_label, acc.payment, "0.0", acc.km,
                                acc.contra, km_total, ZERO, km_total))

    if lodging:
        bookings.append(Booking(acc.lodging_label, acc.payment, "0.0", acc.lodging,
                                acc.contra, lodging, ZERO, lodging))

    calendar_days = (trip.end.date() - trip.start.date()).days + 1
    return Statement(trip, meta, rules, days, lines, bookings, calendar_days)
