# Wiki evaluation with a real LLM

- Model requested: `sonnet`; served: `claude-sonnet-5-5`
- Called through the Claude Code CLI (`claude -p`) with no tools, no MCP servers and our own system prompt.
- Run: 2026-12-16T00:50:25. Cost reported by the CLI: $0.1364.
- The answer() safety net that appends missing citations was off, so the citation numbers are the model's own.

| Measure | Value |
|---|---|
| Questions | 20 |
| Retrieval hit@3 (the model saw the right section) | 100% |
| Answers citing the expected section | 100% |
| Answers with at least one citation | 100% |
| Answers citing a section they were not given | 0 |
| Answers saying the wiki does not cover it | 0 |

## Answers

**Q1. What priority should a 4-hour delay get?** (expected sop §1. Setting an alert's priority; cited expected: yes)

> A 4-hour delay is 240 minutes, which meets the High threshold of delay_minutes >= 180, so the alert should be set to High [sop §1. Setting an alert's priority]. High is the top of the three allowed values, so a "Weather" main cause would not change the result [sop §1. Setting an alert's priority]. A resolved alert's priority can no longer be changed [sop §1. Setting an alert's priority].

**Q2. How much extra priority does a weather delay get?** (expected sop §1. Setting an alert's priority; cited expected: yes)

> A weather delay of at least 90 minutes raises the alert's priority by one level (for example, Medium → High) when the flight's `main_cause` is "Weather"; this escalation is the team's choice, made because weather delays are more likely to cascade to the aircraft's later legs [sop §1. Setting an alert's priority]. A resolved alert's priority can no longer be changed [sop §1. Setting an alert's priority].

**Q3. How long do I have to assign a high-priority alert?** (expected sop §2. When and to whom to assign; cited expected: yes)

> Assign a High-priority alert within 15 minutes of it appearing in the inbox [sop §2. When and to whom to assign]. This target is the team's choice; the code does not enforce a time limit, only that an assignee must exist before the alert can be resolved [sop §2. When and to whom to assign].

**Q4. Who should a late-aircraft alert be assigned to?** (expected sop §2. When and to whom to assign; cited expected: yes)

> A late-aircraft alert should preferably go to whoever is already handling the earlier alert on the same aircraft, since they have the context from following the "Previous leg" link; otherwise, the general rule is to assign to the ops staff member on duty for the alert's origin airport [sop §2. When and to whom to assign]. Be aware that the previous-leg link can point at the wrong aircraft after a gate swap: in January 2015, 808 (6.1%) of 13,231 linked late-aircraft alerts had a previous leg arriving less than 15 minutes late, likely for this reason, and the data alone cannot detect it [data_definitions §4. Known problem: aircraft swaps].

**Q5. What three things must a resolution note mention?** (expected sop §3. What a resolution note must contain; cited expected: yes)

> A resolution note must state, in a short sentence each, (1) what was done for the passengers or the flight (for example, rebooked, compensated, or no action needed); (2) the delay's root cause in the operator's own words, if it differs from `main_cause` or if `main_cause` is empty; and (3) whether the issue is likely to recur on the aircraft's later legs that day (relevant when the cause is "Late aircraft") [sop §3. What a resolution note must contain].

**Q6. Is writing just 'done' an acceptable resolution note?** (expected sop §3. What a resolution note must contain; cited expected: yes)

> No, a note of just "done" does not meet the standard: the note must state in short sentences what was done for the passengers or flight, the root cause (if it differs from `main_cause` or `main_cause` is empty), and whether the issue is likely to recur on the aircraft's later legs that day [sop §3. What a resolution note must contain]. The code will still accept it, since it takes any non-blank text, but this is a team convention that `actions.py` does not check [sop §3. What a resolution note must contain].

**Q7. What counts as a flight alert?** (expected data_definitions §1. What counts as an alert; cited expected: yes)

> A flight becomes a flight alert when its arrival delay (`arr_delay`) is 60 minutes or more (`ontology.ALERT_DELAY_MINUTES`), and every such flight gets exactly one alert [data_definitions §1. What counts as an alert]. This is a fixed rule rather than a per-flight judgment call, so no flight under 60 minutes late gets an alert, even if it was disruptive in other ways, such as a cancellation [data_definitions §1. What counts as an alert].

**Q8. How many minutes of arrival delay triggers an alert?** (expected data_definitions §1. What counts as an alert; cited expected: yes)

> A flight becomes an alert when its arrival delay is 60 minutes or more, and no flight under 60 minutes late gets one, even if it was disrupted in other ways, such as a cancellation [data_definitions §1. What counts as an alert].

**Q9. How is a flight's previous leg found?** (expected data_definitions §2. How the previous leg is derived; cited expected: yes)

> An aircraft's flights are sorted by scheduled (not actual) departure time and date, and the previous leg is the one just before the flight in that order, with no link made if that earlier flight was cancelled or landed somewhere other than where this flight departs from [data_definitions §2. How the previous leg is derived]. For a flight that ran more than about ten hours late, real departure order can differ from scheduled order, so the leg found this way may not be the one that actually preceded it [data_definitions §5. Known problem: ordering by scheduled departure].

**Q10. When is a previous leg not linked?** (expected data_definitions §2. How the previous leg is derived; cited expected: yes)

> A previous leg is left unlinked when the earlier flight was cancelled, since it never flew and so cannot be the real previous leg [data_definitions §2. How the previous leg is derived]. It is also left unlinked when the earlier flight landed somewhere other than where this flight departs from, because a leg is missing from the data and forcing a link would point to the wrong flight [data_definitions §2. How the previous leg is derived].

**Q11. What is a flight's main delay cause?** (expected data_definitions §3. The main-cause rule; cited expected: yes)

> A flight's `main_cause` is whichever of the five delay categories (air system, security, airline, late aircraft, weather) has the most delay minutes for that flight [data_definitions §3. The main-cause rule]. It is empty for flights that arrived less than 15 minutes late, because the raw data only reports cause minutes from 15 minutes up [data_definitions §6. Known problem: missing cause codes below 15 minutes]. A "Late aircraft" cause means the aircraft arrived late from its previous flight, which can be true even when no previous leg is linked [data_definitions §3. The main-cause rule].

**Q12. Why might a late-aircraft alert have an on-time previous leg? Could an aircraft swap at the gate explain it?** (expected data_definitions §4. Known problem: aircraft swaps; cited expected: yes)

> Yes, an aircraft swap at the gate is a likely explanation: the linked tail number is the aircraft that actually flew, while the "late aircraft" code reflects the aircraft operations was originally waiting on, which may have been a different plane, so the link can point at the wrong one [data_definitions §4. Known problem: aircraft swaps]. In January 2015, 808 of 13,231 late-aircraft alerts with a linked previous leg (6.1%) had a previous leg that arrived less than 15 minutes late [data_definitions §4. Known problem: aircraft swaps]. You can't confirm a swap for any particular alert, because there is no way to detect it from the data alone [data_definitions §4. Known problem: aircraft swaps].

**Q13. Why can the previous-leg order be wrong for flights that ran very late?** (expected data_definitions §5. Known problem: ordering by scheduled departure; cited expected: yes)

> Previous legs are found by sorting an aircraft's flights by scheduled, not actual, departure time, so for a flight that ran more than about ten hours late, the real departure order can differ from the scheduled order [data_definitions §5. Known problem: ordering by scheduled departure]. As a result, the "previous leg" found this way may not be the flight that actually preceded it in the aircraft's rotation that day [data_definitions §5. Known problem: ordering by scheduled departure].

**Q14. Why does main_cause stay empty for flights delayed less than 15 minutes?** (expected data_definitions §6. Known problem: missing cause codes below 15 minutes; cited expected: yes)

> The raw data only fills the delay-cause columns, and therefore `main_cause`, for flights that arrived 15 minutes late or more, so a flight delayed by less than that has no cause recorded at all [data_definitions §6. Known problem: missing cause codes below 15 minutes] [data_definitions §3. The main-cause rule]. The sections given don't say why the raw data is limited to that threshold.

**Q15. What actions can be performed on a flight alert?** (expected flight_alert §3. Actions and rules; cited expected: yes)

> Three actions can be performed on a flight alert: **Set priority** (not allowed once the alert is resolved), **Assign** (a resolved alert can't be reassigned, and assigning sets the status to In progress), and **Resolve** (requires an assignee first and sets the status to Resolved) [flight_alert §3. Actions and rules]. Resolving also requires a resolution note stating what was done, the root cause if it differs from `main_cause` or that field is empty, and whether the issue is likely to recur on later legs that day [sop §3. What a resolution note must contain].

**Q16. Can a resolved alert's priority still be changed?** (expected flight_alert §3. Actions and rules; cited expected: yes)

> No, a resolved alert's priority can no longer be changed [flight_alert §3. Actions and rules] [sop §1. Setting an alert's priority].

**Q17. What does assigning an alert do to its status?** (expected flight_alert §3. Actions and rules; cited expected: yes)

> Assigning an alert sets its status to "In progress" automatically, so there is no separate step for that [sop §2. When and to whom to assign] [flight_alert §3. Actions and rules]. A resolved alert cannot be reassigned [flight_alert §3. Actions and rules].

**Q18. Which link connects a flight to its previous leg and its next leg?** (expected flight §2. Links; cited expected: yes)

> A flight connects to its previous leg through the **Previous leg of the same aircraft** link and to its next leg through the **Next leg of the same aircraft** link, both of which point to a Flight [flight §2. Links].

**Q19. What properties does an airport object have?** (expected airport §1. Properties; cited expected: yes)

> An airport object has code (the primary key, a three-letter code such as JFK), name (in full), city and state [airport §1. Properties]. It also has lat (used to place it on the map, empty when the raw data has none), lon, and tz_hours (the time difference in hours from the busiest airport, negative meaning further west, used to put local times on one shared clock) [airport §1. Properties].

**Q20. What is an aircraft object's primary key?** (expected aircraft §1. Properties; cited expected: yes)

> The primary key of an aircraft object is **tail_number** (text), the unique ID painted on an aircraft [aircraft §1. Properties].

