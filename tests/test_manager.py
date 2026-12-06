"""Ablauf-Test des Managers gegen eine Nachbildung von Home Assistant (kein echtes HA nötig)."""
import asyncio
import sys
import tempfile
from decimal import Decimal
import types
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BERLIN = ZoneInfo("Europe/Berlin")


def _install_stub():
    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__dict__.update(attrs)
        sys.modules[name] = m
        return m

    class State:
        def __init__(self, entity_id, state, last_changed, name=None):
            self.entity_id, self.state, self.last_changed = entity_id, state, last_changed
            self.name = name or entity_id

    class Event:
        def __init__(self, data):
            self.data = data

        def __class_getitem__(cls, item):
            return cls

    class Store:
        saved = None

        def __init__(self, hass, version, key):
            pass

        async def async_load(self):
            return None

        async def async_save(self, data):
            import copy
            Store.saved = copy.deepcopy(data)

    timers = []

    def async_call_later(hass, delay, action):
        timers.append((delay, action))
        return lambda: timers.remove((delay, action)) if (delay, action) in timers else None

    def async_track_state_change_event(hass, ids, cb):
        hass.person_cb = cb
        return lambda: None

    def as_local(d):
        return d.astimezone(BERLIN) if d.tzinfo else d.replace(tzinfo=BERLIN)

    dt_mod = mod("homeassistant.util.dt", as_local=as_local,
                 as_utc=lambda d: d.astimezone(timezone.utc),
                 parse_datetime=datetime.fromisoformat,
                 now=lambda: datetime(2026, 3, 2, 19, 0, tzinfo=BERLIN))
    mod("homeassistant")
    mod("homeassistant.util", dt=dt_mod)
    mod("homeassistant.config_entries", ConfigEntry=object)
    mod("homeassistant.core", Event=Event, EventStateChangedData=dict, HomeAssistant=object,
        State=State, ServiceCall=object, SupportsResponse=types.SimpleNamespace(ONLY='only'), callback=lambda f: f)
    mod("homeassistant.components")
    mod("homeassistant.components.http")
    mod("homeassistant.components.http.auth",
        async_sign_path=lambda hass, path, expiration, **kw: f"{path}?authSig=test&h={int(expiration.total_seconds() // 3600)}")
    mod("homeassistant.helpers")
    mod("homeassistant.helpers.event", async_call_later=async_call_later,
        async_track_state_change_event=async_track_state_change_event)
    mod("homeassistant.helpers.storage", Store=Store)
    try:
        import voluptuous  # noqa: F401
    except ImportError:
        mod("voluptuous", Schema=lambda x: x, Required=lambda k, **kw: k, Optional=lambda k, **kw: k,
            Coerce=lambda t: t, In=lambda x: x, All=lambda *a: a[0], Range=lambda **kw: None,
            Invalid=ValueError)
    cv = mod("homeassistant.helpers.config_validation", datetime=lambda v: v, string=str, boolean=bool)
    sys.modules["homeassistant.helpers"].config_validation = cv
    return State, Event, Store, timers


State, Event, Store, TIMERS = _install_stub()
sys.path.insert(0, str(ROOT))
from custom_components.reisekosten import manager as mgr  # noqa: E402


class FakeHass:
    def __init__(self, tmp):
        self.tmp = tmp
        self.states = types.SimpleNamespace(get=self._get)
        self._states = {}
        self.calls = []
        self.person_cb = None
        self.calendar_response = {}
        self.bus = types.SimpleNamespace(async_listen=lambda *_: (lambda: None))
        self.config = types.SimpleNamespace(path=lambda *p: str(Path(tmp, *p)))
        self.services = types.SimpleNamespace(async_call=self._call)

    def _get(self, entity_id):
        return self._states.get(entity_id)

    async def _call(self, domain, service, data, blocking=False, return_response=False):
        self.calls.append((domain, service, data))
        if (domain, service) == ("calendar", "get_events"):
            return self.calendar_response

    async def async_add_executor_job(self, fn, *args):
        return fn(*args)

    def async_create_task(self, coro):
        return asyncio.ensure_future(coro)


class Entry:
    data = {"person": "person.max", "zone": "zone.home", "notify_service": "mobile_app_s25",
            "person_name": "Max Mustermann", "company": "Musterfirma GmbH", "street": "Musterstraße 1",
            "city": "12345 Musterstadt"}
    options = {}


def utc(d, h, mi=0, mo=3):
    return datetime(2026, mo, d, h, mi, tzinfo=BERLIN).astimezone(timezone.utc)


class ManagerFlow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        mgr.dt_util.now = lambda: datetime(2026, 3, 2, 19, 0, tzinfo=BERLIN)     # nicht von anderen Tests übernehmen
        mgr.DEFAULT_QUESTION_DELAY_MINUTES = 0                                   # Wartezeit nur in eigenen Tests
        self.tmp = tempfile.mkdtemp()
        self.hass = FakeHass(self.tmp)
        self.hass._states["person.max"] = State("person.max", "home", utc(1, 0), "Max")
        self.m = mgr.ReisekostenManager(self.hass, Entry())
        await self.m.async_start()
        TIMERS.clear()

    def person(self, state, when):
        old = self.hass._states.get("person.max")
        st = State("person.max", state, when, "Max")
        self.hass._states["person.max"] = st
        self.m._on_person(Event({"new_state": st, "old_state": old}))

    def last_notify(self):
        return [c for c in self.hass.calls if c[0] == "notify"][-1][2]

    async def answer(self, step, text):
        pid = next(iter(self.m.data["pending"]))
        return await self.m.async_answer(pid, step, text)

    async def test_full_trip(self):
        self.person("not_home", utc(2, 7, 0))
        self.assertEqual(self.m.data["away_since"], utc(2, 7, 0).isoformat())
        self.person("home", utc(2, 18, 30))
        self.assertEqual(len(TIMERS), 1)               # Ankunft wird entprellt
        await TIMERS[0][1](None)
        self.assertEqual(self.m.data["away_since"], None)

        note = self.last_notify()
        self.assertIn("Wohin ging die Reise", note["message"])
        self.assertEqual(note["data"]["actions"][0]["behavior"], "textInput")

        self.assertTrue(await self.answer("name", "Kunde Musterstadt"))
        self.assertTrue(await self.answer("purpose", "Präsenzunterricht"))
        self.assertFalse(await self.answer("km", "viel"))            # Fehler: neu fragen
        self.assertIn("Zahl", self.last_notify()["message"])
        self.assertTrue(await self.answer("km", "123,5"))
        self.assertFalse(await self.answer("name", "zu spät"))       # veraltete Antwort
        self.assertTrue(await self.answer("meals", "-"))

        self.assertEqual(self.m.data["pending"], {})
        trip = self.m.data["trips"][0]
        self.assertEqual(trip["total"], str(14 + 37.05))
        pdf = Path(self.tmp, "reisekosten", trip["file"])
        self.assertTrue(pdf.exists() and pdf.stat().st_size > 1000)
        done = self.last_notify()
        self.assertIn("51,05 EUR", done["message"])
        self.assertEqual(done["data"]["url"], f"/api/reisekosten/pdf/{trip['number']}?authSig=test&h=168")
        self.assertNotIn("/local/", str(done))               # nie über den öffentlichen www-Ordner

    async def test_default_folder_is_not_public(self):
        self.assertEqual(self.m._output(), Path(self.tmp, "reisekosten"))
        self.assertNotIn("www", self.m._output().parts)

    async def test_custom_folder_is_used_and_link_is_signed(self):
        target = tempfile.mkdtemp()
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"output_dir": target})
        self.assertEqual(self.m._output(), Path(target))
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(2, 18, 30))
        await TIMERS[0][1](None)
        for step, text in (("name", "A"), ("purpose", "B"), ("km", "-"), ("meals", "-")):
            await self.answer(step, text)
        trip = self.m.data["trips"][0]
        self.assertTrue(Path(target, trip["file"]).exists())
        self.assertIn("authSig", self.last_notify()["data"]["url"])

    async def test_link_falls_back_to_path_when_signing_fails(self):
        def broken(*a, **k):
            raise RuntimeError("keine Signatur")
        sys.modules["homeassistant.components.http.auth"].async_sign_path, saved = broken, \
            sys.modules["homeassistant.components.http.auth"].async_sign_path
        try:
            self.assertIsNone(self.m.signed_link("2026001"))
        finally:
            sys.modules["homeassistant.components.http.auth"].async_sign_path = saved

    async def test_onedrive_failure_is_reported_but_pdf_is_kept(self):
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"upload_onedrive": True})
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(2, 18, 30))
        await TIMERS[0][1](None)
        for step, text in (("name", "A"), ("purpose", "B"), ("km", "-"), ("meals", "-")):
            await self.answer(step, text)
        trip = self.m.data["trips"][0]
        self.assertTrue(Path(self.tmp, "reisekosten", trip["file"]).exists())
        self.assertIn("OneDrive", self.last_notify()["message"])

    async def test_calendar_suggestion_can_be_accepted(self):
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"calendars": ["calendar.work"]})
        self.hass.calendar_response = {"calendar.work": {"events": [
            {"start": "2026-03-02T08:00:00+01:00", "end": "2026-03-02T16:00:00+01:00",
             "summary": "Schulung ABC", "location": "Musterstadt"},
            {"start": "2026-03-02T09:00:00+01:00", "end": "2026-03-02T09:30:00+01:00", "summary": "Telefonat"}]}}
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(2, 18, 30))
        await TIMERS[0][1](None)
        note = self.last_notify()
        self.assertIn("Vorschlag aus dem Kalender: Musterstadt", note["message"])
        pid = next(iter(self.m.data["pending"]))
        self.assertEqual(note["data"]["actions"][1]["action"], f"RK_{pid}|name|accept")
        await self.m._on_action(Event({"action": f"RK_{pid}|name|accept"}))
        self.assertIn("Vorschlag aus dem Kalender: Schulung ABC", self.last_notify()["message"])
        await self.m._on_action(Event({"action": f"RK_{pid}|purpose|accept"}))
        self.assertEqual(self.m.data["pending"][pid]["name"], "Musterstadt")
        self.assertEqual(self.m.data["pending"][pid]["purpose"], "Schulung ABC")

    async def test_calendar_failure_is_harmless(self):
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"calendars": ["calendar.work"]})
        async def broken(domain, service, data, blocking=False, return_response=False):
            if domain == "calendar":
                raise RuntimeError("Kalender weg")
            self.hass.calls.append((domain, service, data))
        self.hass.services.async_call = broken
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(2, 18, 30))
        await TIMERS[0][1](None)
        self.assertIn("Wohin ging die Reise", self.last_notify()["message"])

    async def go(self, a, b, d=2):
        self.person("not_home", utc(d, *a))
        self.person("home", utc(d, *b))
        await TIMERS[-1][1](None)
        TIMERS.clear()

    async def finish(self, km="-"):
        for step, text in (("name", "A"), ("purpose", "B"), ("km", km), ("meals", "-")):
            await self.answer(step, text)

    def notes(self):
        return [c for c in self.hass.calls if c[0] == "notify"]

    async def test_discard_button(self):
        await self.go((7, 0), (18, 30))
        note = self.last_notify()
        pid = next(iter(self.m.data["pending"]))
        self.assertEqual(note["data"]["actions"][-1]["action"], f"RK_{pid}|name|discard")
        await self.m._on_action(Event({"action": f"RK_{pid}|name|discard"}))
        self.assertEqual(self.m.data["pending"], {})
        self.assertIn("verworfen", self.last_notify()["message"])
        self.assertEqual(self.m.data["trips"], [])

    async def test_calendar_required_skips_trips_without_event(self):
        self.m.entry = types.SimpleNamespace(
            data=Entry.data, options={"calendars": ["calendar.work"], "calendar_required": True})
        await self.go((7, 0), (18, 30))
        self.assertEqual(self.notes(), [])
        self.assertEqual(self.m.data["pending"], {})
        self.hass.calendar_response = {"calendar.work": {"events": [
            {"start": "2026-03-03T08:00:00+01:00", "end": "2026-03-03T16:00:00+01:00", "summary": "Kunde"}]}}
        await self.go((7, 0), (18, 30), d=3)
        self.assertIn("Wohin ging die Reise", self.last_notify()["message"])

    async def test_two_absences_on_one_day_are_added_up(self):
        await self.go((7, 0), (11, 0))                    # 4 Std. allein: keine Pauschale
        self.assertEqual(self.notes(), [])
        await self.go((14, 0), (19, 0))                   # zusammen 9 Std.
        self.assertIn("zusammengerechnet: 9.0 Std.", self.last_notify()["message"])
        pid = next(iter(self.m.data["pending"]))
        self.assertTrue(pid.endswith("0700"))
        await self.finish()
        trip = self.m.data["trips"][0]
        self.assertEqual(float(trip["total"]), 14.0)
        await self.go((20, 0), (21, 30))                  # später am Tag: schon abgerechnet
        self.assertEqual(len(self.m.data["trips"]), 1)
        self.assertEqual(self.m.data["pending"], {})

    async def test_second_absence_extends_open_trip(self):
        await self.go((7, 0), (16, 30))                   # 9,5 Std., Fragen offen
        pid = next(iter(self.m.data["pending"]))
        await self.go((18, 0), (19, 0))
        self.assertEqual(list(self.m.data["pending"]), [pid])
        self.assertEqual(self.m.data["pending"][pid]["away_minutes"], 10 * 60 + 30)

    async def test_delete_trip_frees_number_and_file(self):
        await self.go((7, 0), (18, 30))
        await self.finish("10")
        first = self.m.data["trips"][0]
        await self.go((7, 0), (18, 30), d=3)
        await self.finish("10")
        self.assertEqual(self.m.data["counter"], 2)
        await self.m.async_delete_trip(first["number"])               # mittendrin: Zähler bleibt
        self.assertEqual(self.m.data["counter"], 2)
        self.assertFalse(Path(first["path"]).exists())
        await self.m.async_delete_trip(self.m.data["trips"][0]["number"])
        self.assertEqual((self.m.data["counter"], self.m.data["trips"]), (0, []))
        with self.assertRaises(ValueError):
            await self.m.async_delete_trip("2026999")

    async def test_regenerate_with_corrections(self):
        await self.go((7, 0), (18, 30))
        await self.finish("100")
        trip = self.m.data["trips"][0]
        self.assertEqual(float(trip["total"]), 44.0)
        await self.m.async_regenerate(trip["number"], {"km_car": 0, "purpose": "Neu"})
        trip = self.m.data["trips"][0]
        self.assertEqual((float(trip["total"]), trip["purpose"], len(self.m.data["trips"])), (14.0, "Neu", 1))
        self.assertTrue(Path(trip["path"]).exists())
        self.assertIn("Neu erzeugt", self.last_notify()["title"])
        trip.pop("data")
        with self.assertRaises(ValueError):
            await self.m.async_regenerate(trip["number"], {})

    async def test_none_button_on_meals_and_km(self):
        await self.go((7, 0), (18, 30))
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        self.assertEqual(self.m.data["pending"] and self.last_notify()["data"]["actions"][-1]["title"], "Keine")
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|km|none"}))
        self.assertEqual(self.last_notify()["data"]["actions"][-1]["action"], f"RK_{pid}|meals|none")
        await self.m._on_action(Event({"action": f"RK_{pid}|meals|none"}))
        self.assertEqual(len(self.m.data["trips"]), 1)

    def cfg(self, **options):
        self.m.entry = types.SimpleNamespace(data=Entry.data, options=options)

    async def test_both_asks_activity_first_and_uses_chart_accounts(self):
        self.cfg(employment="both", chart="skr04")
        await self.go((7, 0), (18, 30))
        note = self.last_notify()
        titles = [a["title"] for a in note["data"]["actions"]]
        self.assertEqual(titles, ["Selbstständig", "Angestellt", "Keine Dienstreise"])
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|activity|employee"}))
        self.assertIn("Wohin ging die Reise", self.last_notify()["message"])
        p = mgr.Pending.from_dict(self.m.data["pending"][pid])
        acc = self.m._meta(p, "2026001").accounts
        self.assertEqual((p.activity, acc.per_diem, acc.km), ("employee", "6664", "6663"))
        p.activity = "self"
        self.assertEqual(self.m._meta(p, "1").accounts.per_diem, "6674")

    async def test_single_activity_is_not_asked(self):
        self.cfg(employment="employee", chart="skr03")
        await self.go((7, 0), (18, 30))
        self.assertIn("Wohin ging die Reise", self.last_notify()["message"])
        self.assertEqual(self.m.default_activity(), "employee")
        self.cfg()
        self.assertEqual(self.m.default_activity(), "self")

    async def test_custom_chart_uses_own_accounts(self):
        self.cfg(chart="custom", accounts={"account_per_diem": "1234", "account_km": "5678"})
        p = mgr.Pending.from_dict({"id": "x", "start": utc(2, 7).isoformat(), "end": utc(2, 18).isoformat()})
        acc = self.m._meta(p, "1").accounts
        self.assertEqual((acc.per_diem, acc.km), ("1234", "5678"))

    async def test_commute_with_work_zone_is_no_trip(self):
        self.hass._states["zone.work"] = State("zone.work", "0", utc(1, 0), "Arbeit")
        self.cfg(work_zone="zone.work")
        self.person("not_home", utc(2, 7, 0))           # Wohnung verlassen
        self.person("Arbeit", utc(2, 7, 30))            # Wohn-Arbeitsstätte
        await TIMERS[-1][1](None)
        TIMERS.clear()
        self.assertEqual(self.m.data["pending"], {})
        self.person("not_home", utc(2, 8, 0))           # Außentermin ab Arbeit ...
        self.person("Arbeit", utc(2, 8, 30))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        self.assertEqual(self.m.data["pending"], {})
        segments = self.m.data.get("days", {}).get("2026-03-02", [])    # nur der Außentermin zählt, nicht der Arbeitsweg
        self.assertEqual(len(segments), 1)

    async def test_trip_from_work_to_home_counts(self):
        self.hass._states["zone.work"] = State("zone.work", "0", utc(1, 0), "Arbeit")
        self.cfg(work_zone="zone.work")
        self.person("Arbeit", utc(2, 6, 0))
        self.person("not_home", utc(2, 8, 0))           # Kunde, mehr als 8 Stunden
        self.person("home", utc(2, 18, 0))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        self.assertEqual(len(self.m.data["pending"]), 1)

    async def test_odometer_suggestion_and_accept(self):
        self.cfg(odometer="sensor.km", rules={"km_enabled": True})
        self.hass._states["sensor.km"] = State("sensor.km", "10000", utc(1, 0), "km")
        self.person("not_home", utc(2, 7, 0))
        self.hass._states["sensor.km"] = State("sensor.km", "10123.46", utc(1, 0), "km")
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        note = self.last_notify()
        self.assertIn("Vorschlag vom Kilometerzähler: 123.5 km", note["message"])
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|km|accept"}))
        self.assertEqual(self.m.data["pending"][pid]["km_car"], "123.5")

    def odo(self, value):
        self.hass._states["sensor.km"] = State("sensor.km", str(value), utc(1, 0), "km")

    async def test_odometer_segments_of_one_day_are_added_up(self):
        self.cfg(odometer="sensor.km", rules={"km_enabled": True})
        self.odo(10000)
        self.person("not_home", utc(2, 7, 0))
        self.odo(10050)
        self.person("home", utc(2, 12, 0))
        await TIMERS[-1][1](None)                      # erste Abwesenheit: 5 Std., noch keine Reise
        TIMERS.clear()
        self.assertEqual(self.m.data["pending"], {})
        self.odo(10060)
        self.person("not_home", utc(2, 14, 0))
        self.odo(10120)
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        self.assertIn("Vorschlag vom Kilometerzähler: 110 km", self.last_notify()["message"])

    def odos(self, **values):
        for name, value in values.items():
            self.hass._states[f"sensor.{name}"] = State(f"sensor.{name}", str(value), utc(1, 0), name.capitalize())

    async def two_vehicle_trip(self, a=(10000, 10100), b=(5000, 5045), *, delay_sensors=("a", "b")):
        self.cfg(odometer=[f"sensor.{n}" for n in delay_sensors], rules={"km_enabled": True})
        self.odos(a=a[0], b=b[0], c=800)
        self.person("not_home", utc(2, 7, 0))
        self.odos(a=a[1], b=b[1], c=800)
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        await self.answer("name", "A")
        await self.answer("purpose", "B")

    async def test_two_vehicles_ask_all_or_one(self):
        await self.two_vehicle_trip()
        note = self.last_notify()
        self.assertIn("zusammen 145 km", note["message"])
        self.assertIn("A: 100 km", note["message"])
        self.assertIn("B: 45 km", note["message"])
        self.assertEqual([a["title"] for a in note["data"]["actions"]], ["Alle: 145 km", "Nur A: 100 km", "Nur B: 45 km"])
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|km|veh:1"}))
        self.assertEqual(self.m.data["pending"][pid]["km_car"], "45")

    async def test_two_vehicles_can_be_added_up(self):
        await self.two_vehicle_trip()
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|km|accept"}))
        self.assertEqual(self.m.data["pending"][pid]["km_car"], "145")

    async def test_only_the_moved_vehicle_counts(self):
        await self.two_vehicle_trip(b=(5000, 5000))
        note = self.last_notify()
        self.assertIn("Vorschlag vom Kilometerzähler: 100 km", note["message"])
        self.assertNotIn("Mehrere Fahrzeuge", note["message"])
        self.assertNotIn("km_vehicles", self.m.data["suggest"][next(iter(self.m.data["pending"]))])

    async def test_three_vehicles_list_all_and_offer_total(self):
        self.cfg(odometer=["sensor.a", "sensor.b", "sensor.c"], rules={"km_enabled": True})
        self.odos(a=10000, b=5000, c=800)
        self.person("not_home", utc(2, 7, 0))
        self.odos(a=10100, b=5045, c=830)
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        note = self.last_notify()
        self.assertIn("zusammen 175 km", note["message"])
        self.assertIn("C: 30 km", note["message"])
        self.assertEqual([a["title"] for a in note["data"]["actions"]], ["Antworten", "Übernehmen: 175", "Keine"])

    async def test_different_vehicles_in_two_segments_of_one_day(self):
        self.cfg(odometer=["sensor.a", "sensor.b"], rules={"km_enabled": True})
        self.odos(a=10000, b=5000)
        self.person("not_home", utc(2, 7, 0))
        self.odos(a=10050, b=5000)
        self.person("home", utc(2, 12, 0))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        self.person("not_home", utc(2, 14, 0))
        self.odos(a=10050, b=5060)
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        note = self.last_notify()
        self.assertIn("zusammen 110 km", note["message"])
        self.assertIn("A: 50 km", note["message"])
        self.assertIn("B: 60 km", note["message"])

    async def test_old_single_odometer_value_still_works(self):
        self.cfg(odometer="sensor.a", rules={"km_enabled": True})
        self.odos(a=10100)
        self.m.data["away_since"] = utc(2, 7, 0).isoformat()
        self.m.data["odo_start"] = 10000.0                 # so speicherte Version 0.17.3 den Stand
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        self.assertIn("Vorschlag vom Kilometerzähler: 100 km", self.last_notify()["message"])

    async def test_first_question_waits_and_reads_odometer_afterwards(self):
        self.cfg(odometer="sensor.km", rules={"km_enabled": True}, question_delay_minutes=15)
        self.odo(10000)
        self.person("not_home", utc(2, 7, 0))
        self.odo(10000)                                # Auto hat den Stand noch nicht gemeldet
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        asked = len(self.notes())
        self.assertEqual(len(self.m.data["pending"]), 1)
        self.assertEqual(TIMERS[-1][0], 900)           # 15 Minuten Wartezeit
        self.odo(10123.46)                             # inzwischen gemeldet
        await TIMERS[-1][1](None)
        TIMERS.clear()
        self.assertEqual(len(self.notes()), asked + 1)  # jetzt kommt die erste Frage
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        self.assertIn("Vorschlag vom Kilometerzähler: 123.5 km", self.last_notify()["message"])

    async def test_no_odometer_reading_while_away_again(self):
        self.cfg(odometer="sensor.km", rules={"km_enabled": True}, question_delay_minutes=15)
        self.odo(10000)
        self.person("not_home", utc(2, 7, 0))
        self.odo(10100)
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        wait = TIMERS[-1]
        self.person("not_home", utc(2, 18, 40))        # noch einmal weg: Stand enthält die neue Fahrt
        self.odo(10180)
        await wait[1](None)
        await self.answer("name", "A")
        await self.answer("purpose", "B")
        self.assertIn("Vorschlag vom Kilometerzähler: 100 km", self.last_notify()["message"])

    async def test_zero_delay_asks_immediately(self):
        self.cfg(question_delay_minutes=0)
        await self.go((7, 0), (18, 30))
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Reise")

    async def test_odometer_missing_gives_no_suggestion(self):
        self.cfg(odometer="sensor.km", rules={"km_enabled": True})
        await self.go((7, 0), (18, 30))
        self.assertNotIn("Kilometerzähler", self.last_notify()["message"])

    async def test_dashboard_correction_fields(self):
        await self.go((7, 0), (18, 30))
        await self.finish("100")
        number = self.m.data["trips"][0]["number"]
        self.assertEqual((self.m.ui["selected"], self.m.ui["name"], self.m.ui["purpose"], self.m.ui["km"]),
                         (number, "A", "B", 100.0))
        self.m.ui_set("km", 0.0)
        self.m.ui_set("purpose", "Neu")
        await self.m.async_apply_ui()
        trip = self.m.data["trips"][0]
        self.assertEqual((float(trip["total"]), trip["purpose"]), (14.0, "Neu"))
        await self.m.async_delete_selected()
        self.assertEqual((self.m.data["trips"], self.m.ui["selected"]), ([], None))
        with self.assertRaises(ValueError):
            await self.m.async_apply_ui()

    async def test_dashboard_answer_and_resend(self):
        await self.go((7, 0), (18, 30))
        self.assertFalse(await self.m.async_answer_open("  "))
        before = len(self.notes())
        await self.m.async_resend()
        self.assertEqual(len(self.notes()), before + 1)
        self.assertTrue(await self.m.async_answer_open("Bensheim"))
        raw = next(iter(self.m.data["pending"].values()))
        self.assertEqual(raw["name"], "Bensheim")
        await self.m.async_discard_open()
        self.assertEqual(self.m.data["pending"], {})

    async def test_summary_for_dashboard_entities(self):
        calls = []
        remove = self.m.add_listener(lambda: calls.append(1))
        s = self.m.summary()
        self.assertEqual((float(s["month_total"]), s["last"], s["open"], s["away_since"]), (0.0, None, [], None))
        self.person("not_home", utc(2, 7, 0))
        self.assertTrue(self.m.summary()["away_since"])
        self.person("home", utc(2, 18, 30))
        await TIMERS[-1][1](None)
        s = self.m.summary()
        self.assertEqual([o["waiting_for"] for o in s["open"]], ["name"])
        self.assertTrue(calls)
        await self.finish("10")
        s = self.m.summary()
        self.assertEqual((float(s["month_total"]), float(s["year_total"]), s["year_count"], s["open"]),
                         (17.0, 17.0, 1, []))
        self.assertEqual(s["last"]["number"], "2026001")
        self.assertEqual(self.m.trip_link(s["last"]), f"/api/reisekosten/pdf/{s['last']['number']}?authSig=test&h=24")
        remove()
        n = len(calls)
        await self.m._save()
        self.assertEqual(len(calls), n)

    async def test_short_trip_is_ignored(self):
        self.person("not_home", utc(2, 8, 0))
        self.person("home", utc(2, 10, 0))
        await TIMERS[0][1](None)
        self.assertEqual(self.m.data["pending"], {})
        self.assertEqual([c for c in self.hass.calls if c[0] == "notify"], [])

    async def test_leaving_again_cancels_arrival(self):
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(2, 12, 0))
        self.assertEqual(len(TIMERS), 1)
        self.person("not_home", utc(2, 12, 1))                       # Tür nur kurz geöffnet
        self.assertEqual(len(TIMERS), 0)
        self.assertEqual(self.m.data["away_since"], utc(2, 7, 0).isoformat())

    async def test_unknown_state_is_ignored(self):
        self.person("unavailable", utc(2, 7, 0))
        self.assertIsNone(self.m.data["away_since"])

    async def test_multi_day_trip_with_overnight_answers(self):
        self.person("not_home", utc(7, 7, 55, mo=1))
        self.person("home", utc(17, 13, 42, mo=1))
        await TIMERS[0][1](None)
        for step, text in (("name", "Kunde Musterstadt"), ("purpose", "Schulung"), ("km", "-"), ("meals", "-")):
            self.assertTrue(await self.answer(step, text), step)
        self.assertEqual(self.m.data["trips"][0]["total"], "280.00")

    async def test_notify_failure_falls_back_to_persistent_notification(self):
        async def broken(domain, service, data, blocking=False, return_response=False):
            if domain == "notify":
                raise RuntimeError("kein Handy")
            self.hass.calls.append((domain, service, data))
        self.hass.services.async_call = broken
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(2, 18, 0))
        await TIMERS[0][1](None)
        self.assertEqual(self.hass.calls[-1][:2], ("persistent_notification", "create"))

    async def _tick_at(self, when):
        mgr.dt_util.now = lambda: when
        await self.m._remind_tick()

    def reminders(self):
        return [c[2] for c in self.notes() if c[2]["title"].startswith("Erinnerung")]

    async def test_reminders_three_short_then_daily_until_answered(self):
        await self.go((7, 0), (18, 30))
        t0 = datetime(2026, 3, 2, 19, 0, tzinfo=BERLIN)            # Zeitpunkt der Frage
        self.m._asked[next(iter(self.m.data["pending"]))]["last"] = t0
        await self._tick_at(t0 + timedelta(hours=2, minutes=55))
        self.assertEqual(self.reminders(), [])                      # noch zu früh
        times = [t0 + timedelta(hours=3), t0 + timedelta(hours=6), t0 + timedelta(hours=9)]
        for n, when in enumerate(times, 1):
            await self._tick_at(when)
            self.assertEqual(len(self.reminders()), n)
        await self._tick_at(times[-1] + timedelta(hours=23, minutes=55))
        self.assertEqual(len(self.reminders()), 3)                  # danach erst nach 24 Stunden
        await self._tick_at(times[-1] + timedelta(hours=24))
        self.assertEqual(len(self.reminders()), 4)
        last = self.reminders()[-1]
        self.assertIn("Wohin ging die Reise", last["message"])
        self.assertEqual(last["data"]["tag"], f"rk_{next(iter(self.m.data['pending']))}")

    async def test_reminders_stop_after_answer_and_can_be_disabled(self):
        await self.go((7, 0), (18, 30))
        pid = next(iter(self.m.data["pending"]))
        t0 = datetime(2026, 3, 2, 19, 0, tzinfo=BERLIN)
        self.m._asked[pid]["last"] = t0
        await self.answer("name", "A")                              # neue Frage startet den Zeitraum neu
        self.assertEqual(self.m._asked[pid]["sent"], 0)
        await self._tick_at(t0 + timedelta(hours=1))
        self.assertEqual(self.reminders(), [])
        await self.finish()
        await self._tick_at(t0 + timedelta(days=3))
        self.assertEqual(self.reminders(), [])
        self.assertEqual(self.m._asked, {})
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"reminder_hours": 0})
        await self.go((7, 0), (18, 30), d=3)
        await self._tick_at(datetime(2026, 3, 10, 12, 0, tzinfo=BERLIN))
        self.assertEqual(self.reminders(), [])


    async def _two_trips(self):
        await self.go((7, 0), (18, 30))
        await self.finish("100")                       # 14 + 100 km x 0,30 = 44,00
        await self.go((7, 0), (18, 30), d=3)
        await self.finish("-")                         # 14,00

    async def test_export_month_writes_pdf_and_csv_and_notifies(self):
        await self._two_trips()
        result = await self.m.async_export(2026, 3)
        self.assertEqual((result["count"], result["total"]), (2, "58.00"))
        self.assertEqual(result["files"], ["Reisekostenuebersicht_2026-03.pdf", "Reisekostenuebersicht_2026-03.csv"])
        out = Path(self.tmp, "reisekosten")
        self.assertTrue((out / result["files"][0]).read_bytes().startswith(b"%PDF"))
        raw = (out / result["files"][1]).read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))                      # BOM: Excel erkennt UTF-8
        text = raw.decode("utf-8-sig")
        self.assertIn("2026001;02.03.2026 07:00;02.03.2026 18:30;A;B;1;14,00;100;30,00;0,00;44,00", text)
        self.assertIn("Summe;;;;;;28,00;100;30,00;0,00;58,00;", text)
        note = self.last_notify()
        self.assertEqual(note["title"], "Reisekosten: Übersicht März 2026")
        self.assertIn("2 Reisen, Summe 58,00 EUR", note["message"])
        self.assertIn("/api/reisekosten/export/Reisekostenuebersicht_2026-03.pdf?authSig=test", note["data"]["url"])
        action = note["data"]["actions"][0]
        self.assertEqual((action["action"], action["title"]), ("URI", "CSV"))
        self.assertIn("Reisekostenuebersicht_2026-03.csv", action["uri"])

    async def test_export_year_single_format_and_empty_period(self):
        await self._two_trips()
        result = await self.m.async_export(2026, None, ("csv",))
        self.assertEqual(result["files"], ["Reisekostenuebersicht_2026.csv"])
        self.assertNotIn("actions", self.last_notify()["data"])               # nur eine Datei: kein zweiter Knopf
        empty = await self.m.async_export(2026, 4)
        self.assertEqual((empty["count"], empty["files"]), (0, []))
        self.assertIn("keine Abrechnungen", self.last_notify()["message"])
        self.assertFalse(Path(self.tmp, "reisekosten", "Reisekostenuebersicht_2026-04.pdf").exists())
        with self.assertRaises(ValueError):
            await self.m.async_export(2026, 13)

    async def test_export_uses_the_issued_total_when_rules_changed_later(self):
        await self._two_trips()
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"rules": {"p8": "20"}})
        await self.m.async_export(2026, 3, ("csv",))
        text = Path(self.tmp, "reisekosten", "Reisekostenuebersicht_2026-03.csv").read_text(encoding="utf-8-sig")
        self.assertIn("2026001;02.03.2026 07:00;02.03.2026 18:30;A;B;;;;;;44,00", text)   # keine Aufschlüsselung
        self.assertIn("Summe;;;;;;;;;;58,00;", text)

    async def test_export_buttons_use_previous_month_and_current_year(self):
        await self._two_trips()
        mgr.dt_util.now = lambda: datetime(2026, 4, 2, 9, 0, tzinfo=BERLIN)
        await self.m.async_export_last_month()                               # April -> März
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Übersicht März 2026")
        await self.m.async_export_this_year()
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Übersicht 2026")
        mgr.dt_util.now = lambda: datetime(2027, 1, 2, 9, 0, tzinfo=BERLIN)
        await self.m.async_export_last_month()                               # Januar -> Dezember Vorjahr: leer
        self.assertIn("Dezember 2026", self.last_notify()["message"])

    async def test_last_year_button_and_automatic_january_export(self):
        await self._two_trips()                                              # Reisen im März 2026
        mgr.dt_util.now = lambda: datetime(2027, 1, 3, 9, 0, tzinfo=BERLIN)
        await self.m.async_export_last_year()
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Übersicht 2026")
        before = len(self.notes())
        mgr.dt_util.now = lambda: datetime(2026, 12, 31, 9, 0, tzinfo=BERLIN)
        await self.m._remind_tick()                                          # Dezember: nichts automatisch
        self.assertEqual(len(self.notes()), before)
        mgr.dt_util.now = lambda: datetime(2027, 1, 1, 9, 0, tzinfo=BERLIN)
        await self.m._remind_tick()                                          # 1. Januar: Vorjahr wird erstellt
        self.assertEqual(len(self.notes()), before + 1)
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Übersicht 2026")
        await self.m._remind_tick()                                          # nur einmal pro Jahr
        self.assertEqual(len(self.notes()), before + 1)

    async def test_automatic_january_export_can_be_disabled_and_skips_empty_years(self):
        await self._two_trips()
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"auto_year_export": False})
        mgr.dt_util.now = lambda: datetime(2027, 1, 1, 9, 0, tzinfo=BERLIN)
        before = len(self.notes())
        await self.m._remind_tick()
        self.assertEqual(len(self.notes()), before)
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={})
        mgr.dt_util.now = lambda: datetime(2028, 1, 1, 9, 0, tzinfo=BERLIN)  # 2027 ohne Reisen: keine Meldung
        await self.m._remind_tick()
        self.assertEqual(len(self.notes()), before)


    def enable_hotel(self, on=True):
        self.m.entry = types.SimpleNamespace(data={**Entry.data, "ask_hotel_costs": on}, options={})

    async def two_day_trip(self, overnight="yes"):
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(3, 18, 0))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        for step, text in (("name", "Bochum"), ("purpose", "FSPT"), ("km", "-"), ("overnight", overnight)):
            self.assertTrue(await self.answer(step, text), step)

    async def test_hotel_question_is_off_by_default(self):
        await self.two_day_trip()
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Mahlzeiten")        # direkt weiter, keine Hotelfrage
        await self.answer("meals", "-")
        trip = self.m.data["trips"][0]
        self.assertEqual(Decimal(trip["total"]), Decimal("28"))
        self.assertEqual(trip["data"]["lodging"], "0")

    async def test_hotel_question_adds_amount_to_statement(self):
        self.enable_hotel()
        await self.two_day_trip()
        note = self.last_notify()
        self.assertEqual(note["title"], "Reisekosten: Hotelkosten")
        self.assertEqual(note["data"]["actions"][-1]["title"], "Keine")                   # Schnellantwort ohne Hotelrechnung
        self.assertFalse(await self.answer("lodging", "Hotel Mercure"))                   # Betrag fehlt: Rückfrage mit Fehler
        self.assertIn("Betrag", self.last_notify()["message"])
        self.assertTrue(await self.answer("lodging", "189,90 Hotel Mercure, RE 4711"))
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Mahlzeiten")
        await self.answer("meals", "-")
        trip = self.m.data["trips"][0]
        self.assertEqual(trip["total"], "217.90")                                          # 14 + 14 + 189,90
        self.assertEqual(trip["data"]["lodging_note"], "Hotel Mercure, RE 4711")

    async def test_no_hotel_question_without_overnight_stay_or_when_answered_none(self):
        self.enable_hotel()
        await self.two_day_trip(overnight="no")                                            # über Mitternacht, ohne Übernachtung
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Mahlzeiten")
        await self.answer("meals", "-")
        self.assertEqual(self.m.data["trips"][0]["data"]["lodging"], "0")
        await self.two_day_trip_on(5)
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|lodging|none"}))               # Knopf „Keine“
        self.assertEqual(self.m.data["pending"][pid]["lodging"], "0")

    def enable_foreign(self, on=True):
        self.m.entry = types.SimpleNamespace(data={**Entry.data, "ask_foreign_trips": on}, options={})

    async def test_country_question_is_off_by_default(self):
        await self.two_day_trip()
        self.assertNotEqual(self.last_notify()["title"], "Reisekosten: Land")

    async def test_country_question_uses_foreign_rates(self):
        self.enable_foreign()
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(3, 18, 0))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        self.assertTrue(await self.answer("name", "Wien"))
        note = self.last_notify()
        self.assertEqual(note["title"], "Reisekosten: Land")
        self.assertEqual(note["data"]["actions"][-1]["title"], "Inland")
        self.assertFalse(await self.answer("country", "Atlantis"))                         # unbekannt: Rückfrage mit Fehler
        self.assertIn("kenne ich nicht", self.last_notify()["message"])
        self.assertTrue(await self.answer("country", "Österreich"))
        for step, text in (("purpose", "Kurs"), ("km", "-"), ("overnight", "yes"), ("meals", "-")):
            self.assertTrue(await self.answer(step, text), step)
        trip = self.m.data["trips"][0]
        self.assertEqual(trip["total"], "66")                                               # 33 + 33 statt 14 + 14
        self.assertEqual(trip["data"]["countries"][0][1], "Österreich")

    def geo(self, iso, when):
        st = State("sensor.geo", "Adresse", when, "geo")
        st.attributes = {"iso_country_code": iso}
        old = self.hass._states.get("sensor.geo")
        self.hass._states["sensor.geo"] = st
        self.m._on_geo(Event({"new_state": st, "old_state": old}))

    def enable_geo(self):
        self.m.entry = types.SimpleNamespace(
            data={**Entry.data, "ask_foreign_trips": True, "geo_sensor": "sensor.geo"}, options={})

    async def finish_trip(self):
        await TIMERS[-1][1](None)
        TIMERS.clear()
        return next(iter(self.m.data["pending"].values()))

    async def test_country_suggestion_from_location_while_away(self):
        self.enable_geo()
        self.geo("DE", utc(2, 6, 0))
        self.person("not_home", utc(2, 7, 0))
        self.geo("DE", utc(2, 7, 1))
        self.geo("AT", utc(3, 12, 0))
        self.geo("DE", utc(4, 17, 30))                                  # zurück in Deutschland
        self.person("home", utc(4, 18, 0))
        await self.finish_trip()
        pid = next(iter(self.m.data["pending"]))
        self.assertEqual(self.m.data["suggest"][pid]["country"], "02.03. Deutschland, 03.03. Österreich")
        self.assertNotIn("geo_track", self.m.data)

    async def test_whole_trip_abroad_suggests_single_country(self):
        self.enable_geo()
        self.geo("DE", utc(2, 6, 0))
        self.person("not_home", utc(2, 7, 0))
        self.geo("CH", utc(2, 14, 0))
        self.geo("DE", utc(3, 17, 0))
        self.person("home", utc(3, 18, 0))
        await self.finish_trip()
        pid = next(iter(self.m.data["pending"]))
        self.assertEqual(self.m.data["suggest"][pid]["country"], "Schweiz")   # Heimreisetag: letzter Ort im Ausland

    async def test_no_location_suggestion_for_domestic_trip(self):
        self.enable_geo()
        self.geo("DE", utc(2, 6, 0))
        self.person("not_home", utc(2, 7, 0))
        self.geo("DE", utc(3, 12, 0))
        self.person("home", utc(3, 18, 0))
        await self.finish_trip()
        pid = next(iter(self.m.data["pending"]))
        self.assertNotIn("country", self.m.data.get("suggest", {}).get(pid, {}))

    async def test_country_inland_button_means_domestic(self):
        self.enable_foreign()
        self.person("not_home", utc(2, 7, 0))
        self.person("home", utc(3, 18, 0))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        await self.answer("name", "Bochum")
        pid = next(iter(self.m.data["pending"]))
        await self.m._on_action(Event({"action": f"RK_{pid}|country|none"}))
        self.assertEqual(self.m.data["pending"][pid]["countries"], [])

    async def two_day_trip_on(self, day):
        self.person("not_home", utc(day, 7, 0))
        self.person("home", utc(day + 1, 18, 0))
        await TIMERS[-1][1](None)
        TIMERS.clear()
        for step, text in (("name", "Essen"), ("purpose", "Kurs"), ("km", "-"), ("overnight", "yes")):
            await self.answer(step, text)

    async def test_regenerate_can_add_hotel_costs_and_export_shows_them(self):
        await self.two_day_trip()
        await self.answer("meals", "-")
        number = self.m.data["trips"][0]["number"]
        await self.m.async_regenerate(number, {"lodging": "100 Pension Müller"})
        self.assertEqual(self.m.data["trips"][0]["total"], "128.00")
        result = await self.m.async_export(2026, 3, ("csv",))
        text = Path(self.tmp, "reisekosten", result["files"][0]).read_text(encoding="utf-8-sig")
        self.assertIn(";2;28,00;0;0,00;100,00;128,00", text)
        self.assertIn("Summe;;;;;;28,00;0;0,00;100,00;128,00;", text)


    # ------------------------------------------------------------------ Dreimonatsfrist
    ADDRESS = "Kurszentrum, Hauptstr. 1, 70734 Fellbach"

    def frist_setup(self, **options):
        self.m.entry = types.SimpleNamespace(data=Entry.data, options={"calendars": ["calendar.work"], **options})

    async def week_trip(self, week):
        """Mittwoch bis Freitag der Woche `week` (0 = 4. März 2026) im Kurszentrum, laut Kalender."""
        start = datetime(2026, 3, 4, 7, 0, tzinfo=BERLIN) + timedelta(weeks=week)
        end = start.replace(hour=18) + timedelta(days=2)
        self.hass.calendar_response = {"calendar.work": {"events": [
            {"start": start.date().isoformat(), "end": (end.date() + timedelta(days=1)).isoformat(),
             "summary": "Kurs", "location": self.ADDRESS}]}}
        p = mgr.Pending(id=start.strftime("%Y%m%d%H%M"), start=start, end=end, name="Fellbach", purpose="Kurs",
                        activity="self", km_car=Decimal(0), overnight=True, meals={})
        await self.m.async_add_trip(p)
        return p

    def frist_notes(self):
        return [c[2] for c in self.notes() if c[2]["title"] == "Reisekosten: Dreimonatsfrist"]

    async def trips_until_deadline(self):
        for week in range(13):                                   # 4. März bis 29. Mai: Frist läuft bis 3. Juni
            await self.week_trip(week)
        self.assertEqual(len(self.m.data["trips"]), 13)
        self.assertEqual(self.m.data["pending"], {})

    async def test_chain_asks_after_three_months_and_yes_cuts_with_proof(self):
        self.frist_setup()
        await self.trips_until_deadline()
        self.assertEqual(len(self.frist_notes()), 1)                                       # Vorwarnung, nur einmal
        self.assertIn("Fellbach", self.frist_notes()[0]["message"])
        self.assertTrue(all(t["total"] == "56.00" and not t.get("proof") for t in self.m.data["trips"]))
        await self.week_trip(13)                                                           # 3. bis 5. Juni
        note = self.last_notify()
        self.assertEqual(note["title"], "Reisekosten: Dreimonatsfrist")
        self.assertIn("seit 04.03.2026", note["message"])
        self.assertIn("ab 04.06.2026", note["message"])
        self.assertEqual([a["title"] for a in note["data"]["actions"]], ["Ja", "Nein"])
        self.assertEqual(len(self.m.data["trips"]), 13)                                    # wartet auf die Antwort
        self.assertTrue(await self.answer("frist", "yes"))
        trip = self.m.data["trips"][-1]
        self.assertEqual(trip["total"], "14")                                              # nur der Anreisetag 3. Juni
        proof = Path(trip["path"]).parent / trip["proof"]
        self.assertTrue(proof.is_file())
        self.assertEqual(len(self.m.data["chain_yes"]), 1)
        final = self.last_notify()
        result = await self.m.async_export(2026, 6, ("csv",))                              # Übersicht mit gekürzter Reise
        text = Path(self.tmp, "reisekosten", result["files"][0]).read_text(encoding="utf-8-sig")
        self.assertIn(trip["number"], text)
        self.assertIn("14,00", text)
        self.assertEqual(final["data"]["actions"][0]["title"], "Nachweis Dreimonatsfrist")
        self.assertIn("Mit Nachweis", final["message"])
        await self.week_trip(14)                                                           # gleiche Kette: ohne Frage
        self.assertEqual(self.m.data["pending"], {})
        self.assertEqual(self.m.data["trips"][-1]["total"], "0")
        self.assertTrue(self.m.data["trips"][-1]["proof"])

    async def test_no_keeps_full_amount_and_asks_again_next_time(self):
        self.frist_setup()
        await self.trips_until_deadline()
        await self.week_trip(13)
        await self.answer("frist", "no")
        trip = self.m.data["trips"][-1]
        self.assertEqual(trip["total"], "56.00")
        self.assertFalse(trip.get("proof"))
        self.assertEqual(self.m.data.get("chain_yes") or [], [])
        await self.week_trip(14)
        self.assertEqual(self.last_notify()["title"], "Reisekosten: Dreimonatsfrist")      # fragt bei jeder Abrechnung wieder
        self.assertEqual(len(self.m.data["trips"]), 14)

    async def test_gap_of_four_weeks_starts_a_new_chain(self):
        self.frist_setup()
        await self.trips_until_deadline()
        await self.week_trip(18)                                                           # 5 Wochen Pause: neue Kette
        self.assertEqual(self.m.data["pending"], {})
        self.assertEqual(self.m.data["trips"][-1]["total"], "56.00")

    async def test_regenerate_can_change_the_decision(self):
        self.frist_setup()
        await self.trips_until_deadline()
        await self.week_trip(13)
        await self.answer("frist", "yes")
        number = self.m.data["trips"][-1]["number"]
        proof = Path(self.m.data["trips"][-1]["path"]).parent / self.m.data["trips"][-1]["proof"]
        await self.m.async_regenerate(number, {"three_month_rule": "skip"})
        self.assertEqual(self.m.data["trips"][-1]["total"], "56.00")
        self.assertFalse(self.m.data["trips"][-1]["proof"])
        self.assertFalse(proof.exists())
        self.assertEqual(self.m.data["chain_yes"], [])
        await self.m.async_regenerate(number, {"three_month_rule": "apply"})
        self.assertEqual(self.m.data["trips"][-1]["total"], "14")
        self.assertTrue(proof.is_file())
        with self.assertRaises(ValueError):
            await self.m.async_regenerate(self.m.data["trips"][0]["number"], {"three_month_rule": "apply"})

    async def test_dashboard_field_applies_decision_to_selected_trip(self):
        self.frist_setup()
        await self.trips_until_deadline()
        await self.week_trip(13)
        await self.answer("frist", "no")
        self.m.ui_select(self.m.data["trips"][-1]["number"])
        self.assertEqual(self.m.ui["frist"], "keep")
        self.m.ui_set("frist", "apply")
        await self.m.async_apply_ui()
        self.assertEqual(self.m.data["trips"][-1]["total"], "14")
        self.assertEqual(self.m.ui["frist"], "keep")

    def history_events(self):
        """Mittwoch bis Freitag, 3. Dezember 2025 bis 27. Februar 2026, im Kurszentrum (13 Wochen)."""
        events = []
        for week in range(13):
            start = date(2025, 12, 3) + timedelta(weeks=week)
            events.append({"start": start.isoformat(), "end": (start + timedelta(days=3)).isoformat(),
                           "summary": "Kurs", "location": self.ADDRESS})
        return events

    async def test_import_reads_past_calendar_and_asks_at_first_trip_after_deadline(self):
        self.frist_setup()
        self.hass.calendar_response = {"calendar.work": {"events": self.history_events()}}
        result = await self.m.async_import_stays()
        self.assertEqual(result, {"days": 39, "chains": 1})
        note = self.last_notify()
        self.assertIn("seit 03.12.2025", note["message"])
        self.assertIn("Fristende 02.03.2026", note["message"])
        self.assertTrue(self.m.data["stays_imported"])
        await self.week_trip(0)                                                            # 4. bis 6. März: nach Fristende
        note = self.last_notify()
        self.assertEqual([a["title"] for a in note["data"]["actions"]], ["Ja", "Nein"])
        await self.answer("frist", "yes")
        self.assertEqual(self.m.data["trips"][-1]["total"], "0")

    async def test_import_ignores_own_address_and_events_without_place(self):
        self.frist_setup()
        events = self.history_events()
        for ev in events:
            ev["location"] = "Musterstraße 1, 12345 Musterstadt"
        events.append({"start": "2026-01-05", "end": "2026-01-06", "summary": "ohne Ort"})
        self.hass.calendar_response = {"calendar.work": {"events": events}}
        self.assertEqual(await self.m.async_import_stays(), {"days": 0, "chains": 0})
        self.assertIn("Keine laufende", self.last_notify()["message"])

    async def test_import_needs_option_and_calendar(self):
        with self.assertRaises(ValueError):
            await self.m.async_import_stays()                                              # kein Kalender gewählt
        self.frist_setup(check_three_month_rule=False)
        with self.assertRaises(ValueError):
            await self.m.async_import_stays()

    async def test_import_failure_keeps_nothing_and_retries_on_next_start(self):
        self.frist_setup()
        async def boom(domain, service, data, blocking=False, return_response=False):
            raise RuntimeError("Kalender weg")
        self.hass.services.async_call = boom
        await self.m._import_tick()                                                        # Fehler wird geschluckt
        self.assertFalse(self.m.data.get("stays_imported"))
        self.assertFalse(self.m.data.get("stays_history"))

    async def test_import_button_reports_problems_as_message(self):
        await self.m.async_import_stays_button()                                           # kein Kalender gewählt
        self.assertIn("Kalenderimport braucht", self.last_notify()["message"])
        self.frist_setup()
        self.hass.calendar_response = {"calendar.work": {"events": self.history_events()}}
        await self.m.async_import_stays_button()
        self.assertIn("Laufende Ketten", self.last_notify()["message"])

    async def test_start_schedules_the_import_once(self):
        self.frist_setup()
        await self.m.async_start()
        self.assertIsNotNone(self.m._import_timer)
        self.m.async_stop()
        self.m.data["stays_imported"] = "2026-03-01"
        await self.m.async_start()
        self.assertIsNone(self.m._import_timer)

    async def test_regenerate_old_statement_can_now_be_cut_from_history(self):
        self.frist_setup(check_three_month_rule=False)                                     # Reise entstand ohne Frist-Prüfung
        await self.week_trip(0)
        number = self.m.data["trips"][-1]["number"]
        self.assertEqual(self.m.data["trips"][-1]["total"], "56.00")
        self.frist_setup()
        march = {"start": "2026-03-04", "end": "2026-03-07", "summary": "Kurs", "location": self.ADDRESS}
        self.hass.calendar_response = {"calendar.work": {"events": self.history_events() + [march]}}
        await self.m.async_import_stays()
        await self.m.async_regenerate(number, {"three_month_rule": "apply"})
        trip = self.m.data["trips"][-1]
        self.assertEqual(trip["total"], "0")
        self.assertTrue(trip["proof"])
        self.assertEqual(len(self.m.data["chain_yes"]), 1)

    async def test_rule_can_be_switched_off(self):
        self.frist_setup(check_three_month_rule=False)
        await self.trips_until_deadline()
        await self.week_trip(13)
        self.assertEqual(self.m.data["pending"], {})
        self.assertEqual(self.m.data["trips"][-1]["total"], "56.00")
        self.assertEqual(self.frist_notes(), [])

    async def test_own_company_address_is_never_a_work_place(self):
        self.frist_setup()
        self.ADDRESS = "Musterstraße 1, 12345 Musterstadt"                                 # = Firmenadresse aus Entry.data
        for week in range(14):
            await self.week_trip(week)
        self.assertEqual(self.m.data["pending"], {})
        self.assertEqual(self.frist_notes(), [])

    async def test_without_calendar_there_is_no_chain(self):
        await self.week_trip(0)
        self.assertIsNone(self.m.data["trips"][-1]["data"]["stays"])
        self.assertEqual(self.m.data["trips"][-1]["data"]["chains"], [])

    async def test_cut_days_are_explained_on_the_statement(self):
        self.frist_setup()
        await self.trips_until_deadline()
        await self.week_trip(13)
        await self.answer("frist", "yes")
        st = mgr.build_statement(mgr.to_trip(mgr.Pending.from_dict(self.m.data["trips"][-1]["data"])),
                                 self.m._meta(mgr.Pending.from_dict(self.m.data["trips"][-1]["data"]), "x"),
                                 self.m.rules(2026))
        reason = next(l.sub for l in st.lines if "keine Pauschale" in l.text)
        self.assertIn("Dreimonatsfrist", reason)
        self.assertIn("seit 04.03.2026", reason)


if __name__ == "__main__":
    unittest.main(verbosity=2)
