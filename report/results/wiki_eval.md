# Wiki evaluation results

Questions: 20

| Metric | Value |
|---|---|
| Retrieval hit@1 | 75% |
| Retrieval hit@3 | 100% |
| Answers citing the correct page and section | 100% |

| # | Question | Expected | hit@1 | hit@3 | Cited correctly |
|---|---|---|---|---|---|
| 1 | What priority should a 4-hour delay get? | sop §1. Setting an alert's priority | yes | yes | yes |
| 2 | How much extra priority does a weather delay get? | sop §1. Setting an alert's priority | yes | yes | yes |
| 3 | How long do I have to assign a high-priority alert? | sop §2. When and to whom to assign | yes | yes | yes |
| 4 | Who should a late-aircraft alert be assigned to? | sop §2. When and to whom to assign | no | yes | yes |
| 5 | What three things must a resolution note mention? | sop §3. What a resolution note must contain | yes | yes | yes |
| 6 | Is writing just 'done' an acceptable resolution note? | sop §3. What a resolution note must contain | yes | yes | yes |
| 7 | What counts as a flight alert? | data_definitions §1. What counts as an alert | yes | yes | yes |
| 8 | How many minutes of arrival delay triggers an alert? | data_definitions §1. What counts as an alert | yes | yes | yes |
| 9 | How is a flight's previous leg found? | data_definitions §2. How the previous leg is derived | no | yes | yes |
| 10 | When is a previous leg not linked? | data_definitions §2. How the previous leg is derived | no | yes | yes |
| 11 | What is a flight's main delay cause? | data_definitions §3. The main-cause rule | yes | yes | yes |
| 12 | Why might a late-aircraft alert have an on-time previous leg? Could an aircraft swap at the gate explain it? | data_definitions §4. Known problem: aircraft swaps | yes | yes | yes |
| 13 | Why can the previous-leg order be wrong for flights that ran very late? | data_definitions §5. Known problem: ordering by scheduled departure | yes | yes | yes |
| 14 | Why does main_cause stay empty for flights delayed less than 15 minutes? | data_definitions §6. Known problem: missing cause codes below 15 minutes | no | yes | yes |
| 15 | What actions can be performed on a flight alert? | flight_alert §3. Actions and rules | no | yes | yes |
| 16 | Can a resolved alert's priority still be changed? | flight_alert §3. Actions and rules | yes | yes | yes |
| 17 | What does assigning an alert do to its status? | flight_alert §3. Actions and rules | yes | yes | yes |
| 18 | Which link connects a flight to its previous leg and its next leg? | flight §2. Links | yes | yes | yes |
| 19 | What properties does an airport object have? | airport §1. Properties | yes | yes | yes |
| 20 | What is an aircraft object's primary key? | aircraft §1. Properties | yes | yes | yes |

## Where retrieval misses (hit@1)

All 5 misses below still have the expected section in the top 3 (hit@3 = 100%) and the answer still cites the right source (see the columns above). BM25 scores purely on shared words, with no notion of topic: a wrong top-ranked section usually shares several query words with the right one, which is what pulls it above it.

- Q4 "Who should a late-aircraft alert be assigned to?" ranked **flight_alert §1. Properties** first instead of sop §2. When and to whom to assign. Query words shared with the wrong section: ['alert', 'assigned']. Shared with the right one: ['aircraft', 'alert', 'late'].
- Q9 "How is a flight's previous leg found?" ranked **data_definitions §5. Known problem: ordering by scheduled departure** first instead of data_definitions §2. How the previous leg is derived. Query words shared with the wrong section: ['flight', 'found', 'leg', 'previous']. Shared with the right one: ['flight', 'found', 'leg', 'previous'].
- Q10 "When is a previous leg not linked?" ranked **data_definitions §4. Known problem: aircraft swaps** first instead of data_definitions §2. How the previous leg is derived. Query words shared with the wrong section: ['leg', 'linked', 'previous']. Shared with the right one: ['leg', 'linked', 'previous'].
- Q14 "Why does main_cause stay empty for flights delayed less than 15 minutes?" ranked **data_definitions §3. The main-cause rule** first instead of data_definitions §6. Known problem: missing cause codes below 15 minutes. Query words shared with the wrong section: ['15', 'cause', 'delayed', 'empty', 'flight', 'less', 'main', 'minute']. Shared with the right one: ['15', 'cause', 'delayed', 'flight', 'main', 'minute'].
- Q15 "What actions can be performed on a flight alert?" ranked **sop §3. What a resolution note must contain** first instead of flight_alert §3. Actions and rules. Query words shared with the wrong section: ['action', 'alert', 'flight']. Shared with the right one: ['action', 'alert'].

