"""Checks against the bundled tiny sample: is the database built correctly, can
the links be walked, and do the action rules hold.

    python3 test_ontology.py
"""
import os
import sqlite3
import tempfile
import unittest

import actions
import app
import load
import ontology

HERE = os.path.dirname(os.path.abspath(__file__))


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = os.path.join(tempfile.mkdtemp(), "t.db")
        load.build(os.path.join(HERE, "data", "fixture"), cls.path, "2015-01-01", "2015-01-07")

    def setUp(self):
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row

    def tearDown(self):
        self.db.close()

    def count(self, table):
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_load(self):
        # Of the 10 rows: 1 is outside the date range, 1 has a numeric airport ID -> 8 flights left
        self.assertEqual(self.count("flight"), 8)
        self.assertEqual(self.count("aircraft"), 3)          # N101AA N202AA N303DL
        # Delays of 95, 120, 70 and 60 raise alerts; 59 minutes and the cancelled flight do not
        self.assertEqual(self.count("flight_alert"), 4)
        row = self.db.execute("SELECT sched_dep, main_cause FROM flight WHERE flight_number='55'").fetchone()
        self.assertEqual(row["sched_dep"], "00:05")
        self.assertIsNone(row["main_cause"])
        # Previous leg: the Jan 2 flight departs JFK, but the same aircraft's flight before it
        # landed at LAX. The two do not join up, so they are not linked.
        prev = dict(self.db.execute("SELECT flight_id, prev_flight_id FROM flight").fetchall())
        self.assertIsNone(prev["2015-01-02_AA100_JFK_0600"])
        self.assertEqual(prev["2015-01-01_DL401_JFK_1300"], "2015-01-01_DL400_ATL_0900")
        self.assertEqual(sum(v is not None for v in prev.values()), 3)

    def test_times_and_places(self):
        # Time differences are worked out from the flight times: the busiest airport, JFK, is 0;
        # Chicago and Dallas are 1 hour behind, Los Angeles 3 hours behind
        tz = dict(self.db.execute("SELECT code, tz_hours FROM airport").fetchall())
        self.assertEqual(tz, {"JFK": 0, "ATL": 0, "ORD": -1, "DFW": -1, "LAX": -3})
        self.assertAlmostEqual(self.db.execute("SELECT lat FROM airport WHERE code='JFK'").fetchone()[0], 40.63975)
        arr = self.db.execute("SELECT sched_arr FROM flight WHERE flight_number='20'").fetchone()[0]
        self.assertEqual(arr, "15:20")
        # List endpoint: a whole day of flights by date; that day's alerts by the start of the ID
        day = app.list_objects(self.db, "flight", "date", "2015-01-01")
        self.assertEqual(len(day["rows"]), 6)
        self.assertEqual(day["columns"], list(ontology.OBJECT_TYPES["flight"]["properties"]))
        self.assertEqual(len(app.list_objects(self.db, "flight_alert", "flight_id", starts="2015-01-01")["rows"]), 4)
        self.assertEqual(app.list_values(self.db, "flight", "date"), [["2015-01-01", 6], ["2015-01-02", 2]])
        # The check used when picking a primary key: flight number 100 appears twice (once on
        # each day), so the flight number cannot be the key; the flight ID never repeats
        self.assertEqual(app.uniqueness(self.db, "flight", "flight_number"),
                         {"total": 8, "distinct": 7, "most_common": ["100", 2]})
        self.assertEqual(app.uniqueness(self.db, "flight", "flight_id")["distinct"], 8)

    def test_links(self):
        # Start from an alert, walk the links to the aircraft, then back to all of that aircraft's flights
        alert = app.get_object(self.db, "flight_alert", "A-2015-01-01_AA210_ORD_1000")
        self.assertEqual(alert["title"], "Delayed 120 min")
        flight_link = next(l for l in alert["links"] if l["label"] == "Flight")
        flight = app.get_object(self.db, "flight", flight_link["items"][0]["id"])
        labels = {l["label"] for l in flight["links"]}
        self.assertEqual(labels, {"Origin airport", "Destination airport", "Operating airline",
                                  "Operating aircraft", "Alerts for this flight",
                                  "Previous leg of the same aircraft", "Next leg of the same aircraft"})
        # This is N101AA's second leg of the day: the previous leg is JFK→ORD, the next is DFW→LAX
        by_label = {l["label"]: l for l in flight["links"]}
        self.assertEqual([i["id"] for i in by_label["Previous leg of the same aircraft"]["items"]],
                         ["2015-01-01_AA100_JFK_0600"])
        self.assertEqual([i["id"] for i in by_label["Next leg of the same aircraft"]["items"]],
                         ["2015-01-01_AA20_DFW_1400"])
        plane = next(l for l in flight["links"] if l["label"] == "Operating aircraft")["items"][0]["id"]
        self.assertEqual(plane, "N101AA")
        flown = app.get_object(self.db, "aircraft", plane)["links"][0]
        self.assertEqual(flown["count"], 4)
        # The list must be in departure order, not flight-number order. In the real data flight
        # numbers have nothing to do with order, so the sample deliberately gives the third leg
        # of the day a small flight number (20).
        self.assertEqual([i["id"] for i in flown["items"][:3]],
                         ["2015-01-01_AA100_JFK_0600", "2015-01-01_AA210_ORD_1000",
                          "2015-01-01_AA20_DFW_1400"])
        self.assertEqual(flown["items"][0]["subtitle"], "dep 06:00, arrival delay 95 min")

    def test_action_rules(self):
        a = "A-2015-01-01_AA100_JFK_0600"
        with self.assertRaises(actions.Rejected):            # resolving before anyone is assigned
            actions.resolve(self.db, a, "me", "Rebooked")
        with self.assertRaises(actions.Rejected):            # a made-up priority
            actions.set_priority(self.db, a, "me", "Urgent")
        self.assertEqual(self.count("action_log"), 0)        # a rejected action leaves no trail and changes no data
        actions.set_priority(self.db, a, "me", "High")
        self.assertEqual(actions.assign(self.db, a, "me", "Wang")["status"], "In progress")
        with self.assertRaises(actions.Rejected):            # the note cannot be blank
            actions.resolve(self.db, a, "Wang", "  ")
        self.assertEqual(actions.resolve(self.db, a, "Wang", "Rebooked")["status"], "Resolved")
        for again in (lambda: actions.set_priority(self.db, a, "me", "Low"),
                      lambda: actions.assign(self.db, a, "me", "Li"),
                      lambda: actions.resolve(self.db, a, "me", "Once more")):
            with self.assertRaises(actions.Rejected):        # a resolved alert cannot be touched again
                again()
        self.assertEqual(self.count("action_log"), 3)


if __name__ == "__main__":
    unittest.main()
