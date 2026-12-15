"""Turn the three Kaggle CSV files into the five object types of the ontology
and store them in one SQLite file.

    python3 load.py                              # reads data/raw/, first week of January 2015 by default
    python3 load.py --start 2015-03-01 --end 2015-03-31
    python3 load.py --raw data/fixture           # the bundled tiny sample (fake data, just to get things running)

Airlines, airports and flights come straight from the CSVs.
Aircraft and flight alerts have no table of their own in the CSVs. They are
derived from flights:
  Aircraft     = every tail number that appears on a flight
  Flight alert = every flight whose arrival delay >= ALERT_DELAY_MINUTES
"""
import argparse
import collections
import csv
import os
import sqlite3
import sys

import ontology

# CSV column -> the name we store as the flight's main delay cause.
# "Late aircraft" means the plane arrived late from its previous flight.
CAUSES = {"AIR_SYSTEM_DELAY": "Air system", "SECURITY_DELAY": "Security", "AIRLINE_DELAY": "Airline",
          "LATE_AIRCRAFT_DELAY": "Late aircraft", "WEATHER_DELAY": "Weather"}


def _int(s):
    return int(float(s)) if s not in ("", None) else None


def _float(s):
    return float(s) if s not in ("", None) else None


def _minutes(hhmm):
    """'0930' -> minute 570 counted from midnight"""
    return int(hhmm[:2]) * 60 + int(hhmm[2:])


def build(raw, db_path, start, end):
    for f in ("airlines.csv", "airports.csv", "flights.csv"):
        if not os.path.exists(os.path.join(raw, f)):
            sys.exit(f"Cannot find {os.path.join(raw, f)}.\n"
                     "Download airlines.csv, airports.csv and flights.csv from Kaggle's "
                     "2015 Flight Delays and Cancellations into data/raw/, "
                     "or run make demo first to use the bundled sample.")
    for old in (db_path, db_path + "-journal"):   # rebuild from scratch every time, clearing leftovers from the last run
        if os.path.exists(old):
            os.remove(old)
    db = sqlite3.connect(db_path)
    for stmt in ontology.ddl():
        db.execute(stmt)

    with open(os.path.join(raw, "airlines.csv"), newline="", encoding="utf-8-sig") as f:
        db.executemany("INSERT INTO airline VALUES (?,?)",
                       [(r["IATA_CODE"], r["AIRLINE"]) for r in csv.DictReader(f)])
    with open(os.path.join(raw, "airports.csv"), newline="", encoding="utf-8-sig") as f:
        # The last column (time difference) stays empty for now; it can only be worked out after reading the flights (see below).
        db.executemany("INSERT INTO airport VALUES (?,?,?,?,?,?,?)",
                       [(r["IATA_CODE"], r["AIRPORT"], r["CITY"], r["STATE"],
                         _float(r["LATITUDE"]), _float(r["LONGITUDE"]), None)
                        for r in csv.DictReader(f)])
    airports = {r[0] for r in db.execute("SELECT code FROM airport")}

    seen = skipped_airport = duplicate = 0
    rows, tails = [], set()
    tz_votes = collections.defaultdict(collections.Counter)   # (origin, destination) -> how many times each time difference was seen
    with open(os.path.join(raw, "flights.csv"), newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            date = f"{int(r['YEAR']):04d}-{int(r['MONTH']):02d}-{int(r['DAY']):02d}"
            if not (start <= date <= end):
                continue
            seen += 1
            origin, dest = r["ORIGIN_AIRPORT"], r["DESTINATION_AIRPORT"]
            # For the whole of October 2015 (about 486,000 flights) the raw data writes airports
            # as 5-digit numeric IDs instead of three-letter codes, so they do not match
            # airports.csv. Those flights cannot link to an airport object, so we leave them
            # out and only count them. The other 11 months do not have this problem.
            if origin not in airports or dest not in airports:
                skipped_airport += 1
                continue
            hhmm = r["SCHEDULED_DEPARTURE"].zfill(4)
            arr_hhmm = r["SCHEDULED_ARRIVAL"].zfill(4) if r["SCHEDULED_ARRIVAL"] else None
            # Every time in the data is local time and there is no time zone column, but it can
            # be worked out: arrival time - departure time - scheduled flying minutes. The whole
            # hours left over (or missing) are the time difference between the two airports.
            if arr_hhmm and r["SCHEDULED_TIME"]:
                gap = (_minutes(arr_hhmm) - _minutes(hhmm) - _int(r["SCHEDULED_TIME"])) % 1440
                tz_votes[(origin, dest)][round((gap - 1440 if gap >= 720 else gap) / 60)] += 1
            tail = r["TAIL_NUMBER"] or None
            if tail:
                tails.add(tail)
            cause_minutes = {name: _int(r.get(col)) or 0 for col, name in CAUSES.items()}
            top = max(cause_minutes, key=cause_minutes.get)
            rows.append({
                "flight_id": f"{date}_{r['AIRLINE']}{r['FLIGHT_NUMBER']}_{origin}_{hhmm}",
                "date": date, "airline": r["AIRLINE"], "flight_number": r["FLIGHT_NUMBER"],
                "tail_number": tail, "origin": origin, "destination": dest,
                "sched_dep": f"{hhmm[:2]}:{hhmm[2:]}",
                "sched_arr": f"{arr_hhmm[:2]}:{arr_hhmm[2:]}" if arr_hhmm else None,
                "dep_delay": _int(r["DEPARTURE_DELAY"]), "arr_delay": _int(r["ARRIVAL_DELAY"]),
                "cancelled": _int(r["CANCELLED"]) or 0, "distance": _int(r["DISTANCE"]),
                "main_cause": top if cause_minutes[top] > 0 else None,
                "prev_flight_id": None})

    # Work out each flight's "previous leg": sort one aircraft's flights by scheduled
    # departure, and two neighbours in that list are consecutive legs.
    # Two cases are not linked: cancelled flights (they never flew), and a previous flight
    # that landed somewhere other than where this one departs (a leg is missing from the
    # data in between, so linking them would be wrong).
    by_tail = {}
    for row in rows:
        if row["tail_number"] and not row["cancelled"]:
            by_tail.setdefault(row["tail_number"], []).append(row)
    for legs in by_tail.values():
        legs.sort(key=lambda x: (x["date"], x["sched_dep"]))
        for prev, cur in zip(legs, legs[1:]):
            if prev["destination"] == cur["origin"]:
                cur["prev_flight_id"] = prev["flight_id"]

    # Work out each airport's time difference: call the busiest airport 0, then spread out
    # along the routes one airport at a time (its neighbours, their neighbours, and so on).
    traffic = collections.Counter()
    for row in rows:
        traffic[row["origin"]] += 1
        traffic[row["destination"]] += 1
    near = collections.defaultdict(list)
    for (o, d), votes in tz_votes.items():
        hours = votes.most_common(1)[0][0]          # for one route, take the time difference seen most often
        near[o].append((d, hours))
        near[d].append((o, -hours))
    tz, todo = {}, [code for code, _ in traffic.most_common(1)]
    for code in todo:
        tz[code] = 0
    while todo:
        a = todo.pop()
        for b, hours in near[a]:
            if b not in tz:
                tz[b] = tz[a] + hours
                todo.append(b)
    db.executemany("UPDATE airport SET tz_hours = ? WHERE code = ?", [(h, c) for c, h in tz.items()])

    cols = list(ontology.OBJECT_TYPES["flight"]["properties"])   # column order follows the property order in the ontology
    before = db.total_changes
    db.executemany(f"INSERT OR IGNORE INTO flight VALUES ({','.join('?' * len(cols))})",
                   [[row[c] for c in cols] for row in rows])
    loaded = db.total_changes - before
    duplicate = len(rows) - loaded
    db.executemany("INSERT INTO aircraft VALUES (?)", [(t,) for t in sorted(tails)])
    db.execute("INSERT INTO flight_alert "
               "SELECT 'A-' || flight_id, flight_id, arr_delay, ?, NULL, NULL, NULL "
               "FROM flight WHERE arr_delay >= ?", (ontology.STATUSES[0], ontology.ALERT_DELAY_MINUTES))
    db.commit()

    print(f"Date range {start} to {end}: read {seen} flights")
    print(f"  skipped {skipped_airport} with unknown airport codes, {duplicate} with a duplicate ID")
    for name, t in ontology.OBJECT_TYPES.items():
        n = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"  {t['label']:<13}{n}")
    # Integrity check: every link's foreign key must find its target. If one does not,
    # the ontology and the data disagree.
    for link in ontology.LINK_TYPES:
        pk = ontology.OBJECT_TYPES[link["to"]]["pk"]
        bad = db.execute(
            f"SELECT COUNT(*) FROM {link['from']} a WHERE a.{link['fk']} IS NOT NULL AND "
            f"NOT EXISTS (SELECT 1 FROM {link['to']} b WHERE b.{pk} = a.{link['fk']})").fetchone()[0]
        if bad:
            sys.exit(f"Link '{link['label']}': {bad} rows point to a "
                     f"{ontology.OBJECT_TYPES[link['to']]['label']} that does not exist")
    print(f"  all {len(ontology.LINK_TYPES)} links connect")
    db.close()


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=os.path.join(here, "data", "raw"))
    ap.add_argument("--db", default=os.path.join(here, "aviation.db"))
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--end", default="2015-01-07")
    a = ap.parse_args()
    build(a.raw, a.db, a.start, a.end)
