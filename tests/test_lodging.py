"""Hotelkosten laut Beleg: Eingabe, Berechnung, Buchung und Übersicht."""
import sys
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import corepath  # noqa: F401, E402

from core.engine import Accounts, Meta, Trip, build_statement  # noqa: E402
from core.rules import rules_for  # noqa: E402
from core.summary import Summary, render_csv, row_from_statement  # noqa: E402
from core.wizard import Pending, apply_answer, next_step, parse_lodging, to_trip  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
D = Decimal


def dt(d, h=8, mo=3):
    return datetime(2026, mo, d, h, 0, tzinfo=BERLIN)


class Parse(unittest.TestCase):
    def test_amount_and_note(self):
        self.assertEqual(parse_lodging("189,90 Hotel Mercure, RE 4711"), (D("189.90"), "Hotel Mercure, RE 4711"))
        self.assertEqual(parse_lodging("189.90 EUR Hotel"), (D("189.90"), "Hotel"))
        self.assertEqual(parse_lodging("95 €"), (D("95.00"), ""))
        self.assertEqual(parse_lodging("1.234,50"), (D("1234.50"), ""))
        self.assertEqual(parse_lodging("1.234"), (D("1234.00"), ""))        # Tausenderpunkt

    def test_none_means_zero(self):
        for text in ("Keine", "-", "nein", "0", ""):
            self.assertEqual(parse_lodging(text), (D("0"), ""), text)

    def test_invalid_input_is_rejected(self):
        for text in ("Hotel Mercure", "-5", "1.2.3,4,5", "999999"):
            with self.assertRaises(ValueError, msg=text):
                parse_lodging(text)


class Wizard(unittest.TestCase):
    def pending(self, **kw):
        base = dict(id="x", start=dt(2, 7), end=dt(3, 18), name="A", purpose="B", km_car=D("0"))
        base.update(kw)
        return Pending(**base)

    def test_question_only_when_enabled_and_overnight(self):
        rules = rules_for(2026)
        self.assertEqual(next_step(self.pending(overnight=True), rules, ask_lodging=True), "lodging")
        p = self.pending(overnight=True)
        self.assertEqual(next_step(p, rules), "meals")                       # Schalter aus: keine Frage
        self.assertEqual(p.lodging, D("0"))
        p = self.pending(overnight=False)
        self.assertEqual(next_step(p, rules, ask_lodging=True), "meals")     # keine Übernachtung: keine Frage

    def test_answer_roundtrip_through_storage(self):
        p = self.pending(overnight=True)
        apply_answer(p, "lodging", "189,90 Hotel Mercure")
        again = Pending.from_dict(p.to_dict())
        self.assertEqual((again.lodging, again.lodging_note), (D("189.90"), "Hotel Mercure"))
        self.assertEqual(to_trip(again).lodging, D("189.90"))
        self.assertIsNone(Pending.from_dict({k: v for k, v in p.to_dict().items() if k != "lodging"}).lodging)   # alte Reise


class Statement(unittest.TestCase):
    def meta(self, lodging="4676"):
        return Meta(company="F", person="Max", street="", city="", trip_name="Bochum", purpose="FSPT", number="2026001",
                    accounts=Accounts(per_diem="4674", km="4673", lodging=lodging))

    def statement(self, lodging):
        trip = Trip(dt(2, 7), dt(3, 18), overnight=True, lodging=lodging, lodging_note="Hotel Mercure, RE 4711")
        return build_statement(trip, self.meta(), rules_for(2026))

    def test_line_booking_and_total(self):
        st = self.statement(D("189.90"))
        self.assertEqual(st.total, D("217.90"))                               # 14 + 14 Verpflegung + Hotel
        self.assertEqual(st.lodging_total, D("189.90"))
        line = [l for l in st.lines if l.text == "Übernachtungskosten laut Beleg"][0]
        self.assertEqual((line.net, line.sub), (D("189.90"), "Hotel Mercure, RE 4711"))
        booking = [b for b in st.bookings if b.account == "4676"][0]
        self.assertEqual((booking.gross, booking.tax), (D("189.90"), D("0")))
        self.assertEqual(sum(b.gross for b in st.bookings), st.total)

    def test_without_hotel_nothing_changes(self):
        st = self.statement(D("0"))
        self.assertEqual((st.total, st.lodging_total), (D("28"), D("0")))
        self.assertEqual(len(st.bookings), 1)

    def test_summary_row_splits_lodging_from_mileage(self):
        trip = Trip(dt(2, 7), dt(3, 18), overnight=True, km={"car": D("100")}, lodging=D("100"))
        st = build_statement(trip, self.meta(), rules_for(2026))               # 28 + 30 + 100
        row = row_from_statement("2026001", st, st.total)
        self.assertEqual((row.per_diem, row.km_amount, row.lodging, row.total), (D("28"), D("30.00"), D("100.00"), D("158.00")))
        csv_text = render_csv(Summary(2026, 3, "Max", "F", [row]))
        self.assertIn(";2;28,00;100;30,00;100,00;158,00", csv_text)
        self.assertIn("Summe;;;;;;28,00;100;30,00;100,00;158,00", csv_text)


if __name__ == "__main__":
    unittest.main()
