# Reading Notes: Recent Papers

Notes come from an automated full-text attempt on 15 December 2026. Items marked **(summary)** came from a model summary of a truncated page and need checking against the PDF before they are cited.

## 1. FlightSense (arXiv:2605.07364, v2 16 May 2026)

- **Authors:** Aditi J. Shelke, Renuka J. Shelke, Yash M. Kamerkar, Nitin P. Hazarani. No peer venue stated.
- **Question:** Do tail-number rotation-chain features and weather improve arrival-delay (ArrDel15) prediction, and can a deployed system add a conversational interface?
- **Data:** BTS On-Time Performance, calendar 2018, 7,206,195 raw records (7,071,464 after cleaning); NOAA GHCND weather for 10 airports.
- **Method:** XGBoost in three feature versions (11, 22, 27 features), random 80/10/10 split; AWS deployment with Streamlit and Bedrock Nova Micro.
- **Results:** Test AUC 0.732 (V1), 0.875 (V2), 0.879 (V3). Propagation features account for about 97% of the gain **(summary)**.
- **Limitations (summary):** random split does not test temporal generalization; origin weather only; small hyperparameter budget.
- **Use for us:** the closest prior work to our "previous leg" link. It shows that rotation features carry most of the predictive signal, which supports the idea that the link matters.

## 2. Blanco et al., "The structure of global delay propagation in air transport" (Transportation Research Part E, 2026)

- **Status:** not read. ScienceDirect returned HTTP 403, so title, authors and content are unverified.
- **To do:** get the paper through a university library, then check the title and authors before citing.

## 3. Building Trust in the Skies (arXiv:2604.13101, 10 April 2026)

- **Authors:** Anirudh Iyengar, Alisa Tiselska, Dumindu Samaraweera, Hong Liu. Venue not named.
- **Question:** Can an LLM plus a knowledge graph make aviation safety analytics more verifiable?
- **Data:** NTSB CAROL accident records, January 1990 to November 2025, 68,681 records.
- **Method:** LLM-built Aviation Safety Knowledge Graph in Neo4j (seven entity types), Text2Cypher, GraphRAG.
- **Results:** 205,922 entities and 137,241 relationships. The abstract claims gains over LLM-only answers but gives no accuracy numbers.
- **Limitations:** Text2Cypher can produce valid but incomplete multi-hop queries; no temporal or multimodal evidence.
- **Use for us:** the closest work that puts an aviation ontology under a knowledge graph. Its missing accuracy numbers are a gap we can avoid by reporting our own metrics.

## 4. KGAM (arXiv:2612.17372)

- **Authors:** Ameneh Naghdipour, Benno Kruit, Stefan Schlobach, Jieying Chen.
- **Note:** the arXiv ID and the submission date in the fetched text do not match. Check the paper's arXiv page before citing the date.
- **Question:** can a public, ontology-governed fault-diagnosis knowledge graph and annotated corpus be released and benchmarked?
- **Data:** public MaintNet engine logbook (6,169 records), troubleshooting manual, parts catalogue.
- **Method:** GPT-4.1-mini annotation (500 records checked by hand), ZORRO ontology, PROV-O provenance, SPARQL competency questions.
- **Results (summary):** macro-F1 0.27 on the full graph versus 0.64 on a subgraph; hallucination rate 0.02–0.18%.
- **Limitations (summary):** low F1 on bidirectional and shared-cause queries.
- **Use for us:** an example of ontology-governed knowledge graphs in maintenance, with competency questions as evaluation. We can borrow the competency-question idea for our RQ1.

## 5. AutoOntologyBench (arXiv:2611.27734)

- **Authors:** Minye Shao, Chenghao Xiao, Xingyue Zhao, Yang Long. Submitted 20 November 2026 according to the fetched text; check the date.
- **Question:** can agents build ontologies that help them solve real tasks, and do they beat other knowledge representations?
- **Data:** 19,947 tasks from 18 sources in seven domains. None is aviation.
- **Results:** RAG+Ontology 44.8% versus RAG 38.7% (+6.1 points); expert reference 57.8%.
- **Use for us:** a benchmark design for testing whether an ontology helps, which is the same question as our RQ1 and RQ3.

## 6. Zhou, "Integrating Delay-Absorption Capability into Flight Departure Delay Prediction" (arXiv:2512.08197, 9 December 2025)

- **Author:** Jianyang Zhou (George Mason University). No peer venue stated.
- **Question:** does modelling delay absorption during turnaround improve departure-delay prediction?
- **Data:** BTS On-Time Performance, June to August 2023; NOAA weather for 342 airports.
- **Method:** Stage I CatBoost predicts absorption; Stage II XGBoost predicts departure delay over 15 minutes. The previous leg is rebuilt by tail number, as in our project.
- **Results:** ROC-AUC 0.865 to 0.898. The text and Table II disagree on accuracy (0.8975 versus 0.8752) **(summary)**.
- **Limitations:** no limitations section; multi-leg rotation modelling is listed as future work.
- **Use for us:** supports the idea of a previous-leg link. Their future-work item (multi-leg rotation) is one we can address with the ontology's chain link.
