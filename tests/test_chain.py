"""Dreimonatsfrist: Adress-Vergleich, Ketten (3 Tage in 7, Bruch nach 28 Tagen), Fristende, Abrechnung und Wizard."""
import unittest
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import corepath  # noqa: F401, E402

from core.calendar_match import stay_days  # noqa: E402
from core.chain import (  # noqa: E402
    Chain, add_months, address_key, chains_for_trip, deadline_for, find_chains, week_counts,
)
from core.engine import Accounts, Meta, Trip, build_statement  # noqa: E402
from core.rules import rules_for  # noqa: E402
from core.wizard import Pending, apply_answer, next_step, to_trip  # noqa: E402

BERLIN = ZoneInfo("Europe/Berlin")
KEY = "hauptstr1|70734"


def stays(*days, key=KEY, label="Hauptstr. 1, 70734 Fellbach"):
    return {d.isoformat(): {key: label} for d in days}


def run(start, n, step=1):
    return [start + timedelta(days=i * step) for i in range(n)]


class AddressKey(unittest.TestCase):
    def test_same_address_written_differently_is_equal(self):
        keys = {address_key(x) for x in (
            "Kurszentrum Fellbach, Hauptstr. 1, 70734 Fellbach",
            "Hauptstraße 1, 70734 Fellbach, Deutschland",
            "Hauptstrasse 1 , 70734 Fellbach, DE",
            "Hauptstr. 1, 2. OG, 70734 Fellbach")}
        self.assertEqual(keys, {KEY})

    def test_other_cases(self):
        self.assertEqual(address_key("Hotel Mercure, 70734 Fellbach"), "hotelmercure|70734")
        self.assertEqual(address_key("Kunde Musterstadt"), "kundemusterstadt")
        self.assertEqual(address_key(""), "")
        self.assertEqual(address_key(None), "")
        self.assertNotEqual(address_key("Hauptstr. 2, 70734 Fellbach"), KEY)
        self.assertNotEqual(address_key("Hauptstr. 1, 70735 Fellbach"), KEY)


class Deadline(unittest.TestCase):
    def test_three_months_from_first_day(self):
        self.assertEqual(deadline_for(date(2026, 10, 12)), date(2027, 1, 11))
        self.assertEqual(deadline_for(date(2026, 3, 4)), date(2026, 6, 3))

    def test_month_end(self):
        self.assertEqual(add_months(date(2026, 10, 31), 3), date(2027, 1, 31))
        self.assertEqual(add_months(date(2026, 11, 30), 3), date(2027, 2, 28))
        self.assertEqual(deadline_for(date(2026, 11, 30)), date(2027, 2, 27))


class Chains(unittest.TestCase):
    def test_saturday_to_monday_starts_a_chain(self):
        sat = date(2026, 3, 7)                                   # Sa, So, Mo über den Wochenwechsel
        chains = find_chains(stays(*run(sat, 3)))
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0].start, sat)

    def test_two_days_per_week_never_start_a_chain(self):
        days = [d for w in range(12) for d in (date(2026, 3, 4) + timedelta(weeks=w),
                                               date(2026, 3, 5) + timedelta(weeks=w))]
        self.assertEqual(find_chains(stays(*days)), [])

    def test_isolated_days_before_the_window_are_not_part_of_the_chain(self):
        days = [date(2026, 2, 2)] + run(date(2026, 3, 4), 3)
        chains = find_chains(stays(*days))
        self.assertEqual(chains[0].start, date(2026, 3, 4))
        self.assertNotIn(date(2026, 2, 2), chains[0].days)

    def test_chain_survives_weak_weeks_and_gaps_up_to_28_days(self):
        # 4, 2, 5, 1 Tage in aufeinanderfolgenden Wochen: eine Kette (kein Durchschnitt, nur die Lücke zählt)
        week = date(2026, 3, 2)
        days = []
        for i, n in enumerate((4, 2, 5, 1)):
            days += run(week + timedelta(weeks=i), n)
        chains = find_chains(stays(*days))
        self.assertEqual(len(chains), 1)
        self.assertEqual(chains[0].start, date(2026, 3, 2))
        # Ein einzelner Tag genau 28 Tage nach dem letzten Aufenthalt hält die Kette aufrecht
        longer = find_chains(stays(*days, days[-1] + timedelta(days=28)))
        self.assertEqual(len(longer), 1)

    def test_28_days_without_stay_end_the_chain(self):
        first = run(date(2026, 3, 4), 3)
        later = run(first[-1] + timedelta(days=29), 3)     # 28 Tage dazwischen ohne Aufenthalt
        chains = find_chains(stays(*first, *later))
        self.assertEqual(len(chains), 2)
        self.assertEqual(chains[1].start, later[0])
        self.assertIsInstance(chains[0], Chain)

    def test_new_chain_needs_its_own_three_days(self):
        first = run(date(2026, 3, 4), 3)
        one_day_later = [first[-1] + timedelta(days=60)]
        chains = find_chains(stays(*first, *one_day_later))
        self.assertEqual(len(chains), 1)

    def test_different_addresses_are_separate_chains(self):
        a = stays(*run(date(2026, 3, 4), 3))
        b = stays(*run(date(2026, 3, 4), 3), key="other|70734", label="Anderswo")
        merged = {d: {**a[d], **b[d]} for d in a}
        self.assertEqual(len(find_chains(merged)), 2)

    def test_hotel_for_four_months_but_a_different_customer_every_day_is_no_chain(self):
        """Das Hotel (Unterkunft) zählt nicht; wechselnde Kunden in der Umgebung bilden keine Kette."""
        days = run(date(2026, 3, 2), 120)
        merged = {d.isoformat(): {f"kunde{i % 9}|7073{i % 9}": f"Kunde {i % 9}"} for i, d in enumerate(days)}
        self.assertEqual(find_chains(merged), [])

    def test_chains_for_trip_reports_days_after_deadline(self):
        days = [d for w in range(15) for d in run(date(2026, 3, 4) + timedelta(weeks=w), 3)]
        info = chains_for_trip(stays(*days), date(2026, 6, 3), date(2026, 6, 5))
        self.assertEqual(len(info), 1)
        self.assertEqual(info[0]["start"], "2026-03-04")
        self.assertEqual(info[0]["deadline"], "2026-06-03")
        self.assertEqual(info[0]["over"], ["2026-06-04", "2026-06-05"])
        self.assertEqual(info[0]["days"][-1], "2026-06-05")                  # nichts nach dem Reiseende
        early = chains_for_trip(stays(*days), date(2026, 5, 6), date(2026, 5, 8))
        self.assertEqual(early[0]["over"], [])

    def test_week_counts(self):
        self.assertEqual(week_counts(run(date(2026, 3, 6), 4)), [(2026, 10, 3), (2026, 11, 1)])      # Fr-Mo


class StayDays(unittest.TestCase):
    def test_all_day_event_counts_every_day_and_own_address_is_ignored(self):
        events = [
            {"start": "2026-03-04", "end": "2026-03-07", "summary": "Kurs", "location": "Hauptstr. 1, 70734 Fellbach"},
            {"start": "2026-03-05T09:00:00+01:00", "end": "2026-03-05T10:00:00+01:00", "summary": "Büro",
             "location": "Musterstraße 1, 12345 Musterstadt"},
            {"start": "2026-03-05T09:00:00+01:00", "end": "2026-03-05T10:00:00+01:00", "summary": "ohne Ort"}]
        out = stay_days(events, datetime(2026, 3, 4, 7, tzinfo=BERLIN), datetime(2026, 3, 6, 18, tzinfo=BERLIN),
                        {address_key("Musterstraße 1, 12345 Musterstadt")})
        self.assertEqual(sorted(out), ["2026-03-04", "2026-03-05", "2026-03-06"])
        self.assertEqual(out["2026-03-05"], {KEY: "Hauptstr. 1, 70734 Fellbach"})

    def test_event_outside_the_trip_is_clipped(self):
        events = [{"start": "2026-03-01", "end": "2026-03-20", "summary": "Kurs", "location": "Hauptstr. 1, 70734 Fellbach"}]
        out = stay_days(events, datetime(2026, 3, 4, 7, tzinfo=BERLIN), datetime(2026, 3, 5, 18, tzinfo=BERLIN))
        self.assertEqual(sorted(out), ["2026-03-04", "2026-03-05"])


def trip_with_frist(frist_days):
    return Trip(datetime(2026, 6, 3, 7, tzinfo=BERLIN), datetime(2026, 6, 5, 18, tzinfo=BERLIN), overnight=True,
                frist_days=frozenset(frist_days), frist_note="Hauptstr. 1, 70734 Fellbach, seit 04.03.2026")


class Statement(unittest.TestCase):
    META = Meta(company="F", person="M", street="S", city="C", accounts=Accounts())

    def test_days_after_the_deadline_get_no_allowance_with_reason(self):
        st = build_statement(trip_with_frist([date(2026, 6, 4), date(2026, 6, 5)]), self.META, rules_for(2026))
        self.assertEqual(st.total, Decimal(14))                                    # nur der Anreisetag
        texts = [l.text for l in st.lines]
        self.assertTrue(any("04.06.2026 - 05.06.2026: keine Pauschale" in t for t in texts), texts)
        reason = next(l.sub for l in st.lines if "keine Pauschale" in l.text)
        self.assertIn("Dreimonatsfrist", reason)
        self.assertIn("Hauptstr. 1, 70734 Fellbach, seit 04.03.2026", reason)

    def test_without_frist_days_nothing_changes(self):
        st = build_statement(trip_with_frist([]), self.META, rules_for(2026))
        self.assertEqual(st.total, Decimal(56))
        self.assertFalse(any("keine Pauschale" in l.text for l in st.lines))

    def test_cut_days_do_not_create_a_booking(self):
        st = build_statement(trip_with_frist([date(2026, 6, 3), date(2026, 6, 4), date(2026, 6, 5)]),
                             self.META, rules_for(2026))
        self.assertEqual(st.total, Decimal(0))
        self.assertEqual(st.bookings, [])


class Wizard(unittest.TestCase):
    def pending(self):
        p = Pending(id="x", start=datetime(2026, 6, 3, 7, tzinfo=BERLIN), end=datetime(2026, 6, 5, 18, tzinfo=BERLIN),
                    name="Kurs", purpose="Kurs", km_car=Decimal(0), overnight=True, meals={})
        p.chains = [{"id": "k@2026-03-04", "key": "k", "label": "Hauptstr. 1", "start": "2026-03-04",
                     "deadline": "2026-06-03", "days": ["2026-06-03", "2026-06-04", "2026-06-05"],
                     "over": ["2026-06-04", "2026-06-05"]}]
        return p

    def test_question_is_asked_once_and_answer_decides(self):
        p, rules = self.pending(), rules_for(2026)
        self.assertEqual(next_step(p, rules), "frist")
        self.assertEqual(to_trip(p).frist_days, frozenset())                       # vor der Antwort keine Kürzung
        apply_answer(p, "frist", "yes")
        self.assertTrue(p.frist)
        self.assertIsNone(next_step(p, rules))
        self.assertEqual(to_trip(p).frist_days, frozenset({date(2026, 6, 4), date(2026, 6, 5)}))
        q = Pending.from_dict(p.to_dict())
        self.assertEqual(q.chains, p.chains)
        self.assertTrue(q.frist)

    def test_no_means_no_cut(self):
        p = self.pending()
        apply_answer(p, "frist", "no")
        self.assertIs(p.frist, False)
        self.assertEqual(to_trip(p).frist_days, frozenset())
        self.assertIsNone(next_step(p, rules_for(2026)))

    def test_no_chains_no_question(self):
        p = self.pending()
        p.chains = []
        self.assertIsNone(next_step(p, rules_for(2026)))


if __name__ == "__main__":
    unittest.main()
