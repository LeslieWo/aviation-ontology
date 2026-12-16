# Operations SOP: Flight alerts

Hand-written. These are the team's own operating rules for triaging a flight
alert, written to be specific enough for an agent or a new operator to follow.
Where a number is the team's own choice rather than something read off the
code, it is marked as such.

## 1. Setting an alert's priority

An alert's priority is based on its delay, `delay_minutes` (the flight's
arrival delay). These thresholds are the team's choice; `ontology.py` only
fixes the three allowed values (High / Medium / Low), not where the lines
fall.

- **High**: delay_minutes >= 180 (3 hours or more).
- **Medium**: 90 <= delay_minutes < 180.
- **Low**: 60 <= delay_minutes < 90 (the minimum to be an alert at all; see
  [data_definitions §1](data_definitions.md)).

If the flight's `main_cause` is "Weather" and the delay is at least 90
minutes, raise the priority by one level (Medium → High), because weather
delays are more likely to cascade to the aircraft's later legs. This
escalation rule is also the team's choice.

A resolved alert's priority can no longer be changed; see
[flight_alert §3](flight_alert.md).

## 2. When and to whom to assign

Assign every High-priority alert within 15 minutes of it appearing in the
inbox, and every Medium or Low-priority alert within one hour. This target is
the team's choice; the code does not enforce a time limit, only that an
assignee must exist before resolving.

Assign to the ops staff member on duty for the alert's origin airport. If the
alert's main cause is "Late aircraft" (see
[data_definitions §3](data_definitions.md)), prefer assigning to whoever is
already handling the earlier alert on the same aircraft, since they already
have the context from walking the "Previous leg" link
(see [flight §2](flight.md)).

Assigning an alert sets its status to "In progress" automatically
(see [flight_alert §3](flight_alert.md)); there is no separate step for that.

## 3. What a resolution note must contain

A resolution note is required before an alert can be resolved
(see [flight_alert §3](flight_alert.md)). The note must state, in a short
sentence each:

1. What was done for the passengers or the flight (for example: rebooked,
   compensated, no action needed).
2. The delay's root cause, in the operator's own words, if it differs from
   `main_cause` or if `main_cause` is empty (see
   [data_definitions §3](data_definitions.md)).
3. Whether the issue is likely to recur on this aircraft's later legs that
   day (relevant when the cause is "Late aircraft").

A note of only a few words, such as "ok" or "done", does not meet this
standard, though the code accepts any non-blank text; this is a team
convention, not something `actions.py` checks.
