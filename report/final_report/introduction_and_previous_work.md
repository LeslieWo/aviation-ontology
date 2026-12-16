# 1.1 Introduction

Flight delays spread through the airline network. A late arrival can make the aircraft's next flight late, and
that flight can make the one after it late, until the delay is absorbed or the aircraft leaves the rotation.
When a flight arrives more than an hour late, an operator must decide how urgent the delay is, who should
handle it, and what was done. Today this work is usually spread across flat tables and ad hoc queries. To find
out why a flight is late, an analyst often has to join the flight to its aircraft, find that aircraft's previous
flight, and then look up that flight's cause. Each step is a separate query.

This project asks whether an **ontology**, a formal model of the objects, relations and allowed actions in a
domain, can make this reasoning explicit. We build an ontology for flight-delay alerts with five object types
(Flight, Airline, Airport, Aircraft, Flight alert), six link types, and three action types (Set priority, Assign,
Resolve). The data are the complete month of January 2015 from the US Bureau of Transportation Statistics:
469,968 flights and 28,495 alerts, for flights that arrived 60 minutes or more late. We add one derived relation,
"previous leg of the same aircraft", and use it to ask how often a late aircraft is the cause of a late flight.

The goal is to build a working ontology-based system and test what it can and cannot explain, not to beat
state-of-the-art delay predictors. The project is relevant to airline operations, where delay management
depends on tracing causes across an aircraft's rotation, and to data integration in general, where a shared
model of relations can let one interface serve several views of the same data.

# 1.2 Previous Work and Contributions

## Ontology foundations

Gruber (1993) defines an ontology as an explicit specification of a conceptualization, and argues that
ontologies should be shared through a system-independent specification. The definition is the basis for the
ontology in this project: the five object types, six link types and three actions are written down in one file,
and nothing else is hard-coded. Guarino (1998) extends this view to ontology-driven information systems, in which
the ontology shapes the interface and application logic. This is the design choice we test: the user interface
(`app.py`) follows links defined in the ontology and does not contain flight-specific code. Uschold and
Gruninger (1996) survey design principles and methods, and we use their emphasis on clear scope and
evaluation to organize our work. Noy and McGuinness (2001) give an iterative procedure for building an
ontology (scope, classes, properties, instances), which we follow.

Gruber's and Guarino's papers are older than the recent work below, and we cite them for definitions and
principles. Recent work shows how these ideas are used now. Building Trust in the Skies (2026) builds an
aviation safety knowledge graph on an aviation ontology and uses an LLM to query it. Its limitation is that it
reports no accuracy figures, which makes it hard to tell whether the ontology improves answers. KGAM (2026)
releases an aircraft-maintenance knowledge graph built on the ZORRO ontology, with competency questions and
provenance. Its strength is an explicit evaluation; its weakness is that its F1 scores are low on queries that
involve many-to-many joins. AutoOntologyBench (2026) measures whether an ontology helps agents solve tasks. It
reports a gain from adding an ontology to retrieval (44.8% versus 38.7%), but it uses no aviation tasks.

## Delay propagation through aircraft rotations

Our "previous leg" relation depends on the observation that delays are carried along an aircraft's rotation.
AhmadBeygi, Cohn, Guan and Belobaba (2008) study propagation in two US passenger networks and treat it as a
factor that schedule planning should account for. Fleurquin, Ramasco and Eguíluz (2013) study the US network
as a whole and find that long delays depend strongly on destination airports. Both studies look at the network
or the schedule. Our project looks at single aircraft chains and their causes.

Recent prediction work takes the same view. FlightSense (2026) uses tail-number rotation features (the previous
arrival delay, turnaround time, and cumulative daily aircraft delay). It reports that these features account for
most of its gain in test AUC (0.732 to 0.879). Its limitations are a random train/test split and origin-only
weather. Zhou (2025) models delay absorption during turnaround and rebuilds the previous leg by tail number, as
we do. It reports ROC-AUC between 0.865 and 0.898 and leaves multi-leg rotations for future work. Blanco et al.
(2026) report that delays spread across continents; we have not yet verified this paper's details (see
Section 2 of the reading notes).

## Gap and our contribution

The prediction papers above use rotation features to predict delay. The ontology papers use knowledge graphs
for maintenance and safety records. We found no paper that combines both: an explicit ontology of
flight-delay objects and links, where the rotation relation is a first-class link that a user can walk to
trace a cause. Our contributions are:

1. An ontology for flight-delay alerts with object types, link types and action types, defined in one file and
   used without changes by two interfaces (a table view and a map view).
2. A derived "previous leg of the same aircraft" link, with documented rules for when two flights are joined
   (cancelled flights excluded; no link when the airports do not match).
3. An analysis of one full month of real data showing that 91.7% of late-aircraft alerts with a linked previous
   leg follow a late previous leg (15 minutes or more). The same share held in the first week of January (94%).
4. A description of where the link fails: aircraft swaps, scheduled-order errors for flights more than ten hours
   late, and missing cause data for flights delayed less than 15 minutes.

Our work does not predict delays and does not claim better accuracy than the papers above. Its claim is that an
explicit ontology makes the cause of an alert traceable, and that the traceability is backed by data.
