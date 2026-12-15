"""The type layer of the ontology: what things exist in this project, how they
connect, and what you are allowed to do to them.

This is the only file that defines business concepts. Building the database
(load.py), running actions (actions.py) and serving the UI (app.py) all read
the definitions here and never hard-code a table name or a join of their own.
To add an object or a link, changing this file is enough.

How the names map to Palantir Foundry:
  OBJECT_TYPES  = Object Type    e.g. Flight
  properties    = Property       e.g. arrival delay in minutes
  LINK_TYPES    = Link Type      e.g. Flight -> origin airport
  ACTION_TYPES  = Action Type    e.g. assign an alert to someone
"""

# Alert rule: a flight whose arrival delay reaches this many minutes gets an alert.
ALERT_DELAY_MINUTES = 60

# The life of an alert, in order, and the priorities it can be given.
STATUSES = ("Open", "In progress", "Resolved")
PRIORITIES = ("High", "Medium", "Low")

# Each property is (type, description). The description starts with a short name
# (everything before the first comma, colon or parenthesis); the pages use that
# part as the property's label.
OBJECT_TYPES = {
    "airline": {
        "label": "Airline",
        "pk": "code",                         # pk = primary key, the one property that is never repeated
        "title": "name",                      # SQL expression the UI shows as this object's name
        "properties": {
            "code": ("text", "Airline code, two letters such as AA"),
            "name": ("text", "Airline name, in full"),
        },
    },
    "airport": {
        "label": "Airport",
        "pk": "code",
        "title": "code || ' ' || name",
        "properties": {
            "code": ("text", "Airport code, three letters such as JFK"),
            "name": ("text", "Airport name, in full"),
            "city": ("text", "City"),
            "state": ("text", "State"),
            "lat": ("real", "Latitude, used to place it on the map; empty when the raw data has none"),
            "lon": ("real", "Longitude"),
            "tz_hours": ("int", "Time difference in hours from the busiest airport (negative means further west). "
                                "Used to put every local time on one shared clock"),
        },
    },
    "aircraft": {
        "label": "Aircraft",
        "pk": "tail_number",
        "title": "tail_number",
        "properties": {
            "tail_number": ("text", "Tail number, the unique ID painted on an aircraft"),
        },
    },
    "flight": {
        "label": "Flight",
        "pk": "flight_id",
        "title": "airline || flight_number || ' ' || origin || '→' || destination || ' ' || date",
        # How a list of flights is sorted: by date, then by scheduled departure,
        # so the legs one aircraft flies in a day come out in order.
        # Object types without this entry are sorted by primary key.
        "order": "date, sched_dep",
        # The small line shown after the name in lists.
        "subtitle": "CASE WHEN cancelled = 1 THEN 'Cancelled' ELSE 'dep ' || sched_dep || "
                    "', arrival delay ' || COALESCE(arr_delay, '?') || ' min' END",
        "properties": {
            "flight_id": ("text", "Flight ID: date_airline and flight number_origin_scheduled departure"),
            "date": ("text", "Flight date"),
            "airline": ("text", "Operating airline code"),
            "flight_number": ("text", "Flight number"),
            "tail_number": ("text", "Tail number of the operating aircraft, may be empty"),
            "origin": ("text", "Origin airport code"),
            "destination": ("text", "Destination airport code"),
            "sched_dep": ("text", "Scheduled departure time, HH:MM in the origin airport's local time"),
            "sched_arr": ("text", "Scheduled arrival time, HH:MM in the destination airport's local time"),
            "dep_delay": ("int", "Departure delay in minutes, negative means early"),
            "arr_delay": ("int", "Arrival delay in minutes, negative means early"),
            "cancelled": ("int", "Cancelled flag, 1 = cancelled"),
            "distance": ("int", "Distance in miles"),
            "main_cause": ("text", "Main delay cause: the largest of the five delay categories in the data"),
            "prev_flight_id": ("text", "Previous leg ID, the flight this aircraft flew just before; empty if none is found"),
        },
    },
    "flight_alert": {
        "label": "Flight alert",
        "pk": "alert_id",
        "title": "'Delayed ' || delay_minutes || ' min'",
        "subtitle": "status",
        "properties": {
            "alert_id": ("text", "Alert ID: A- followed by the flight ID"),
            "flight_id": ("text", "Flight ID of the flight this alert is about"),
            "delay_minutes": ("int", "Arrival delay in minutes"),
            "status": ("text", "Status: " + " / ".join(STATUSES)),
            "priority": ("text", "Priority: " + " / ".join(PRIORITIES) + ", empty until set"),
            "assignee": ("text", "Assignee, empty until assigned"),
            "resolution_note": ("text", "Resolution note"),
        },
    },
}

# A link = "the fk property of the `from` object holds the primary key of the `to` object".
# (fk = foreign key: a property whose value is some other object's primary key.)
# `label` is what the link is called looking from `from`; `reverse_label` is what
# it is called looking back from `to`.
LINK_TYPES = [
    {"from": "flight", "fk": "origin", "to": "airport",
     "label": "Origin airport", "reverse_label": "Flights departing here"},
    {"from": "flight", "fk": "destination", "to": "airport",
     "label": "Destination airport", "reverse_label": "Flights arriving here"},
    {"from": "flight", "fk": "airline", "to": "airline",
     "label": "Operating airline", "reverse_label": "Flights operated"},
    {"from": "flight", "fk": "tail_number", "to": "aircraft",
     "label": "Operating aircraft", "reverse_label": "Flights flown by this aircraft"},
    {"from": "flight_alert", "fk": "flight_id", "to": "flight",
     "label": "Flight", "reverse_label": "Alerts for this flight"},
    # Both ends of this link are flights (an object type linking to itself, which
    # Foundry also allows). How "previous leg" is worked out is in load.py: same
    # aircraft, the flight right before this one by scheduled departure, and it
    # must have landed at the airport this one departs from.
    {"from": "flight", "fk": "prev_flight_id", "to": "flight",
     "label": "Previous leg of the same aircraft", "reverse_label": "Next leg of the same aircraft"},
]

# An action = a change a user may make to an object, guarded by a rule.
# The rules are implemented in actions.py.
# In `params`, a hint written as "A / B / C" means "pick one of these".
ACTION_TYPES = {
    "set_priority": {
        "label": "Set priority",
        "on": "flight_alert",
        "params": {"priority": " / ".join(PRIORITIES)},
        "rule": "The priority of a resolved alert can no longer be changed",
    },
    "assign": {
        "label": "Assign",
        "on": "flight_alert",
        "params": {"assignee": "Assignee name"},
        "rule": "A resolved alert cannot be reassigned; assigning sets the status to " + STATUSES[1],
    },
    "resolve": {
        "label": "Resolve",
        "on": "flight_alert",
        "params": {"note": "Resolution note, required"},
        "rule": "An alert needs an assignee before it can be resolved; resolving sets the status to " + STATUSES[2],
    },
}


def ddl():
    """Generate the CREATE TABLE statements from the definitions above.
    (DDL = the SQL that defines tables.) The table layout is not written down
    a second time anywhere, so it cannot drift away from the ontology."""
    out = []
    for name, t in OBJECT_TYPES.items():
        cols = []
        for prop, (typ, _desc) in t["properties"].items():
            sql_type = {"int": "INTEGER", "real": "REAL"}.get(typ, "TEXT")   # real = a number with decimals
            cols.append(f"{prop} {sql_type}" + (" PRIMARY KEY" if prop == t["pk"] else ""))
        out.append(f"CREATE TABLE {name} ({', '.join(cols)})")
    for link in LINK_TYPES:   # index every column a link walks along, so following links in the UI is fast
        out.append(f"CREATE INDEX ix_{link['from']}_{link['fk']} ON {link['from']}({link['fk']})")
    out.append("CREATE TABLE action_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, "
               "actor TEXT, action TEXT, alert_id TEXT, params TEXT, before TEXT, after TEXT)")
    return out
