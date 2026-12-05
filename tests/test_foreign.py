"""Auslandsreisen: Ländererkennung, Tagessätze nach BMF-Tabelle, Kürzung, Wizard und Übersicht."""
import unittest
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import corepath  # noqa: F401, E402

from core import foreign  # noqa: E402
from core.engine import Accounts, Meta, Trip, build_statement  # noqa: E402
from core.foreign_rates import RATES_BY_YEAR  # noqa: E402
from core.rules import rules_for  # noqa: E402
from core.summary import Summary, render_csv, row_from_statement  # noqa: E402
from core.wizard import Pending, apply_answer, next_step, to_trip  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
D = Decimal


def dt(d, h=8, mo=5):
    return datetime(2026, mo, d, h, 0, tzinfo=BERLIN)


class Table(unittest.TestCase):
    def test_rounding_invariant_of_bmf_table(self):
        """BMF: 24 Std. = aufgerundet 1,2 x Basis, 8 Std. = aufgerundet 0,8 x Basis (Plausibilität der Abschrift)."""
        for name, info in RATES_BY_YEAR[2026].items():
            for place, (p24, p8, _) in info["rates"].items():
                self.assertLessEqual(abs(p8 - p24 * 2 / 3), 1.5, (name, place))

    def test_known_rates(self):
        self.assertEqual(foreign.rate_for(foreign.Place("Österreich"), 2026).p24, D(50))
        r = foreign.rate_for(foreign.Place("USA", "New York City"), 2026)
        self.assertEqual((r.p24, r.p8), (D(66), D(44)))
        self.assertEqual(foreign.rate_for(foreign.Place("Frankreich", "Paris"), 2026).p24, D(58))
        self.assertEqual(foreign.rate_for(foreign.Place("Frankreich"), 2026).p24, D(53))

    def test_unlisted_country_uses_luxembourg(self):
        lux = foreign.rate_for(foreign.Place("Luxemburg"), 2026)
        self.assertEqual(foreign.rate_for(foreign.Place(foreign.OTHER), 2026).p24, lux.p24)


class Lookup(unittest.TestCase):
    def test_variants(self):
        L = lambda t: foreign.lookup(t, 2026)  # noqa: E731
        self.assertEqual(L("Schweiz").country, "Schweiz")
        self.assertEqual(L("holland").country, "Niederlande")
        self.assertEqual((L("New York").country, L("New York").place), ("USA", "New York City"))
        self.assertEqual(L("Zürich, Schweiz").note, "Zürich")
        self.assertEqual(L("Spanien Mallorca").place, "Palma de Mallorca")
        self.assertEqual(L("Mikronesien").country, "Philippinen")
        self.assertIsNone(L("Inland"))
        self.assertIsNone(L("-"))

    def test_unknown_and_wrong_combination(self):
        with self.assertRaises(ValueError) as e:
            foreign.lookup("Schwiez", 2026)
        self.assertIn("Schweiz", str(e.exception))
        with self.assertRaises(ValueError):
            foreign.lookup("Schweiz Österreich", 2026)

    def test_suggestions(self):
        self.assertEqual(foreign.suggest_from_text("Hotel Mercure, 8001 Zürich, Schweiz", 2026), "Schweiz")
        self.assertIsNone(foreign.suggest_from_text("Kurs in Bochum", 2026))
        self.assertEqual(foreign.suggest_from_text("Chicago", 2026), "USA Chicago")
        self.assertEqual(foreign.country_from_iso("ch", 2026), "Schweiz")
        self.assertEqual(foreign.country_from_iso("DE", 2026), foreign.INLAND)


class GeoSelector(unittest.TestCase):
    class S:
        def __init__(self, entity_id, attributes):
            self.entity_id, self.attributes = entity_id, attributes

    def test_only_sensors_with_country_code(self):
        states = [self.S("sensor.a_geocoded_location", {"iso_country_code": "DE"}),
                  self.S("sensor.battery", {"unit_of_measurement": "%"}),
                  self.S("light.x", {"iso_country_code": "DE"}),
                  self.S("sensor.b", {"country_code": "AT"})]
        self.assertEqual(foreign.geo_entity_ids(states), ["sensor.a_geocoded_location", "sensor.b"])

    def test_current_choice_stays_selectable(self):
        self.assertEqual(foreign.geo_entity_ids([], "sensor.old"), ["sensor.old"])


class Parse(unittest.TestCase):
    def parse(self, text):
        return foreign.parse_countries(text, dt(4, 7), dt(8, 18), 2026)

    def test_single_country_covers_whole_trip(self):
        self.assertEqual(self.parse("Schweiz"), [["2026-05-04", "Schweiz", "*", ""]])
        self.assertEqual(self.parse("Inland"), [])

    def test_several_countries_with_dates(self):
        e = self.parse("04.05 Deutschland, 05.05 USA New York, 08.05 Österreich")
        self.assertEqual([x[1] for x in e], ["Deutschland", "USA", "Österreich"])
        text = foreign.countries_to_text(e)
        self.assertEqual(self.parse(text), e)

    def test_errors(self):
        for bad in ("10.05 Schweiz", "05.05 Schweiz, 05.05 Österreich", "Foo", "05.05", "Schweiz, Österreich"):
            with self.assertRaises(ValueError, msg=bad):
                self.parse(bad)


def meta():
    return Meta(company="F", person="Max", street="", city="", trip_name="Wien", purpose="Kurs", number="2026001",
                accounts=Accounts(per_diem="4674", km="4673"))


def trip(text, meals=None):
    e = foreign.parse_countries(text, dt(4, 7), dt(8, 18), 2026)
    return Trip(dt(4, 7), dt(8, 18), overnight=True, meals=meals or {},
                day_rates=foreign.day_rates(e, dt(4, 7), dt(8, 18), 2026))


class Engine(unittest.TestCase):
    def test_whole_trip_in_austria(self):
        st = build_statement(trip("05.05 Österreich"), meta(), rules_for(2026))
        self.assertEqual(st.per_diem_total, D(33 + 50 * 3 + 33))
        self.assertEqual(st.foreign_places, ["Österreich"])

    def test_country_change_uses_rate_of_each_day(self):
        st = build_statement(trip("04.05 Deutschland, 05.05 Österreich"), meta(), rules_for(2026))
        self.assertEqual(st.per_diem_total, D(14 + 50 * 3 + 33))
        self.assertEqual(sum(b.gross for b in st.bookings), st.total)
        self.assertEqual(len(st.bookings), 2)                       # Inland und Ausland getrennt gebucht

    def test_meal_cut_uses_foreign_rate_of_that_day(self):
        meals = {dt(6).date(): {"breakfast", "dinner"}}
        st = build_statement(trip("05.05 Österreich", meals), meta(), rules_for(2026))
        self.assertEqual(st.per_diem_total, D(33 + 50 * 3 + 33) - D("30"))       # 20 % + 40 % von 50 EUR

    def test_domestic_trip_unchanged(self):
        base = Trip(dt(4, 7), dt(8, 18), overnight=True)
        self.assertEqual(build_statement(base, meta(), rules_for(2026)).per_diem_total, D(14 + 28 * 3 + 14))


class Wizard(unittest.TestCase):
    def pending(self):
        return Pending(id="x", start=dt(4, 7), end=dt(8, 18), name="A", purpose="B", km_car=D("0"), overnight=False)

    def test_step_only_when_enabled(self):
        rules = rules_for(2026)
        self.assertEqual(next_step(self.pending(), rules, ask_foreign=True), "country")
        p = self.pending()
        self.assertEqual(next_step(p, rules), "meals")
        self.assertEqual(p.countries, [])

    def test_answer_roundtrip_and_trip(self):
        p = self.pending()
        apply_answer(p, "country", "05.05 Österreich")
        again = Pending.from_dict(p.to_dict())
        self.assertEqual(again.countries, p.countries)
        self.assertEqual(to_trip(again).day_rates[dt(6).date()].p24, D(50))
        self.assertIsNone(Pending.from_dict({k: v for k, v in p.to_dict().items() if k != "countries"}).countries)

    def test_inland_answer_gives_no_rates(self):
        p = self.pending()
        apply_answer(p, "country", "Inland")
        self.assertEqual((p.countries, to_trip(p).day_rates), ([], {}))


class Summary_(unittest.TestCase):
    def test_csv_has_countries_last(self):
        st = build_statement(trip("05.05 Österreich"), meta(), rules_for(2026))
        row = row_from_statement("2026001", st, st.total)
        text = render_csv(Summary(2026, 5, "Max", "F", [row]))
        self.assertTrue(text.split("\r\n")[0].endswith(";Länder"))
        self.assertTrue(text.split("\r\n")[1].endswith(";Österreich"))


if __name__ == "__main__":
    unittest.main()
