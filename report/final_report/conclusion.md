# 1.4 Conclusion

This project built an ontology for flight-delay alerts and tested it on real operating data. The domain has
five object types (Flight, Airline, Airport, Aircraft, Flight alert), six link types, and three action types
(Set priority, Assign, Resolve). The data are the complete month of January 2015 from the US Bureau of
Transportation Statistics: 469,968 flights, 11,982 cancelled, and 28,495 alerts raised for flights that
arrived 60 minutes or more late.

The main approach was to put the domain's relations into the ontology so that the user interface does not
need domain-specific code. A derived link, "previous leg of the same aircraft", connects each flight to the
flight before it on the same aircraft when the two are consistent. Actions check rules before they change
data and write every change to an audit log.

**Main results.** Almost half of the alerts (13,879 of 28,495, 48.7%) are coded "Late aircraft". Of the
13,231 of those that have a linked previous leg, 12,132 (91.7%) arrived 15 minutes or more late. The same
pattern held in the first week of January (94%), so the result is not an artefact of one short period.
This supports the view that a large share of delay is carried from one flight to the next along an
aircraft's rotation. Recent work on rotation-chain features (FlightSense, 2026) and turnaround absorption
(Zhou, 2025) reports similar mechanisms, which we treat as corroborating context rather than a formal test.

**What the project does not show.** We did not build a predictive model, so we make no claim about
accuracy, and the ontology's usefulness is argued from its structure and from the link-walking exercise,
not measured against users. Aircraft are identified by tail number, which can hide last-minute swaps; about
8% of late-aircraft alerts have a previous leg that was not late, and some of these may be such swaps.
Flights are ordered by scheduled departure, which is unreliable for flights more than ten hours late.

**Future work.**
1. Test the link against more periods (other months or the full year) and report whether the 92% share holds.
2. Model multi-leg rotations explicitly, as Zhou (2025) proposes, and measure how far a delay travels along a chain.
3. Add a weather object and test whether it explains the remaining 8% that the rotation link does not.
4. Evaluate the ontology with competency questions, as in the KGAM work, and with an agent benchmark in the style of
   AutoOntologyBench, measuring whether the ontology improves answers to operational questions.
5. Compare our network-level propagation view with Fleurquin et al. (2013) and Blanco et al. (2026).

**Methodological lesson.** Defining relations once, in one file, let the same data support a table view and a
map view without changes to the interface code. This is the main practical argument for an ontology in this
domain.

<!-- Team member contributions (1.5) are not yet written. Fill in once team members are confirmed. -->
