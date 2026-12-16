# Data definitions and caveats

Hand-written. These facts are taken from `ontology.py` and `load.py`, and from
the final report's Methodology and "Where it fails" sections. Nothing here is
invented.

## 1. What counts as an alert

A flight becomes a flight alert when its arrival delay (`arr_delay`) is 60
minutes or more (`ontology.ALERT_DELAY_MINUTES`). This is a fixed rule, not a
per-flight judgment call: every flight meeting it gets exactly one alert, and
no flight under 60 minutes late does, however disruptive it was in other
ways (for example a cancellation).

## 2. How the previous leg is derived

For a given flight, its "previous leg" is the same aircraft's flight that
ran right before it, found by sorting that aircraft's flights by **scheduled**
(not actual) departure time and date, and taking the one just before it in
that order.

Two cases are deliberately left unlinked:

- The earlier flight was cancelled (it never actually flew, so it cannot be
  the real previous leg).
- The earlier flight landed somewhere other than where this flight departs
  from. This means a leg is missing from the data in between; forcing a link
  across the gap would point to the wrong flight.

In January 2015, 446,656 of 469,968 flights (95.0%) received a linked
previous leg.

## 3. The main-cause rule

A flight's `main_cause` is whichever of the five delay categories (air
system, security, airline, late aircraft, weather) has the most delay
minutes for that flight. "Late aircraft" as a cause means the aircraft itself
arrived late from its own previous flight, which is a different fact from
whether that previous flight is *linked* in the ontology (see §2 above);
a flight can have "Late aircraft" as its cause with no previous leg linked,
if the gap in §2 applies.

The raw data only reports cause minutes for flights that arrived at least 15
minutes late (see §6 below), so `main_cause` is empty for every flight
delayed less than 15 minutes.

## 4. Known problem: aircraft swaps

In January 2015, 13,879 alerts have "Late aircraft" as their main cause;
13,231 of those have a linked previous leg. Of those, 12,132 (91.7%) were
delayed 15+ minutes, 808 (6.1%) arrived less than 15 minutes late, and 291
(2.2%) have no arrival delay recorded, so it is unknown whether they were
late. For the 808, a likely cause: the airline swapped the physical aircraft at the gate. The
tail number recorded in the data is the aircraft that actually flew, but the
"late aircraft" cause code reflects the aircraft operations was originally
waiting on, which may have been a different plane with a different tail
number. The link therefore quietly points at the wrong aircraft in these
cases; there is no way to detect this from the data alone.

## 5. Known problem: ordering by scheduled departure

An aircraft's flights are sorted by **scheduled**, not actual, departure time
to find the previous leg (see §2). For a flight that ran more than about ten
hours late, its real departure order can differ from the scheduled order, so
the "previous leg" found this way may not be the flight that actually
preceded it in the aircraft's real rotation that day.

## 6. Known problem: missing cause codes below 15 minutes

The delay-cause columns in the raw data (and therefore `main_cause`) are only
populated for flights that arrived 15 minutes late or more. A flight delayed
by, say, 10 minutes has no cause recorded at all, even though every alert
itself requires at least 60 minutes of delay (see §1) — so this gap only
matters for non-alert flights that other alerts' previous-leg chains pass
through.
