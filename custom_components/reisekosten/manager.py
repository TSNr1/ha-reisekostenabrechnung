"""Steuerung: erkennt Reisen über die Person, fragt per Handy nach und erzeugt die PDF."""
from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACC_CONTRA, ACC_LODGING, CONF_ASK_FOREIGN, CONF_ASK_HOTEL, CONF_CHECK_FRIST, CONF_GEO_SENSOR, ACC_KM, ACC_PAYMENT, ACC_PER_DIEM, ACTION_PREFIX, ARRIVAL_DEBOUNCE_SECONDS,
    CONF_CALENDARS, CONF_CITY, CONF_COMPANY, CONF_NAME, CONF_NOTIFY, CONF_PERSON, CONF_STREET, CONF_ZONE,
    ACCOUNT_TABLE, ACTIVITY_EMPLOYEE, ACTIVITY_SELF, CONF_CHART, CONF_EMPLOYMENT, CONF_ODOMETER,
    CONF_WORK_ZONE, DEFAULT_ZONE, DOMAIN, OPT_ACCOUNTS, OPT_CALENDAR_REQUIRED, OPT_OUTPUT_DIR, OPT_RULES, OPT_UPLOAD_ONEDRIVE, ONEDRIVE_FOLDER, OUTPUT_SUBDIR, PDF_VIEW_URL, PROOF_VIEW_URL, STORAGE_KEY, EXPORT_VIEW_URL,
    STORAGE_VERSION,
    DEFAULT_REMINDER_COUNT, DEFAULT_REMINDER_HOURS, DEFAULT_REMINDER_LATER_HOURS, OPT_REMINDER_COUNT,
    OPT_AUTO_YEAR_EXPORT, OPT_REMINDER_HOURS, OPT_REMINDER_LATER_HOURS, REMINDER_CHECK_SECONDS,
    STAYS_IMPORT_DELAY_SECONDS, STAYS_LOOKBACK_MONTHS, OPT_QUESTION_DELAY, DEFAULT_QUESTION_DELAY_MINUTES,
)
from .core.calendar_match import pick_event, stay_days
from .core.chain import WARN_MONTHS, add_months, address_key, chains_for_trip, find_chains, GAP_DAYS
from .core.engine import Accounts, Meta, build_statement, fmt_money
from .core.foreign import (
    INLAND, country_from_iso, countries_to_text, parse_countries, suggest_from_text,
)
from .core.rules import rules_for
from .core.summary import (
    FILE_PREFIX, Summary, SummaryRow, in_period, period_key, render_csv, row_from_statement,
)
from .core.wizard import (
    Pending, apply_answer, meals_to_text, next_step, parse_km, parse_lodging, parse_meals, qualifies, qualifies_span,
    to_trip,
)

_LOGGER = logging.getLogger(__name__)


def _render_summary(summary: Summary, path: Path, kind: str) -> Path:
    """Läuft im Executor: schreibt die Übersicht als PDF oder CSV (Excel-freundlich mit BOM)."""
    if kind == "pdf":
        from .core.pdf import render_summary_pdf

        return render_summary_pdf(summary, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_csv(summary), encoding="utf-8-sig", newline="")
    return path


def _render(statement, path: Path) -> Path:
    """Läuft im Executor (reportlab wird erst hier importiert)."""
    from .core.pdf import render_pdf

    return render_pdf(statement, path)


def _render_proof(path: Path, **kwargs) -> Path:
    """Läuft im Executor: schreibt den Nachweis zur Dreimonatsfrist."""
    from .core.pdf import render_proof_pdf

    return render_proof_pdf(path, **kwargs)


class ReisekostenManager:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self.data: dict[str, Any] = {"counter": 0, "away_since": None, "pending": {}, "trips": []}
        self._unsubs: list = []
        self._listeners: list = []
        # Eingabepuffer für die Korrektur-Entitäten im Dashboard
        self.ui: dict[str, Any] = {"selected": None, "name": "", "purpose": "", "km": 0.0,
                                   "overnight": False, "meals": "", "frist": "keep"}
        self._arrival_timer = None
        self._reminder_timer = None
        self._import_timer = None
        self._question_timers: dict[str, Any] = {}      # Wartezeit bis zur ersten Frage je offener Reise
        self._asked: dict[str, dict[str, Any]] = {}   # offene Reise -> {"sent": Anzahl Erinnerungen, "last": Zeitpunkt}
        self._geo_suggested: set[str] = set()         # Reisen, deren Ländervorschlag vom Standort-Sensor kommt
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ Konfiguration
    @property
    def cfg(self) -> dict[str, Any]:
        return {**self.entry.data, **self.entry.options}

    @property
    def ask_hotel(self) -> bool:
        """Hotelkosten bei Übernachtungen erfragen? (Einrichtung; Standard: aus)"""
        return bool(self.cfg.get(CONF_ASK_HOTEL, False))

    @property
    def ask_foreign(self) -> bool:
        """Nach dem Land der Reise fragen? (Einrichtung; Standard: aus)"""
        return bool(self.cfg.get(CONF_ASK_FOREIGN, False))

    @property
    def check_frist(self) -> bool:
        """Dreimonatsfrist prüfen? (Einrichtung; Standard: an)"""
        return bool(self.cfg.get(CONF_CHECK_FRIST, True))

    def default_activity(self) -> str | None:
        """Tätigkeit neuer Reisen; None = bei „beides“ per Handyfrage klären."""
        return {"employee": ACTIVITY_EMPLOYEE, "both": None}.get(self.cfg.get(CONF_EMPLOYMENT), ACTIVITY_SELF)

    def rules(self, year: int):
        return rules_for(year, self.entry.options.get(OPT_RULES) or None)

    def _meta(self, p: Pending, number: str) -> Meta:
        c = self.cfg
        acc = c.get(OPT_ACCOUNTS) or {}
        chart = ACCOUNT_TABLE.get(c.get(CONF_CHART) or "custom")
        if chart:                                  # SKR03/SKR04: Konten nach Tätigkeit
            per_diem, km, lodging = chart[p.activity or ACTIVITY_SELF]
        else:
            per_diem, km, lodging = acc.get(ACC_PER_DIEM, "4664"), acc.get(ACC_KM, ""), acc.get(ACC_LODGING, "")
        person_state = self.hass.states.get(c[CONF_PERSON])
        user = (person_state.name if person_state else c[CONF_NAME]).replace(" ", "")
        return Meta(
            company=c.get(CONF_COMPANY, ""), person=c[CONF_NAME],
            street=c.get(CONF_STREET, ""), city=c.get(CONF_CITY, ""),
            trip_name=p.name or "", purpose=p.purpose or "", number=number, user=user,
            status="erstellt",
            note=f"{user}, {dt_util.now():%d.%m.%Y %H:%M}: Abrechnung automatisch erstellt"
            + (f"; mehrere Abwesenheiten am {p.start:%d.%m.%Y} zusammengerechnet "
               f"({p.away_minutes // 60}:{p.away_minutes % 60:02d} Std.)" if p.away_minutes else ""),
            accounts=Accounts(
                per_diem=per_diem, km=km, lodging=lodging,
                contra=acc.get(ACC_CONTRA, ""), payment=acc.get(ACC_PAYMENT, "Bar")),
        )

    # ------------------------------------------------------------------ Start / Stopp
    async def async_start(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self.data.update(stored)
        self._ui_sync()
        person = self.cfg[CONF_PERSON]
        self._unsubs.append(async_track_state_change_event(self.hass, [person], self._on_person))
        self._unsubs.append(self.hass.bus.async_listen("mobile_app_notification_action", self._on_action))
        if self.ask_foreign and self.cfg.get(CONF_GEO_SENSOR):
            self._unsubs.append(async_track_state_change_event(
                self.hass, [self.cfg[CONF_GEO_SENSOR]], self._on_geo))

        state = self.hass.states.get(person)
        if self.data.get("away_since") and state is not None and self._is_home(state):
            self._schedule_arrival(state.last_changed)
        async with self._lock:
            for raw in list(self.data["pending"].values()):
                await self._advance(Pending.from_dict(raw))
        self._reminder_timer = async_call_later(self.hass, REMINDER_CHECK_SECONDS, self._remind_tick)
        if self.check_frist and self.cfg.get(CONF_CALENDARS) and not self.data.get("stays_imported"):
            self._import_timer = async_call_later(self.hass, STAYS_IMPORT_DELAY_SECONDS, self._import_tick)

    async def _import_tick(self, _now=None) -> None:
        self._import_timer = None
        try:
            await self.async_import_stays()
        except Exception as err:  # noqa: BLE001 - beim nächsten Start erneut versuchen
            _LOGGER.warning("Aufenthalte konnten nicht eingelesen werden: %s", err)

    @callback
    def async_stop(self) -> None:
        if self._reminder_timer:
            self._reminder_timer()
            self._reminder_timer = None
        if getattr(self, "_import_timer", None):
            self._import_timer()
            self._import_timer = None
        for cancel in self._question_timers.values():
            cancel()
        self._question_timers.clear()
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._arrival_timer:
            self._arrival_timer()
            self._arrival_timer = None

    async def _save(self) -> None:
        await self._store.async_save(self.data)
        self._ui_sync()
        self._notify_listeners()

    def _notify_listeners(self) -> None:
        for callback_ in list(self._listeners):
            callback_()

    def add_listener(self, callback_):
        """Für Entitäten: wird bei jeder Änderung der Daten aufgerufen. Gibt eine Abmelde-Funktion zurück."""
        self._listeners.append(callback_)
        return lambda: self._listeners.remove(callback_) if callback_ in self._listeners else None

    # ------------------------------------------------------------------ Dashboard: Korrekturfelder
    def ui_numbers(self) -> list[str]:
        return [t["number"] for t in reversed(self.data["trips"])]

    def _ui_sync(self) -> None:
        """Hält die Auswahl gültig; bei Wechsel werden die Felder mit den Werten der Abrechnung gefüllt."""
        numbers = self.ui_numbers()
        if self.ui["selected"] not in numbers:
            self.ui["selected"] = numbers[0] if numbers else None
            self._ui_load()

    def _ui_load(self) -> None:
        trip = next((t for t in self.data["trips"] if t["number"] == self.ui["selected"]), None)
        snap = (trip or {}).get("data")
        if not trip:
            self.ui.update(name="", purpose="", km=0.0, overnight=False, meals="", frist="keep")
        elif not snap:
            self.ui.update(name=trip.get("name") or "", purpose=trip.get("purpose") or "", km=0.0,
                           overnight=False, meals="", frist="keep")
        else:
            p = Pending.from_dict(snap)
            self.ui.update(name=p.name or "", purpose=p.purpose or "", km=float(p.km_car or 0),
                           overnight=bool(p.overnight), meals=meals_to_text(p.meals), frist="keep")

    def ui_select(self, number: str) -> None:
        self.ui["selected"] = number
        self._ui_load()
        self._notify_listeners()

    def ui_set(self, field: str, value: Any) -> None:
        self.ui[field] = value
        self._notify_listeners()

    async def async_apply_ui(self) -> None:
        """Korrekturfelder auf die gewählte Abrechnung anwenden (PDF neu erzeugen)."""
        if not self.ui["selected"]:
            raise ValueError("Keine Abrechnung ausgewählt")
        changes = {"name": self.ui["name"], "purpose": self.ui["purpose"], "km_car": self.ui["km"],
                   "overnight": self.ui["overnight"], "meals": self.ui["meals"] or "-"}
        if self.ui["frist"] in ("apply", "skip"):
            changes["three_month_rule"] = self.ui["frist"]
        await self.async_regenerate(self.ui["selected"], changes)
        self.ui["frist"] = "keep"
        self._notify_listeners()

    async def async_delete_selected(self) -> None:
        if not self.ui["selected"]:
            raise ValueError("Keine Abrechnung ausgewählt")
        await self.async_delete_trip(self.ui["selected"])

    async def async_resend(self) -> None:
        """Offene Fragen erneut aufs Handy schicken."""
        async with self._lock:
            for raw in list(self.data["pending"].values()):
                await self._advance(Pending.from_dict(raw))

    async def async_discard_open(self) -> None:
        """Älteste offene Reise verwerfen (Knopf im Dashboard)."""
        if self.data["pending"]:
            await self.async_discard(next(iter(self.data["pending"])))

    async def async_answer_open(self, text: str) -> bool:
        """Antwort aus dem Dashboard auf die aktuell offene Frage der ältesten offenen Reise."""
        if not self.data["pending"] or not text.strip():
            return False
        pid = next(iter(self.data["pending"]))
        step = next_step(Pending.from_dict(self.data["pending"][pid]), self.rules(2026), self.ask_hotel, self.ask_foreign)
        return bool(step) and await self.async_answer(pid, step, text)

    def signed_link(self, number: str, hours: int = 24 * 7) -> str | None:
        """Befristeter, signierter Link zur PDF (öffnet ohne weitere Anmeldung, läuft nach `hours` ab)."""
        return self._sign(PDF_VIEW_URL.format(number=number), hours)

    def _sign(self, path: str, hours: int) -> str | None:
        try:
            from homeassistant.components.http.auth import async_sign_path

            return async_sign_path(self.hass, path, timedelta(hours=hours), use_content_user=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Link zur PDF konnte nicht signiert werden: %s", err)
            return None

    def absolute_link(self, link: str) -> str:
        """Vollständige Adresse (extern bevorzugt). Die Companion-App hängt an relative Links
        eigene Parameter an und macht damit die Signatur ungültig (401); eine volle Adresse
        öffnet sie im Browser unverändert."""
        try:
            from homeassistant.helpers.network import get_url

            return get_url(self.hass, prefer_external=True) + link
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Keine Adresse für den PDF-Link ermittelt (%s), nutze relativen Link", err)
            return link

    def trip_link(self, trip: dict[str, Any]) -> str | None:
        """Signierter Link zur PDF (24 Stunden gültig, der Sensor erneuert ihn stündlich)."""
        return self.signed_link(trip["number"], hours=24) if trip.get("number") else None

    def summary(self) -> dict[str, Any]:
        """Kennzahlen für die Entitäten (Dashboard)."""
        now = dt_util.now()
        month, year = Decimal(0), Decimal(0)
        year_count = 0
        for t in self.data["trips"]:
            end = datetime.fromisoformat(t["end"])
            if end.year == now.year:
                year += Decimal(t["total"])
                year_count += 1
                if end.month == now.month:
                    month += Decimal(t["total"])
        last = self.data["trips"][-1] if self.data["trips"] else None
        open_trips = []
        for raw in self.data["pending"].values():
            p = Pending.from_dict(raw)
            step = next_step(p, self.rules(p.end.year), self.ask_hotel, self.ask_foreign)
            open_trips.append({"id": p.id, "start": p.start.isoformat(), "end": p.end.isoformat(),
                               "name": p.name, "waiting_for": step or "fertig"})
        return {"month_total": month, "year_total": year, "year_count": year_count, "last": last,
                "open": open_trips, "away_since": self.data.get("away_since")}

    # ------------------------------------------------------------------ Personenerkennung
    def _zone_matches(self, state: State, zone_id: str | None) -> bool:
        if not zone_id:
            return False
        if zone_id == DEFAULT_ZONE:
            return state.state == "home"
        zone = self.hass.states.get(zone_id)
        return zone is not None and state.state == zone.name

    def _base(self, state: State | None) -> str | bool | None:
        """'home' / 'work' = in der Wohn- bzw. Arbeitszone, False = unterwegs, None = unbekannt."""
        if state is None or state.state in ("unknown", "unavailable"):
            return None
        if self._zone_matches(state, self.cfg.get(CONF_ZONE, DEFAULT_ZONE)):
            return "home"
        if self._zone_matches(state, self.cfg.get(CONF_WORK_ZONE)):
            return "work"
        return False

    def _is_home(self, state: State) -> bool | None:
        base = self._base(state)
        return None if base is None else bool(base)

    @callback
    def _on_person(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if new is None:
            return
        base = self._base(new)
        if base is None:
            return
        if base:
            self._schedule_arrival(new.last_changed, base)
        else:
            self._on_leave(new.last_changed, self._base(event.data.get("old_state")) or None)

    def _geo_country(self) -> str | None:
        """Land laut Standort-Sensor (Attribut iso_country_code der Companion-App) oder None."""
        entity = self.cfg.get(CONF_GEO_SENSOR)
        state = self.hass.states.get(entity) if entity else None
        attrs = getattr(state, "attributes", None) or {}
        code = attrs.get("iso_country_code") or attrs.get("country_code")
        return country_from_iso(code, dt_util.now().year)

    def _geo_record(self, when: datetime | None = None) -> None:
        """Merkt das Land des Sensors für den Kalendertag, solange du unterwegs bist: [zuletzt, zuletzt im Ausland]."""
        if not self.data.get("away_since") or not self.ask_foreign:
            return
        name = self._geo_country()
        if not name:
            return
        day = dt_util.as_local(when or dt_util.now()).date().isoformat()
        track = self.data.setdefault("geo_track", {})
        foreign = name if name != INLAND else (track.get(day) or [None, None])[1]
        track[day] = [name, foreign]

    @callback
    def _on_geo(self, event: Event[EventStateChangedData]) -> None:
        new = event.data["new_state"]
        if new is not None:
            self._geo_record(new.last_changed)

    def _cancel_arrival(self) -> None:
        if self._arrival_timer:
            self._arrival_timer()
            self._arrival_timer = None

    def _odometer_entities(self) -> list[str]:
        """Konfigurierte Kilometerzähler-Sensoren (früher ein Sensor als Text, jetzt eine Liste)."""
        value = self.cfg.get(CONF_ODOMETER)
        if not value:
            return []
        return [value] if isinstance(value, str) else [e for e in value if e]

    def _read_odometer(self, entity: str) -> float | None:
        """Kilometerstand (km) eines Sensors, sonst None."""
        state = self.hass.states.get(entity)
        if state is None:
            return None
        try:
            value = float(str(state.state).replace(",", "."))
        except ValueError:
            return None
        unit = str((getattr(state, "attributes", None) or {}).get("unit_of_measurement", "")).lower()
        return value * 1.609344 if unit in ("mi", "mile", "miles") else value

    def _odometers(self) -> dict[str, float]:
        """Aktuelle Kilometerstände aller konfigurierten Fahrzeuge {Sensor: km}; nicht lesbare fehlen."""
        out = {}
        for entity in self._odometer_entities():
            value = self._read_odometer(entity)
            if value is not None:
                out[entity] = value
        return out

    def _odo_dict(self, raw: Any) -> dict[str, float]:
        """Gespeicherte Zählerstände; ein einzelner Wert aus älteren Versionen gehört zum ersten Sensor."""
        if isinstance(raw, dict):
            return {k: float(v) for k, v in raw.items() if v is not None}
        if isinstance(raw, (int, float)):
            entities = self._odometer_entities()
            return {entities[0] if entities else "": float(raw)}
        return {}

    def _vehicle_name(self, entity: str) -> str:
        state = self.hass.states.get(entity)
        return str(getattr(state, "name", None) or entity)

    def _on_leave(self, when: datetime, origin: str | None = None) -> None:
        self._cancel_arrival()                       # kurz weg und wieder da = gleiche Reise
        if not self.data.get("away_since"):
            self.data["away_since"] = dt_util.as_utc(when).isoformat()
            self.data["away_from"] = origin
            self.data["odo_start"] = self._odometers()
            self.data["geo_track"] = {}
            self._geo_record(when)
            self.hass.async_create_task(self._save())

    def _schedule_arrival(self, when: datetime, at: str | None = None) -> None:
        if not self.data.get("away_since"):
            return
        self._cancel_arrival()

        async def _fire(_now: datetime) -> None:
            self._arrival_timer = None
            await self._finalize(when, at)

        self._arrival_timer = async_call_later(self.hass, ARRIVAL_DEBOUNCE_SECONDS, _fire)

    async def _finalize(self, arrival: datetime, at: str | None = None) -> None:
        async with self._lock:
            raw = self.data.get("away_since")
            if not raw:
                return
            start = dt_util.as_local(dt_util.parse_datetime(raw))
            end = dt_util.as_local(arrival)
            self.data["away_since"] = None
            origin, odo_start = self.data.pop("away_from", None), self.data.pop("odo_start", None)
            rules = self.rules(end.year)
            if self.cfg.get(CONF_WORK_ZONE) and origin and at and origin != at \
                    and not qualifies(start, end, rules):
                _LOGGER.debug("Wohn-Arbeitsstätte %s - %s, keine Dienstreise", start, end)
                await self._save()
                return
            self._record_km_segment(start, odo_start, self._odometers())
            if start.date() == end.date():
                p = await self._merge_same_day(start, end, rules)
            else:
                p = Pending(id=start.strftime("%Y%m%d%H%M"), start=start, end=end,
                            activity=self.default_activity()) \
                    if qualifies(start, end, rules) else None
            if p is None:
                await self._save()
                return
            await self._remember_suggestion(p)
            if (self.cfg.get(CONF_CALENDARS) and self.cfg.get(OPT_CALENDAR_REQUIRED)
                    and p.id not in (self.data.get("suggest") or {})):
                _LOGGER.debug("Kein passender Kalendertermin für %s - %s, keine Rückfrage", p.start, p.end)
                await self._save()
                return
            self._remember_km(p)
            self._remember_country_from_location(p)
            await self._prepare_chains(p)
            delay = self.question_delay
            if delay > 0:                                    # Wartezeit: Auto meldet den Kilometerstand oft verspätet
                self.data["pending"][p.id] = p.to_dict()
                await self._save()
                self._schedule_question(p.id, delay)
            else:
                await self._advance(p)

    @property
    def question_delay(self) -> int:
        """Minuten zwischen Rückkehr und erster Frage (0 = sofort)."""
        try:
            return max(0, int(self.cfg.get(OPT_QUESTION_DELAY, DEFAULT_QUESTION_DELAY_MINUTES) or 0))
        except (TypeError, ValueError):
            return DEFAULT_QUESTION_DELAY_MINUTES

    def _record_km_segment(self, start: datetime, odo_start: Any, odo_end: dict[str, float] | None) -> None:
        """Merkt die Teilstrecke (Zählerstände aller Fahrzeuge bei Abfahrt und Rückkehr) unter dem Starttag."""
        first = self._odo_dict(odo_start)
        if not first:
            return
        segments = self.data.setdefault("km_day", {})
        today = dt_util.now().date()
        for key in [k for k in segments if (today - datetime.fromisoformat(k).date()).days > 60]:
            del segments[key]
        segments.setdefault(start.date().isoformat(), []).append({"s": first, "e": dict(odo_end or {}) or None})

    def _vehicle_km(self, day: str) -> dict[str, float]:
        """Kilometer je Fahrzeug an einem Reisetag: Summe aller Teilstrecken mit steigendem Zählerstand."""
        out: dict[str, float] = {}
        for seg in (self.data.get("km_day") or {}).get(day, []):
            end = self._odo_dict(seg.get("e"))
            for entity, first in self._odo_dict(seg.get("s")).items():
                if entity in end and end[entity] > first:
                    out[entity] = out.get(entity, 0.0) + end[entity] - first
        return out

    @staticmethod
    def _fmt_km(km: float) -> str:
        return f"{km:.1f}".rstrip("0").rstrip(".")

    def _remember_km(self, p: Pending) -> None:
        """Kilometer-Vorschlag: Summe aller Fahrzeuge und Teilstrecken des Reisetages; bei mehreren bewegten
        Fahrzeugen zusätzlich die Werte je Fahrzeug für die Auswahl am Handy."""
        per = self._vehicle_km(p.start.date().isoformat())
        suggestion = self.data.setdefault("suggest", {}).setdefault(p.id, {})
        total = sum(per.values())
        if total > 0:
            suggestion["km"] = self._fmt_km(total)
        if len(per) >= 2:
            suggestion["km_vehicles"] = {entity: round(km, 1) for entity, km in per.items()}
        else:
            suggestion.pop("km_vehicles", None)
        if not suggestion:
            self.data["suggest"].pop(p.id, None)

    def _schedule_question(self, pid: str, minutes: int) -> None:
        self._cancel_question(pid)

        async def _fire(_now: datetime) -> None:
            self._question_timers.pop(pid, None)
            async with self._lock:
                await self._first_question(pid)

        self._question_timers[pid] = async_call_later(self.hass, minutes * 60, _fire)

    def _cancel_question(self, pid: str) -> None:
        cancel = self._question_timers.pop(pid, None)
        if cancel:
            cancel()

    async def _first_question(self, pid: str) -> None:
        """Nach der Wartezeit: Zählerstand erneut lesen (Auto meldet oft verspätet) und die erste Frage stellen."""
        raw = self.data["pending"].get(pid)
        if raw is None or pid in self._asked:
            return
        p = Pending.from_dict(raw)
        day = p.start.date().isoformat()
        segments = (self.data.get("km_day") or {}).get(day)
        if segments and not self.data.get("away_since"):      # unterwegs gelesene Werte würden neue Fahrten enthalten
            last = segments[-1]
            first = self._odo_dict(last.get("s"))
            end = self._odo_dict(last.get("e"))
            for entity, value in self._odometers().items():
                if entity in first and value > first[entity] and value > end.get(entity, first[entity]):
                    end[entity] = value
            last["e"] = end or None
            self._remember_km(p)
        await self._advance(p)

    async def _merge_same_day(self, start: datetime, end: datetime, rules) -> Pending | None:
        """Mehrere Abwesenheiten am selben Kalendertag werden zusammengerechnet."""
        days: dict[str, list] = self.data.setdefault("days", {})
        today = dt_util.now().date()
        for key in [k for k in days if (today - datetime.fromisoformat(k).date()).days > 3]:
            del days[key]
        key = start.date().isoformat()
        segments = days.setdefault(key, [])
        segments.append([start.isoformat(), end.isoformat()])
        parsed = [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in segments]
        total = sum((b - a for a, b in parsed), timedelta(0))

        def same_day(s: str, e: str) -> bool:
            return s[:10] == key and e[:10] == key

        if any(same_day(t["start"], t["end"]) for t in self.data["trips"]):
            _LOGGER.debug("Am %s gibt es schon eine Abrechnung, weitere Abwesenheit bringt nichts", key)
            return None
        for raw in self.data["pending"].values():
            if same_day(raw["start"], raw["end"]):             # offene Reise desselben Tages erweitern
                p0 = Pending.from_dict(raw)
                p0.end = max(p0.end, end)
                p0.away_minutes = int(total.total_seconds() // 60)
                self._remember_km(p0)
                if p0.id in self._question_timers:            # erste Frage kommt nach der Wartezeit
                    self.data["pending"][p0.id] = p0.to_dict()
                    await self._save()
                else:
                    await self._advance(p0)
                return None
        if not qualifies_span(total, rules):
            return None
        first = min(a for a, _ in parsed)
        return Pending(id=first.strftime("%Y%m%d%H%M"), start=first, end=end, activity=self.default_activity(),
                       away_minutes=int(total.total_seconds() // 60) if len(parsed) > 1 else None)

    # ------------------------------------------------------------------ Rückfragen
    async def _advance(self, p: Pending) -> None:
        """Speichert den Stand und stellt die nächste Frage bzw. schließt die Abrechnung ab."""
        step = next_step(p, self.rules(p.end.year), self.ask_hotel, self.ask_foreign)
        self.data["pending"][p.id] = p.to_dict()
        await self._save()
        if step is None:
            await self._complete(p)
        else:
            await self._ask(p, step)

    def _question(self, p: Pending, step: str) -> tuple[str, str, bool]:
        hours = (p.away_minutes * 60 if p.away_minutes else (p.end - p.start).total_seconds()) / 3600
        header = f"Unterwegs {p.start:%d.%m. %H:%M} - {p.end:%d.%m. %H:%M} ({hours:.1f} Std.)"
        if p.away_minutes:
            header = f"Mehrere Abwesenheiten am {p.start:%d.%m.} zusammengerechnet: {hours:.1f} Std."
        if step == "activity":
            return "Reisekosten: Tätigkeit", f"{header}\nWar das eine selbstständige oder eine angestellte Reise?", False
        if step == "name":
            return "Reisekosten: Reise", f"{header}\nWohin ging die Reise? (z. B. Kunde Musterstadt)", True
        if step == "country":
            return ("Reisekosten: Land",
                    f"{header}\nIn welchem Land war die Reise? Bei mehreren Ländern mit Datum, z. B. "
                    "03.05 Deutschland, 04.05 Schweiz, 08.05 Österreich. Städte mit eigenem Satz (z. B. New York) "
                    "werden erkannt. Im Inland: „Inland“ tippen.", True)
        if step == "frist":
            parts = []
            for c in p.chains:
                parts.append(f"{c['label']}: seit {date.fromisoformat(c['start']):%d.%m.%Y} an {len(c['days'])} Tagen "
                             f"dort, Frist am {date.fromisoformat(c['deadline']):%d.%m.%Y} abgelaufen, "
                             f"{len(c['over'])} Tag(e) dieser Reise danach.")
            first = min(date.fromisoformat(d) for c in p.chains for d in c["over"])
            return ("Reisekosten: Dreimonatsfrist",
                    f"{header}\n" + "\n".join(parts) + "\nWar das durchgehend dieselbe Tätigkeitsstätte? Bei „Ja“ gibt es "
                    f"ab {first:%d.%m.%Y} keine Verpflegungspauschale für diesen Ort (Nachweis liegt der Abrechnung bei). "
                    "Bei „Nein“ wird nicht gekürzt und bei der nächsten Abrechnung dieser Kette frage ich wieder.", False)
        if step == "purpose":
            return "Reisekosten: Zweck", "Zweck der Reise? (z. B. Präsenzunterricht)", True
        if step == "km":
            return "Reisekosten: Kilometer", "Gefahrene Kilometer mit dem Pkw (gesamt)? Bei keinen: „Keine“ tippen.", True
        if step == "overnight":
            return "Reisekosten: Übernachtung", "Gab es eine Übernachtung auswärts?", False
        if step == "lodging":
            return ("Reisekosten: Hotelkosten",
                    "Übernachtungskosten laut Rechnung, gesamt und brutto, ohne Frühstück und Verpflegung? "
                    "Betrag und gern Hotel oder Rechnungsnummer, z. B. 189,90 Hotel Mercure, RE 4711. "
                    "Ohne Hotelrechnung: „Keine“ tippen.", True)
        return ("Reisekosten: Mahlzeiten",
                "Gestellte Mahlzeiten? Beispiel: 08.01 FA, 09.01 M (F=Frühstück, M=Mittag, A=Abend). Wurden keine gestellt: „Keine“ tippen.",
                True)

    def _reminder_delay(self, sent: int) -> timedelta | None:
        """Abstand bis zur nächsten Erinnerung; None = keine weitere Erinnerung."""
        c = self.cfg
        short = float(c.get(OPT_REMINDER_HOURS, DEFAULT_REMINDER_HOURS) or 0)
        if short <= 0:
            return None
        if sent < int(c.get(OPT_REMINDER_COUNT, DEFAULT_REMINDER_COUNT) or 0):
            return timedelta(hours=short)
        later = float(c.get(OPT_REMINDER_LATER_HOURS, DEFAULT_REMINDER_LATER_HOURS) or 0)
        return timedelta(hours=later) if later > 0 else None

    async def _remind_tick(self, _now=None) -> None:
        """Stellt unbeantwortete Fragen erneut (3-mal kurz hintereinander, danach seltener)."""
        self._reminder_timer = async_call_later(self.hass, REMINDER_CHECK_SECONDS, self._remind_tick)
        now = dt_util.now()
        await self._auto_year_export(now)
        async with self._lock:
            for pid in list(self._asked):
                raw = self.data["pending"].get(pid)
                if raw is None:
                    del self._asked[pid]
                    continue
                info = self._asked[pid]
                delay = self._reminder_delay(info["sent"])
                if delay is None or now - info["last"] < delay:
                    continue
                p = Pending.from_dict(raw)
                step = next_step(p, self.rules(p.end.year), self.ask_hotel, self.ask_foreign)
                if step is not None:
                    await self._ask(p, step, reminder=True)

    async def _auto_year_export(self, now: datetime) -> None:
        """Im Januar einmalig die Jahresübersicht des Vorjahres erstellen (Steuererklärung); abschaltbar."""
        if now.month != 1 or self.data.get("auto_export_year") == now.year:
            return
        if not self.cfg.get(OPT_AUTO_YEAR_EXPORT, True):
            return
        self.data["auto_export_year"] = now.year          # zuerst merken: bei Fehlern keine Dauerschleife
        await self._save()
        try:
            if self._summary(now.year - 1, None).rows:      # ohne Reisen im Vorjahr gibt es nichts zu erstellen
                await self.async_export(now.year - 1, None)
        except Exception:  # noqa: BLE001 - darf die Erinnerungen nicht blockieren
            _LOGGER.exception("Automatische Jahresübersicht fehlgeschlagen")

    async def _ask(self, p: Pending, step: str, error: str | None = None, reminder: bool = False) -> None:
        title, message, text_input = self._question(p, step)
        if reminder:
            info = self._asked.setdefault(p.id, {"sent": 0})
            info["sent"] += 1
            info["last"] = dt_util.now()
            title = f"Erinnerung: {title}"
            message = f"Noch offen seit {p.end:%d.%m. %H:%M} (Erinnerung {info['sent']}).\n{message}"
        else:
            self._asked[p.id] = {"sent": 0, "last": dt_util.now()}
        if error:
            message = f"{error}\n{message}"
        if text_input:
            actions = [{"action": f"{ACTION_PREFIX}{p.id}|{step}|reply", "title": "Antworten",
                        "behavior": "textInput", "textInputButtonTitle": "Senden"}]
            suggestion = (self.data.get("suggest") or {}).get(p.id, {}).get(step)
            if suggestion:
                message += (f"\nVorschlag vom Kilometerzähler: {suggestion} km" if step == "km"
                            else f"\nVorschlag vom Standort: {suggestion}" if step == "country"
                            and p.id in self._geo_suggested else f"\nVorschlag aus dem Kalender: {suggestion}")
                actions.append({"action": f"{ACTION_PREFIX}{p.id}|{step}|accept",
                                "title": f"Übernehmen: {suggestion}"[:40]})
            vehicles = (self.data.get("suggest") or {}).get(p.id, {}).get("km_vehicles") if step == "km" else None
            two_cars = False
            if vehicles and suggestion:
                lines = "".join(f"\n• {self._vehicle_name(e)}: {self._fmt_km(km)} km" for e, km in vehicles.items())
                message = message.replace(f"\nVorschlag vom Kilometerzähler: {suggestion} km",
                                          f"\nMehrere Fahrzeuge sind gefahren, zusammen {suggestion} km:{lines}")
                two_cars = len(vehicles) == 2
            if two_cars:                                  # Android zeigt höchstens drei Knöpfe: Alle / Fahrzeug 1 / 2
                actions = [{"action": f"{ACTION_PREFIX}{p.id}|{step}|accept", "title": f"Alle: {suggestion} km"[:40]}]
                for i, (entity, km) in enumerate(vehicles.items()):
                    actions.append({"action": f"{ACTION_PREFIX}{p.id}|{step}|veh:{i}",
                                    "title": f"Nur {self._vehicle_name(entity)}: {self._fmt_km(km)} km"[:40]})
            elif step == "name":
                actions.append({"action": f"{ACTION_PREFIX}{p.id}|{step}|discard", "title": "Keine Dienstreise"})
            elif step in ("km", "lodging", "meals"):
                actions.append({"action": f"{ACTION_PREFIX}{p.id}|{step}|none", "title": "Keine"})
            elif step == "country":
                actions.append({"action": f"{ACTION_PREFIX}{p.id}|{step}|none", "title": "Inland"})
        elif step == "activity":
            actions = [{"action": f"{ACTION_PREFIX}{p.id}|{step}|self", "title": "Selbstständig"},
                       {"action": f"{ACTION_PREFIX}{p.id}|{step}|employee", "title": "Angestellt"},
                       {"action": f"{ACTION_PREFIX}{p.id}|{step}|discard", "title": "Keine Dienstreise"}]
        else:
            actions = [{"action": f"{ACTION_PREFIX}{p.id}|{step}|yes", "title": "Ja"},
                       {"action": f"{ACTION_PREFIX}{p.id}|{step}|no", "title": "Nein"}]
        await self._notify(title, message, {"tag": f"rk_{p.id}", "sticky": True,
                                            "persistent": True, "actions": actions})

    async def _notify(self, title: str, message: str, data: dict | None = None) -> None:
        service = self.cfg.get(CONF_NOTIFY)
        try:
            if not service:
                raise ValueError("kein Notify-Dienst eingestellt")
            await self.hass.services.async_call(
                "notify", service, {"title": title, "message": message, "data": data or {}},
                blocking=True)
        except Exception as err:  # noqa: BLE001 - Rückfall auf Benachrichtigung in HA
            _LOGGER.warning("Mobile Benachrichtigung fehlgeschlagen (%s)", err)
            await self.hass.services.async_call(
                "persistent_notification", "create",
                {"title": title, "message": message,
                 "notification_id": (data or {}).get("tag", "reisekosten")})

    async def _on_action(self, event: Event) -> None:
        action = str(event.data.get("action", ""))
        if not action.startswith(ACTION_PREFIX):
            return
        try:
            pid, step, value = action[len(ACTION_PREFIX):].split("|", 2)
        except ValueError:
            return
        if value == "discard":
            await self.async_discard(pid)
            return
        if value == "none":
            text = "-"
        elif value == "accept":
            text = (self.data.get("suggest") or {}).get(pid, {}).get(step, "")
        elif value.startswith("veh:"):              # ein Fahrzeug aus der Auswahl bei mehreren Zählern
            vehicles = list(((self.data.get("suggest") or {}).get(pid, {}).get("km_vehicles") or {}).values())
            try:
                text = self._fmt_km(float(vehicles[int(value[4:])]))
            except (ValueError, IndexError):
                return
        else:
            text = event.data.get("reply_text", "") if value == "reply" else value
        await self.async_answer(pid, step, text)

    async def async_answer(self, pid: str, step: str, text: str) -> bool:
        async with self._lock:
            raw = self.data["pending"].get(pid)
            if raw is None:
                _LOGGER.debug("Antwort für unbekannte Reise %s", pid)
                return False
            p = Pending.from_dict(raw)
            if next_step(p, self.rules(p.end.year), self.ask_hotel, self.ask_foreign) != step:
                _LOGGER.debug("Veraltete Antwort für Schritt %s ignoriert", step)
                return False
            try:
                apply_answer(p, step, text)
            except ValueError as err:
                await self._ask(p, step, error=str(err))
                return False
            if step == "frist":
                self._remember_chain_decision(p)
            await self._advance(p)
            return True

    async def async_discard(self, pid: str) -> bool:
        """Offene Reise verwerfen („keine Dienstreise“)."""
        async with self._lock:
            raw = self.data["pending"].pop(pid, None)
            if raw is None:
                return False
            p = Pending.from_dict(raw)
            (self.data.get("suggest") or {}).pop(pid, None)
            (self.data.get("days") or {})[p.start.date().isoformat()] = []
            await self._save()
        await self._notify("Reisekosten", f"Reise vom {p.start:%d.%m.%Y} verworfen – keine Abrechnung.",
                           {"tag": f"rk_{pid}"})
        return True

    # ------------------------------------------------------------------ Abrechnung
    async def async_add_trip(self, p: Pending) -> None:
        """Manuell angelegte Reise (Service reisekosten.add_trip); fehlende Felder werden erfragt."""
        async with self._lock:
            await self._remember_suggestion(p)
            await self._prepare_chains(p)
            await self._advance(p)

    async def _remember_suggestion(self, p: Pending) -> None:
        """Sucht in den gewählten Kalendern nach einem Termin zur Reise (Vorschlag für Ziel/Zweck)."""
        calendars = self.cfg.get(CONF_CALENDARS) or []
        need_suggestion = not (p.name is not None and p.purpose is not None and p.countries is not None)
        need_stays = self.check_frist and p.stays is None
        if not calendars or not (need_suggestion or need_stays):
            return
        try:
            resp = await self.hass.services.async_call(
                "calendar", "get_events",
                {"entity_id": list(calendars), "start_date_time": p.start.isoformat(),
                 "end_date_time": p.end.isoformat()},
                blocking=True, return_response=True)
        except Exception as err:  # noqa: BLE001 - Kalender ist nur eine Hilfe
            _LOGGER.warning("Kalender konnte nicht gelesen werden: %s", err)
            return
        events = [ev for cal in (resp or {}).values() for ev in (cal or {}).get("events", [])]
        if need_stays:
            p.stays = stay_days(events, p.start, p.end, self._own_address_keys())
        if not need_suggestion:
            return
        suggestion = pick_event(events, p.start, p.end)
        if suggestion:
            country = self._country_from_events(events, p)
            if country and not (self.data.get("suggest") or {}).get(p.id, {}).get("country"):
                suggestion["country"] = country
            self.data.setdefault("suggest", {}).setdefault(p.id, {}).update(suggestion)

    async def async_import_stays(self, months: int = STAYS_LOOKBACK_MONTHS) -> dict[str, Any]:
        """Liest die Orte der Kalendertermine rückwirkend ein, damit Dreimonatsfrist-Ketten schon vor dem Update zählen."""
        calendars = list(self.cfg.get(CONF_CALENDARS) or [])
        if not self.check_frist or not calendars:
            raise ValueError("Kalenderimport braucht mindestens einen gewählten Kalender und die aktivierte Option "
                             "„Dreimonatsfrist prüfen“.")
        today = dt_util.now().date()
        tz = dt_util.now().tzinfo
        first = add_months(today, -max(1, min(int(months), 36)))
        own = self._own_address_keys()
        history: dict[str, dict[str, str]] = {}
        day = first
        while day < today:                                       # in Blöcken, damit die Antworten klein bleiben
            last = min(day + timedelta(days=89), today - timedelta(days=1))
            start = datetime(day.year, day.month, day.day, tzinfo=tz)
            end = datetime(last.year, last.month, last.day, 23, 59, 59, tzinfo=tz)
            resp = await self.hass.services.async_call(
                "calendar", "get_events",
                {"entity_id": calendars, "start_date_time": start.isoformat(), "end_date_time": end.isoformat()},
                blocking=True, return_response=True)
            events = [ev for cal in (resp or {}).values() for ev in (cal or {}).get("events", [])]
            for iso, entries in stay_days(events, start, end, own).items():
                history.setdefault(iso, {}).update(entries)
            day = last + timedelta(days=1)
        async with self._lock:
            self.data["stays_history"] = history
            self.data["stays_imported"] = today.isoformat()
            await self._save()
        running = [c for c in find_chains(self._known_stays()) if (today - c.last).days <= GAP_DAYS]
        if running:
            lines = "\n".join(
                f"• {c.label}: seit {c.start:%d.%m.%Y}, Fristende {c.deadline:%d.%m.%Y}"
                f"{' (abgelaufen)' if c.deadline < today else ''}" for c in running)
            text = (f"Aufenthalte der letzten {months} Monate eingelesen. Laufende Ketten:\n{lines}\n"
                    "Bereits erstellte Abrechnungen bleiben unverändert; eine Abrechnung nach Fristende "
                    "kannst du über „Abrechnung neu erzeugen“ mit dem Feld Dreimonatsfrist prüfen.")
        else:
            text = f"Aufenthalte der letzten {months} Monate eingelesen. Keine laufende Dreimonatsfrist-Kette."
        await self._notify("Reisekosten: Dreimonatsfrist", text, {"tag": "rk_frist_import"})
        return {"days": len(history), "chains": len(running)}

    async def _chains_from_history(self, p: Pending) -> None:
        """Ältere Abrechnungen ohne gespeicherte Ketten: Aufenthalte der Reise aus dem Kalender lesen und mit dem
        Kalenderimport und den übrigen Reisen zu Ketten verbinden."""
        if not p.stays:
            calendars = list(self.cfg.get(CONF_CALENDARS) or [])
            p.stays = {}
            if calendars:
                resp = await self.hass.services.async_call(
                    "calendar", "get_events",
                    {"entity_id": calendars, "start_date_time": p.start.isoformat(),
                     "end_date_time": p.end.isoformat()},
                    blocking=True, return_response=True)
                events = [ev for cal in (resp or {}).values() for ev in (cal or {}).get("events", [])]
                p.stays = stay_days(events, p.start, p.end, self._own_address_keys())
        stays = self._known_stays()
        for d, e in p.stays.items():
            stays.setdefault(d, {}).update(e)
        p.chains = [c for c in chains_for_trip(stays, p.start.date(), p.end.date()) if c["over"]]

    def _own_address_keys(self) -> set[str]:
        """Die eigene Firmenadresse gilt nie als auswärtige Tätigkeitsstätte."""
        c = self.cfg
        key = address_key(", ".join(x for x in (c.get(CONF_STREET), c.get(CONF_CITY)) if x))
        return {key} if key else set()

    def _known_stays(self) -> dict[str, dict[str, str]]:
        """Aufenthalte aller bisherigen Abrechnungen {ISO-Tag: {Adress-Schlüssel: Adresse}}."""
        stays: dict[str, dict[str, str]] = {d: dict(e) for d, e in (self.data.get("stays_history") or {}).items()}
        for t in self.data["trips"]:
            for day, entries in ((t.get("data") or {}).get("stays") or {}).items():
                stays.setdefault(day, {}).update(entries)
        return stays

    async def _prepare_chains(self, p: Pending) -> None:
        """Dreimonatsfrist: Ketten der Reise bestimmen; bekannte Ja-Entscheidung übernehmen, sonst später fragen."""
        if not self.check_frist or not p.stays:
            return
        stays = self._known_stays()
        for day, entries in p.stays.items():
            stays.setdefault(day, {}).update(entries)
        infos = chains_for_trip(stays, p.start.date(), p.end.date())
        p.chains = [c for c in infos if c["over"]]
        if p.chains and all(c["id"] in (self.data.get("chain_yes") or []) for c in p.chains):
            p.frist = True
        await self._warn_chains([c for c in infos if not c["over"]], p)

    async def _warn_chains(self, infos: list[dict], p: Pending) -> None:
        """Hinweis aufs Handy, wenn eine Kette auf die drei Monate zuläuft (nur einmal je Kette, nicht auf der Abrechnung)."""
        warned = self.data.setdefault("chain_warned", [])
        for c in infos:
            start, deadline = date.fromisoformat(c["start"]), date.fromisoformat(c["deadline"])
            if c["id"] in warned or add_months(start, WARN_MONTHS) > p.end.date() or deadline < p.end.date():
                continue
            warned.append(c["id"])
            await self._notify(
                "Reisekosten: Dreimonatsfrist",
                f"Seit {start:%d.%m.%Y} warst du regelmäßig hier: {c['label']}. Die Dreimonatsfrist endet am "
                f"{deadline:%d.%m.%Y}. Läuft die Kette weiter, gibt es danach für diese Adresse keine "
                "Verpflegungspauschale mehr; bei der ersten Abrechnung danach frage ich dich.",
                {"tag": f"rk_frist_{len(warned)}"})

    def _remember_chain_decision(self, p: Pending) -> None:
        """„Ja“ gilt für die ganze Kette (spätere Reisen werden ohne Frage gekürzt), „Nein“ fragt jedes Mal wieder."""
        yes = self.data.setdefault("chain_yes", [])
        for c in p.chains:
            if p.frist and c["id"] not in yes:
                yes.append(c["id"])
            elif not p.frist and c["id"] in yes:
                yes.remove(c["id"])

    def _country_from_events(self, events: list[dict], p: Pending) -> str | None:
        """Ausland-Vorschlag aus Ort/Titel der Kalendertermine (nur wenn ein Land erkannt wird)."""
        if not self.ask_foreign:
            return None
        for ev in events:
            for text in (ev.get("location"), ev.get("summary")):
                found = suggest_from_text(text, p.end.year)
                if found:
                    return found
        return None

    def _remember_country_from_location(self, p: Pending) -> None:
        """Ländervorschlag aus den Standorten, die der Sensor unterwegs gemeldet hat (je Tag das letzte Land)."""
        track = self.data.pop("geo_track", None) or {}
        if not self.ask_foreign or not self.cfg.get(CONF_GEO_SENSOR) or not track:
            return
        days, day, per_day = [], p.start.date(), []
        while day <= p.end.date():
            days.append(day)
            day += timedelta(days=1)
        known = {d: track.get(d.isoformat()) for d in days}
        first = next((v for v in known.values() if v), None)
        current = first[0] if first else INLAND
        for d in days:
            v = known[d]
            if v:
                # Heimreisetag zählt nach dem letzten Aufenthaltsort im Ausland (Abreisetag-Regel)
                current = v[1] if d == days[-1] and v[1] else v[0]
                if d == days[-1] and not v[1] and per_day and per_day[-1] != INLAND:
                    current = per_day[-1]
            per_day.append(current)
        entries, last = [], None
        for d, name in zip(days, per_day):
            if name != last:
                entries.append([d.isoformat(), name, "*", ""])
                last = name
        if all(e[1] == INLAND for e in entries):
            return
        text = entries[0][1] if len(entries) == 1 else countries_to_text(entries)
        self.data.setdefault("suggest", {}).setdefault(p.id, {})["country"] = text
        self._geo_suggested.add(p.id)

    def _output(self) -> Path:
        """Zielordner der PDFs (Standard: <config>/reisekosten; absolute Pfade bleiben absolut)."""
        custom = str(self.entry.options.get(OPT_OUTPUT_DIR) or "").strip()
        return Path(self.hass.config.path(custom)) if custom else Path(self.hass.config.path(*OUTPUT_SUBDIR))

    async def _onedrive(self, filename: str, data: bytes | None = None, delete: bool = False,
                        content_type: str = "application/pdf") -> str | None:
        """Datei im App-Ordner der HA-OneDrive-Integration ablegen oder löschen. None = ok, sonst Fehlertext."""
        try:
            from homeassistant.helpers.aiohttp_client import async_get_clientsession
            from homeassistant.helpers.config_entry_oauth2_flow import (
                OAuth2Session, async_get_config_entry_implementation)

            entries = self.hass.config_entries.async_entries("onedrive")
            if not entries:
                return "Die OneDrive-Integration ist in Home Assistant nicht eingerichtet."
            entry = entries[0]
            session = OAuth2Session(self.hass, entry, await async_get_config_entry_implementation(self.hass, entry))
            await session.async_ensure_token_valid()
            url = (f"https://graph.microsoft.com/v1.0/me/drive/special/approot:/"
                   f"{ONEDRIVE_FOLDER}/{filename}:" + ("" if delete else "/content"))
            headers = {"Authorization": f"Bearer {session.token['access_token']}"}
            web = async_get_clientsession(self.hass)
            if delete:
                resp = await web.delete(url, headers=headers)
                ok = (200, 204, 404)
            else:
                resp = await web.put(url, data=data, headers={**headers, "Content-Type": content_type})
                ok = (200, 201)
            if resp.status not in ok:
                return f"OneDrive antwortete mit Status {resp.status}."
            return None
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("OneDrive-Zugriff fehlgeschlagen: %s", err)
            return f"OneDrive-Zugriff fehlgeschlagen ({err})."

    async def _upload_onedrive(self, path: Path) -> str | None:
        data = await self.hass.async_add_executor_job(path.read_bytes)
        return await self._onedrive(path.name, data=data)

    async def _create_pdf(self, p: Pending, number: str, filename: str):
        """Rechnet, schreibt die PDF und lädt sie ggf. nach OneDrive. -> (statement, path, link, extra)."""
        statement = build_statement(to_trip(p), self._meta(p, number), self.rules(p.end.year))
        path = self._output() / filename
        await self.hass.async_add_executor_job(_render, statement, path)
        extra = ""
        if self.entry.options.get(OPT_UPLOAD_ONEDRIVE):
            err = await self._upload_onedrive(path)
            extra = (f"\nOneDrive: Apps/…/{ONEDRIVE_FOLDER}" if err is None else f"\n{err}")
        return statement, path, self.signed_link(number), extra

    async def _create_proof(self, p: Pending, number: str) -> tuple[Path | None, str]:
        """Nachweis zur Dreimonatsfrist neben der Abrechnung. Ohne Kürzung wird ein früherer Nachweis entfernt."""
        path = self._output() / f"Nachweis_Dreimonatsfrist_{number}.pdf"
        upload = bool(self.entry.options.get(OPT_UPLOAD_ONEDRIVE))
        if not (p.frist and p.chains):
            if await self.hass.async_add_executor_job(path.is_file):
                await self.hass.async_add_executor_job(lambda: path.unlink(missing_ok=True))
                if upload:
                    await self._onedrive(path.name, delete=True)
            return None, ""
        meta = self._meta(p, number)
        await self.hass.async_add_executor_job(partial(
            _render_proof, path, company=meta.company, person=meta.person, number=number,
            trip_start=p.start.date(), trip_end=p.end.date(), chains=p.chains,
            confirmed=f"Entscheidung: {meta.user}, {dt_util.now():%d.%m.%Y %H:%M}: Keine Verpflegungspauschale "
                      "nach Ablauf der Frist bestätigt."))
        extra = ""
        if upload:
            err = await self._upload_onedrive(path)
            extra = f"\n{err}" if err else ""
        return path, extra

    async def _announce(self, p: Pending, number: str, statement, path: Path, link: str | None,
                        extra: str, title: str = "Reisekostenabrechnung", proof: Path | None = None) -> None:
        total = fmt_money(Decimal(statement.total))
        if link:
            full = self.absolute_link(link)
            data: dict[str, Any] = {"tag": f"rk_{p.id}", "url": full, "clickAction": full}
            note = ""
            if proof:
                note = " Mit Nachweis zur Dreimonatsfrist."
                proof_link = self._sign(PROOF_VIEW_URL.format(number=number), 24 * 7)
                if proof_link:
                    data["actions"] = [{"action": "URI", "title": "Nachweis Dreimonatsfrist",
                                        "uri": self.absolute_link(proof_link)}]
            await self._notify(f"{title} {number}", f"{p.name}: {total}. Zum Öffnen tippen.{note}{extra}", data)
        else:   # Signatur nicht möglich: Pfad anzeigen
            note = f"\nNachweis Dreimonatsfrist: {proof}" if proof else ""
            await self._notify(f"{title} {number}", f"{p.name}: {total}. Gespeichert unter {path}{note}{extra}",
                               {"tag": f"rk_{p.id}"})

    async def _complete(self, p: Pending) -> None:
        self.data["counter"] += 1
        number = f"{p.end.year}{self.data['counter']:03d}"
        filename = f"Reisekostenabrechnung_{number}_{p.start:%Y-%m-%d}.pdf"
        try:
            statement, path, link, extra = await self._create_pdf(p, number, filename)
        except Exception:  # noqa: BLE001
            self.data["counter"] -= 1
            _LOGGER.exception("PDF konnte nicht erzeugt werden")
            await self._notify("Reisekosten: Fehler",
                               f"Die PDF konnte nicht nach {self._output()} geschrieben werden. "
                               "Details stehen im HA-Log.")
            return
        proof, proof_extra = None, ""
        try:
            proof, proof_extra = await self._create_proof(p, number)
        except Exception:  # noqa: BLE001 - die Abrechnung selbst ist fertig
            _LOGGER.exception("Nachweis zur Dreimonatsfrist konnte nicht erzeugt werden")
            proof_extra = "\nDer Nachweis zur Dreimonatsfrist konnte nicht erzeugt werden (siehe HA-Log)."
        self.data["pending"].pop(p.id, None)
        (self.data.get("suggest") or {}).pop(p.id, None)
        self.data["trips"].append({
            "number": number, "file": filename, "path": str(path), "start": p.start.isoformat(),
            "end": p.end.isoformat(), "name": p.name, "purpose": p.purpose,
            "total": str(statement.total), "data": p.to_dict(), "proof": proof.name if proof else None,
        })
        await self._save()
        await self._announce(p, number, statement, path, link, extra + proof_extra, proof=proof)
        _LOGGER.info("Reisekostenabrechnung %s erstellt: %s", number, path)

    # ------------------------------------------------------------------ Übersicht (Monat / Jahr)
    def _summary(self, year: int, month: int | None) -> Summary:
        """Zeilen für alle Abrechnungen, die im Zeitraum enden. Die ausgestellte Summe bleibt maßgeblich."""
        cfg = self.cfg
        rows: list[SummaryRow] = []
        for t in sorted(self.data["trips"], key=lambda x: x["start"]):
            start, end = datetime.fromisoformat(t["start"]), datetime.fromisoformat(t["end"])
            if not in_period(end, year, month):
                continue
            total = Decimal(t["total"])
            row = None
            if t.get("data"):
                try:
                    p = Pending.from_dict(t["data"])
                    st = build_statement(to_trip(p), self._meta(p, t["number"]), self.rules(p.end.year))
                    row = row_from_statement(t["number"], st, total)
                except Exception:  # noqa: BLE001 - die Übersicht soll an einer Reise nicht scheitern
                    _LOGGER.debug("Aufschlüsselung für %s nicht möglich", t["number"], exc_info=True)
            rows.append(row or SummaryRow(number=t["number"], start=start, end=end, name=t.get("name") or "",
                                          purpose=t.get("purpose") or "", total=total))
        return Summary(year=year, month=month, person=cfg.get(CONF_NAME, ""), company=cfg.get(CONF_COMPANY, ""),
                       rows=rows)

    async def async_export(self, year: int, month: int | None = None,
                           formats: tuple[str, ...] = ("pdf", "csv")) -> dict[str, Any]:
        """Übersicht als PDF und/oder CSV erzeugen, optional nach OneDrive kopieren, Link aufs Handy schicken."""
        if month is not None and not 1 <= month <= 12:
            raise ValueError("Der Monat muss zwischen 1 und 12 liegen")
        async with self._lock:
            summary = self._summary(year, month)
        if not summary.rows:
            await self._notify("Reisekosten: Übersicht", f"Für {summary.label} gibt es keine Abrechnungen.",
                               {"tag": "rk_export"})
            return {"count": 0, "total": "0.00", "files": []}
        base = f"{FILE_PREFIX}{period_key(year, month)}"
        out = self._output()
        files: dict[str, Path] = {}
        for kind in formats:
            path = out / f"{base}.{kind}"
            await self.hass.async_add_executor_job(_render_summary, summary, path, kind)
            files[kind] = path
        errors = []
        if self.entry.options.get(OPT_UPLOAD_ONEDRIVE):
            for kind, path in files.items():
                data = await self.hass.async_add_executor_job(path.read_bytes)
                err = await self._onedrive(path.name, data=data,
                                           content_type="application/pdf" if kind == "pdf" else "text/csv")
                if err:
                    errors.append(err)
        extra = "\n" + "\n".join(errors) if errors else (
            f"\nOneDrive: Apps/…/{ONEDRIVE_FOLDER}" if self.entry.options.get(OPT_UPLOAD_ONEDRIVE) else "")
        message = (f"{len(summary.rows)} Reisen, Summe {fmt_money(summary.total)}."
                   + ("" if len(files) == 1 else " Zum Öffnen tippen.") + extra)
        data: dict[str, Any] = {"tag": "rk_export"}
        links = {k: self._sign(EXPORT_VIEW_URL.format(filename=p.name), 24 * 7) for k, p in files.items()}
        if any(links.values()):
            first = next(k for k in files if links[k])
            full = self.absolute_link(links[first])
            data.update({"url": full, "clickAction": full})
            more = [{"action": "URI", "title": k.upper(), "uri": self.absolute_link(v)}
                    for k, v in links.items() if v and k != first]
            if more:
                data["actions"] = more
        else:
            message += f"\nGespeichert unter {out}"
        await self._notify(f"Reisekosten: Übersicht {summary.label}", message, data)
        return {"count": len(summary.rows), "total": str(summary.total), "files": [p.name for p in files.values()]}

    async def async_export_last_month(self) -> None:
        first = dt_util.now().replace(day=1)
        prev = first - timedelta(days=1)
        await self.async_export(prev.year, prev.month)

    async def async_export_this_year(self) -> None:
        await self.async_export(dt_util.now().year, None)

    async def async_export_last_year(self) -> None:
        await self.async_export(dt_util.now().year - 1, None)

    async def async_import_stays_button(self) -> None:
        """Knopf: Kalender der letzten 12 Monate einlesen; Fehler kommen als Nachricht statt als Fehlermeldung."""
        try:
            await self.async_import_stays()
        except Exception as err:  # noqa: BLE001 - dem Nutzer verständlich melden
            _LOGGER.warning("Aufenthalte konnten nicht eingelesen werden: %s", err)
            await self._notify("Reisekosten: Dreimonatsfrist", f"Aufenthalte konnten nicht eingelesen werden: {err}",
                               {"tag": "rk_frist_import"})

    # ------------------------------------------------------------------ Korrigieren / Löschen
    def list_trips(self) -> list[dict[str, Any]]:
        return [{k: t.get(k) for k in ("number", "start", "end", "name", "purpose", "total")}
                for t in self.data["trips"]]

    def _find_trip(self, number: str) -> dict[str, Any]:
        for t in self.data["trips"]:
            if t["number"] == str(number):
                return t
        raise ValueError(f"Abrechnung {number} nicht gefunden")

    async def async_delete_trip(self, number: str) -> None:
        """Abrechnung löschen (Eintrag, PDF, OneDrive-Kopie); der Zähler wird angepasst."""
        async with self._lock:
            trip = self._find_trip(number)
            path = Path(trip.get("path") or self._output() / trip["file"])
            proof_path = path.parent / trip["proof"] if trip.get("proof") else None
            self.data["trips"].remove(trip)
            nums = [int(t["number"][4:]) for t in self.data["trips"] if t["number"][4:].isdigit()]
            self.data["counter"] = max(nums, default=0)
            (self.data.get("days") or {}).pop(trip["start"][:10], None)
            await self._save()
        await self.hass.async_add_executor_job(lambda: path.unlink(missing_ok=True))
        extra = ""
        if self.entry.options.get(OPT_UPLOAD_ONEDRIVE):
            err = await self._onedrive(path.name, delete=True)
            extra = "" if err is None else f"\n{err}"
        if proof_path:
            await self.hass.async_add_executor_job(lambda: proof_path.unlink(missing_ok=True))
            if self.entry.options.get(OPT_UPLOAD_ONEDRIVE):
                await self._onedrive(proof_path.name, delete=True)
        await self._notify("Reisekosten", f"Abrechnung {number} gelöscht.{extra}")

    async def async_regenerate(self, number: str, changes: dict[str, Any]) -> None:
        """Abrechnung mit gleicher Nummer neu erzeugen, optional mit korrigierten Angaben."""
        async with self._lock:
            trip = self._find_trip(number)
            if not trip.get("data"):
                raise ValueError(f"Abrechnung {number} stammt aus einer älteren Version und lässt sich nicht "
                                 "neu erzeugen. Bitte löschen und neu anlegen.")
            p = Pending.from_dict(trip["data"])
            if changes.get("name"):
                p.name = changes["name"]
            if changes.get("purpose"):
                p.purpose = changes["purpose"]
            if "km_car" in changes and self.rules(p.end.year).km_enabled:
                p.km_car = parse_km(str(changes["km_car"]))
            if "overnight" in changes:
                p.overnight = bool(changes["overnight"])
            if "lodging" in changes:
                p.lodging, p.lodging_note = parse_lodging(str(changes["lodging"]))
            if "countries" in changes:
                p.countries = parse_countries(str(changes["countries"]), p.start, p.end, p.end.year)
            if "meals" in changes:
                p.meals = parse_meals(changes["meals"], p.start, p.end)
            if changes.get("three_month_rule"):
                if not p.chains and self.check_frist:
                    await self._chains_from_history(p)
                if not p.chains:
                    raise ValueError(f"Abrechnung {number} liegt in keiner Dreimonatsfrist-Kette")
                p.frist = changes["three_month_rule"] == "apply"
                self._remember_chain_decision(p)
            statement, path, link, extra = await self._create_pdf(p, trip["number"], trip["file"])
            proof, proof_extra = await self._create_proof(p, trip["number"])
            trip.update({"path": str(path), "name": p.name, "purpose": p.purpose,
                         "total": str(statement.total), "data": p.to_dict(), "proof": proof.name if proof else None})
            await self._save()
        await self._announce(p, trip["number"], statement, path, link, extra + proof_extra, title="Neu erzeugt:",
                             proof=proof)
