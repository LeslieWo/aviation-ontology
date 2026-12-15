"""The implementation of the three actions.

An action differs from a plain UPDATE in two ways, and these are the reason an
ontology has an "action" layer at all:
  1. Rules come first. A change that breaks a rule is rejected, with a reason.
  2. It leaves a trail. Every successful action is written to action_log:
     who, when, and the state before and after.
"""
import datetime
import json

import ontology

OPEN, IN_PROGRESS, RESOLVED = ontology.STATUSES


class Rejected(Exception):
    """The action did not pass its rule."""


def _alert(db, alert_id):
    cur = db.execute("SELECT * FROM flight_alert WHERE alert_id = ?", (alert_id,))
    row = cur.fetchone()
    if row is None:
        raise Rejected(f"No such alert: {alert_id}")
    return dict(zip([c[0] for c in cur.description], row))


def _apply(db, action, alert_id, actor, params, before, changes):
    sets = ", ".join(f"{k} = ?" for k in changes)
    db.execute(f"UPDATE flight_alert SET {sets} WHERE alert_id = ?", (*changes.values(), alert_id))
    after = {**before, **changes}
    db.execute("INSERT INTO action_log (at, actor, action, alert_id, params, before, after) "
               "VALUES (?,?,?,?,?,?,?)",
               (datetime.datetime.now().isoformat(timespec="seconds"), actor, action, alert_id,
                json.dumps(params, ensure_ascii=False), json.dumps(before, ensure_ascii=False),
                json.dumps(after, ensure_ascii=False)))
    db.commit()
    return after


def set_priority(db, alert_id, actor, priority):
    before = _alert(db, alert_id)
    if priority not in ontology.PRIORITIES:
        raise Rejected("Priority must be one of " + " / ".join(ontology.PRIORITIES))
    if before["status"] == RESOLVED:
        raise Rejected("The priority of a resolved alert can no longer be changed")
    return _apply(db, "set_priority", alert_id, actor, {"priority": priority}, before,
                  {"priority": priority})


def assign(db, alert_id, actor, assignee):
    before = _alert(db, alert_id)
    assignee = (assignee or "").strip()
    if not assignee:
        raise Rejected("The assignee cannot be empty")
    if before["status"] == RESOLVED:
        raise Rejected("A resolved alert cannot be reassigned")
    return _apply(db, "assign", alert_id, actor, {"assignee": assignee}, before,
                  {"assignee": assignee, "status": IN_PROGRESS})


def resolve(db, alert_id, actor, note):
    before = _alert(db, alert_id)
    note = (note or "").strip()
    if not note:
        raise Rejected("A resolution note is required")
    if before["status"] == RESOLVED:
        raise Rejected("This alert has already been resolved")
    if not before["assignee"]:
        raise Rejected("An alert needs an assignee before it can be resolved")
    return _apply(db, "resolve", alert_id, actor, {"note": note}, before,
                  {"resolution_note": note, "status": RESOLVED})


RUN = {"set_priority": set_priority, "assign": assign, "resolve": resolve}
assert set(RUN) == set(ontology.ACTION_TYPES), "the action lists in actions.py and ontology.py do not match"
