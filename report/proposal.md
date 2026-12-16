# Project Proposal: An Ontology-Based Model of Flight Delay Alerts

**Course:** CS 5100, Foundations of Artificial Intelligence (Fall 2026, Prof. Nadim Saad)
**Team members:** Siyuan (Ash) Liang, Joe Zou, Ni Li
**Repository:** https://github.com/LeslieWo/aviation-ontology

## 1. Goal

Build an ontology of the flight-delay domain, implement it as a working system, and test whether the
ontology lets a user answer delay-cause questions by walking links instead of writing joins.
The concrete problem: when a flight arrives 60 minutes or more late, the operator must triage an alert,
decide its priority, assign someone to it, and record how it was resolved.

## 2. Why this matters

Delay data is usually stored as flat tables. Explaining one delay often needs a chain of queries:
the flight, its aircraft, the aircraft's previous flight, and that flight's delay cause. Airline
operations work this way, and so do many data-integration projects. An ontology that encodes these
relations directly could make the chain explicit, and could make the rules for acting on an alert
explicit as well. The method is based on the Foundry-style ontology pattern (objects, links, actions).

## 3. What we will build

| Component | Content |
|---|---|
| Ontology | 5 object types (Flight, Airline, Airport, Aircraft, Flight alert), 6 link types, 3 action types (Set priority, Assign, Resolve) |
| Data | Kaggle 2015 US flight delay data, first week of January 2015 (about 110,000 flights) |
| Derived objects | Aircraft (each tail number) and alerts (each flight with arrival delay of 60 minutes or more) |
| Derived link | "Previous leg of the same aircraft": the flight before this one on the same aircraft, if the two connect |
| System | Python standard library only; a table view and a map sandbox that read the same API |

## 4. Research questions

1. **RQ1 (modelling):** Can the ontology express the delay-alert domain with a small, fixed set of object and link types?
2. **RQ2 (explanation):** For what share of "Late aircraft" alerts does the previous leg of the same aircraft also arrive late? Does this match what the delay-propagation literature reports?
3. **RQ3 (rules):** Do action rules stop invalid updates (for example, resolving an alert that has no assignee) without changing the data, and leave an audit trail?

## 5. Methodology

- **Ontology design:** follow Noy and McGuinness's iterative method: scope, concepts, properties, instances.
  Definitions follow Gruber's view of an ontology as an explicit specification of a conceptualization.
- **Data pipeline:** load raw CSVs into SQLite; derive aircraft, alerts and previous-leg links with a documented rule.
- **Evaluation:**
  - Descriptive statistics over the whole week (alert causes, delay distribution, airports, airlines).
  - Consistency checks: every link connects, rules reject invalid actions, tests pass.
  - Propagation check (RQ2) against the published findings on rotation-based delay propagation.
- **Limitations we already know:** one week of data; aircraft identity is the tail number, which can change
  when an airline swaps planes; scheduled departure order is used, which fails for flights delayed over ten hours.

## 6. Related work to be covered (abstracts only so far; read in full before citing)

- Ontology foundations: Gruber (1993), Guarino (1998), Uschold and Gruninger (1996), Noy and McGuinness (2001).
- Delay propagation through aircraft rotations: AhmadBeygi et al. (2008); Fleurquin, Ramasco and Eguíluz (2013, arXiv:1304.2528).
- Aviation ontologies: NASA ATM ontology work by Keller (checked in one search only; the exact year needs confirming).
- Survey of flight-delay propagation modelling: Li et al. (2024, *Transportation Research Part E*); to be read in full.
- Recent work (2025–2026), added for the final report:
- FlightSense (2026), arXiv:2605.07364, rotation-chain propagation features for flight delay prediction. https://arxiv.org/pdf/2605.07364
- Blanco et al. (2026), "The structure of global delay propagation in air transport", Transportation Research Part E. https://www.sciencedirect.com/science/article/pii/S1366554526000281
- Building Trust in the Skies (2026), arXiv:2604.13101, LLM-built aviation safety knowledge graph on an aviation ontology. https://arxiv.org/pdf/2604.13101
- KGAM (2026), arXiv:2612.17372, aircraft maintenance dataset with an ontology-based fault knowledge graph. https://arxiv.org/pdf/2612.17372
- AutoOntologyBench (2026), arXiv:2611.27734, benchmark for agentic knowledge engineering. https://arxiv.org/pdf/2611.27734
- Integrating Delay-Absorption Capability into Flight Departure Delay Prediction (2025), arXiv:2512.08197. https://arxiv.org/pdf/2512.08197

## 7. Expected contributions

- A working aviation ontology with documented object types, links and action rules.
- A reproducible derivation of the "previous leg" link and an estimate of how often it explains "Late aircraft" alerts.
- Figures and tables that show the delay-cause structure of one real operating week.

## 8. Timeline (to 18 December 2026)

| Dates | Work |
|---|---|
| Weeks 1 to 2 | Finish literature review, read the core papers in full |
| Week 3 | Add evaluation (RQ2 comparison with published propagation results) |
| Week 4 | Write final report (5 pages maximum, excluding references); finalize code and results |
| 18 Dec 2026 | Submit report and code on Gradescope, 11:59 PM |
