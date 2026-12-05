"""Monats- und Jahresübersicht: Rechenkern, CSV und PDF."""
import sys
import tempfile
import unittest
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from custom_components.reisekosten.core.engine import Accounts, Meta, Trip, build_statement  # noqa: E402
from custom_components.reisekosten.core.rules import rules_for  # noqa: E402
from custom_components.reisekosten.core.summary import (  # noqa: E402
    FILE_PATTERN, Summary, SummaryRow, in_period, period_key, period_label, render_csv, row_from_statement,
)

BERLIN = ZoneInfo("Europe/Berlin")


def dt(mo, d, h=8, mi=0, y=2026):
    return datetime(y, mo, d, h, mi, tzinfo=BERLIN)


def statement(start, end, km=None, name="Bochum", purpose="FSPT"):
    meta = Meta(company="Firma", person="Max", street="Weg 1", city="12345 Ort", trip_name=name, purpose=purpose,
                number="2026001", accounts=Accounts())
    trip = Trip(start, end, km={"car": Decimal(km)} if km else {})
    return build_statement(trip, meta, rules_for(2026, None))


class Period(unittest.TestCase):
    def test_labels_and_keys(self):
        self.assertEqual(period_label(2026, 11), "November 2026")
        self.assertEqual(period_label(2026, None), "2026")
        self.assertEqual(period_key(2026, 3), "2026-03")
        self.assertEqual(period_key(2026, None), "2026")

    def test_trip_belongs_to_the_period_in_which_it_ends(self):
        end = dt(12, 1, 10)
        self.assertTrue(in_period(end, 2026, 12))
        self.assertFalse(in_period(end, 2026, 11))      # Reise begann im November, endete im Dezember
        self.assertTrue(in_period(end, 2026, None))
        self.assertFalse(in_period(end, 2025, None))

    def test_file_pattern_only_accepts_summary_files(self):
        for ok in ("Reisekostenuebersicht_2026.pdf", "Reisekostenuebersicht_2026-11.csv"):
            self.assertTrue(FILE_PATTERN.match(ok), ok)
        for bad in ("../x.pdf", "Reisekostenabrechnung_2026001_2026-10-26.pdf", "Reisekostenuebersicht_2026-1.pdf",
                    "Reisekostenuebersicht_2026.exe", "Reisekostenuebersicht_2026.pdf/../a"):
            self.assertIsNone(FILE_PATTERN.match(bad), bad)


class Rows(unittest.TestCase):
    def test_split_between_per_diem_and_km(self):
        st = statement(dt(11, 24, 6, 23), dt(11, 24, 17, 56), km="100")     # 14 EUR + 100 km x 0,30
        row = row_from_statement("2026003", st, st.total)
        self.assertEqual((row.per_diem, row.km_amount, row.total, row.days), (Decimal("14"), Decimal("30.00"),
                                                                              Decimal("44.00"), 1))
        self.assertEqual(row.km, Decimal("100"))

    def test_multi_day_total_matches_the_issued_statement(self):
        st = statement(dt(11, 26, 13, 14), dt(11, 28, 19, 42))             # 14 + 28 + 14
        row = row_from_statement("2026004", st, Decimal("56"))
        self.assertEqual((row.total, row.per_diem, row.days), (Decimal("56"), Decimal("56"), 3))

    def test_changed_rules_fall_back_to_the_issued_total(self):
        st = statement(dt(11, 26, 13, 14), dt(11, 28, 19, 42))
        self.assertIsNone(row_from_statement("2026004", st, Decimal("99")))


class Csv(unittest.TestCase):
    def summary(self):
        a = row_from_statement("2026003", statement(dt(11, 24, 6, 23), dt(11, 24, 17, 56), km="100"), Decimal("44"))
        old = SummaryRow("2026001", dt(11, 2), dt(11, 3), "=Hotel; \"Test\"", "", Decimal("28"))
        return Summary(2026, 11, "Max Mustermann", "Firma", [old, a])

    def test_csv_layout_and_totals(self):
        lines = render_csv(self.summary()).split("\r\n")
        self.assertEqual(lines[0], "Nummer;Start;Ende;Reise;Zweck;Tage;Verpflegung EUR;Kilometer;Fahrtkosten EUR;Summe EUR")
        self.assertEqual(lines[2], "2026003;24.11.2026 06:23;24.11.2026 17:56;Bochum;FSPT;1;14,00;100;30,00;44,00")
        self.assertEqual(lines[3], "Summe;;;;;;;;;72,00")      # ohne Aufschlüsselung gibt es nur die Gesamtsumme

    def test_csv_protects_against_formulas_and_quotes_semicolons(self):
        row = render_csv(self.summary()).split("\r\n")[1]
        self.assertTrue(row.startswith("2026001;02.11.2026 08:00;03.11.2026 08:00;\"'=Hotel; \"\"Test\"\"\";;;;;;28,00"), row)

    def test_totals(self):
        s = self.summary()
        self.assertEqual((s.total, s.per_diem_total, s.km_amount_total), (Decimal("72.00"), Decimal("14"), Decimal("30.00")))
        self.assertTrue(s.has_gaps)


class PdfOutput(unittest.TestCase):
    def test_pdf_is_written_with_many_rows_and_special_characters(self):
        pytest = __import__("importlib").util.find_spec("reportlab")
        if pytest is None:
            self.skipTest("reportlab fehlt")
        from custom_components.reisekosten.core.pdf import render_summary_pdf

        rows = [SummaryRow(f"20260{i:02d}", dt(1, 1 + i % 27), dt(1, 1 + i % 27, 18), f"Ort <{i}> & Co", "Zweck & <b>",
                           Decimal("14"), 1, Decimal("14"), Decimal("0"), Decimal("0")) for i in range(1, 60)]
        out = Path(tempfile.mkdtemp()) / "x" / "Reisekostenuebersicht_2026-01.pdf"
        render_summary_pdf(Summary(2026, 1, "Max", "Firma & Söhne", rows), out)
        data = out.read_bytes()
        self.assertTrue(data.startswith(b"%PDF") and len(data) > 3000)
        self.assertGreater(data.count(b"/Type /Page\n") + data.count(b"/Type /Page "), 1)   # mehrere Seiten


if __name__ == "__main__":
    unittest.main()
