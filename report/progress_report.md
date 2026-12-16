# Project Progress Report

**Course:** CS 5100, Foundations of Artificial Intelligence (Fall 2026, Prof. Nadim Saad)
**Project:** An Ontology-Based Model of Flight Delay Alerts
**Team members:** Siyuan (Ash) Liang, Joe Zou, Ni Li
**Repository:** https://github.com/LeslieWo/aviation-ontology

## 1. Progress so far

| Area | Status | Evidence |
|---|---|---|
| Ontology definition | Done: 5 object types, 6 link types, 3 action types | `ontology.py` |
| Data loading | Done: Kaggle data for the first week of January 2015, loaded into SQLite | `load.py`, `aviation.db` |
| Derived link | Done: "previous leg of the same aircraft" (101,342 of 109,911 flights have one) | `load.py` |
| Action rules | Done: rules checked before any change; every change written to an audit log | `actions.py` |
| User interface | Done: table view and a map sandbox, both reading one API | `app.py`, `web/` |
| Tests | Done: `make test` passes (all 6 links connect) | `test_ontology.py` |
| Descriptive analysis | Done for the first week (figures below) | `report/make_figures.py` |
| Literature review | Started: core ontology and delay-propagation papers identified | see Section 4 |

## 2. Key numbers (first week of January 2015)

- 109,911 flights; 2,620 cancelled; 4,203 aircraft; 12,615 alerts (all open).
- Alert causes: Late aircraft 6,617 (52%), Airline 3,172, Air system 2,225, Weather 590, Security 11.
- Of the 6,370 "Late aircraft" alerts that have a previous leg, 5,971 (94%) have a previous leg that arrived 15 minutes or more late.
- Alert delays run from 60 to 1,384 minutes; 8,510 alerts fall in the 60 to 119 minute band.
- Origin airports with the most alerts: ORD (1,238), DEN (896), DFW (860).

## 3. Figures

- Figure 1: alerts by main delay cause (`report/figures/fig1_alert_causes.png`)
- Figure 2: distribution of alert delays (`report/figures/fig2_delay_hist.png`)
- Figure 3: alerts by origin airport (`report/figures/fig3_alerts_by_airport.png`)
- Figure 4: previous-leg check for Late aircraft alerts (`report/figures/fig4_previous_leg.png`)
- Figure 5: alerts and mean delay by airline (`report/figures/fig5_airlines.png`)
- Figure 6: the ontology diagram (`report/figures/fig6_ontology.png`)

## 4. Literature so far

Read in abstract or excerpt form only; full reading is planned for the next two weeks. Authors of the recent papers have not been verified.

- Gruber (1993), *A Translation Approach to Portable Ontology Specifications*, Knowledge Acquisition 5(2), DOI 10.1006/knac.1993.1008. Definition of an ontology.
- Guarino (1998), *Formal Ontology and Information Systems*, FOIS'98, pp. 3–15. Ontology-driven information systems.
- Uschold and Gruninger (1996), *Ontologies: Principles, Methods and Applications*, Knowledge Engineering Review 11(2), DOI 10.1017/S0269888900007797. Design principles and methods.
- Noy and McGuinness (2001), *Ontology Development 101*, Stanford SMI-2001-0880. Iterative ontology development.
- AhmadBeygi, Cohn, Guan and Belobaba (2008), *Analysis of the Potential for Delay Propagation in Passenger Airline Networks*, Journal of Air Transport Management 14(5):221–236. Delay propagation through aircraft rotations.
- Fleurquin, Ramasco and Eguíluz (2013), *Characterization of delay propagation in the US air transportation network*, arXiv:1304.2528. Network view of propagation.
- Li et al. (2024), *Transportation Research Part E*: review of flight delay propagation modelling (to be read in full).
- Recent work (2025–2026), added for the final report:
- FlightSense (2026), arXiv:2605.07364, rotation-chain propagation features for flight delay prediction. https://arxiv.org/pdf/2605.07364
- Blanco et al. (2026), "The structure of global delay propagation in air transport", Transportation Research Part E. https://www.sciencedirect.com/science/article/pii/S1366554526000281
- Building Trust in the Skies (2026), arXiv:2604.13101, LLM-built aviation safety knowledge graph on an aviation ontology. https://arxiv.org/pdf/2604.13101
- KGAM (2026), arXiv:2612.17372, aircraft maintenance dataset with an ontology-based fault knowledge graph. https://arxiv.org/pdf/2612.17372
- AutoOntologyBench (2026), arXiv:2611.27734, benchmark for agentic knowledge engineering. https://arxiv.org/pdf/2611.27734
- Integrating Delay-Absorption Capability into Flight Departure Delay Prediction (2025), arXiv:2512.08197. https://arxiv.org/pdf/2512.08197

## 5. Problems and open questions

- **One week of data.** The results may depend on that week. Next step: load a second period, for example March 2015 (`make load START=2015-03-01 END=2015-03-31`).
- **Aircraft identity.** Tail numbers are the aircraft that flew. When an airline swaps planes at the last minute, the "previous leg" can be a different aircraft from the one being waited for. About one in ten "Late aircraft" alerts has no clear late previous leg for this reason.
- **Order of flights.** Flights on one aircraft are ordered by scheduled departure. For flights that ran more than ten hours late, the real order can differ.
- **Missing cause data.** The main delay cause is only recorded for flights that arrived 15 minutes late or more.

## 6. Plan for the remaining weeks

1. Read the core papers in full and fill Section 4 of the final report with what each contributes.
2. Compare our previous-leg result (94%) with the propagation findings in AhmadBeygi et al. (2008) and Fleurquin et al. (2013).
3. Load a second month and check whether the shares in Figures 1 and 4 stay similar.
4. Write the final report (5 pages maximum, excluding references) and submit with the code on Gradescope by 18 December 2026, 11:59 PM.
