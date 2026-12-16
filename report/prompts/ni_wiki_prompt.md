You are working on a CS 5100 final project: an ontology for flight-delay alerts. Your task is to add an LLM wiki: a small operations knowledge base that an agent can search and cite, in the style of Palantir AIP's custom content sources. The final report is due on Gradescope on 18 December 2026 at 23:59, so push your work by 17 December 2026 at 18:00.

## Setup
1. Clone https://github.com/LeslieWo/aviation-ontology and check out the branch `final-report`. Create a new branch `llm-wiki` from it.
2. Read, in this order: `README.md`, `ontology.py`, `actions.py`, `load.py`, `report/team_plan.md`, `report/final_report/final_report.html` (sections 1.3 and "Where it fails").
3. Run `make demo` and `make test`. Both must work before you change anything.

## What to build
Create a package `wiki/` with:
1. `wiki/pages/`: Markdown pages, each with numbered sections (`## 1.`, `## 2.`).
   - Generated pages: one per object type, built by `wiki/generate.py` from `ontology.py` (properties, links, actions and their rules). Regenerate them with one command; do not edit them by hand.
   - Hand-written SOP pages: how to set an alert's priority (write clear thresholds, for example by delay length), when and to whom to assign, what a resolution note must contain.
   - Data definitions and caveats: what counts as an alert (arrival delay of 60 minutes or more), how the previous leg is derived and when it is not linked, the main-cause rule, and known problems (aircraft swaps, ordering by scheduled departure, cause codes missing below 15 minutes). Take these facts from the code and the report; do not invent new ones.
2. `wiki/search.py`: `search(query: str, k: int = 3) -> list[dict]`. Each result is a dict with `page`, `section`, `text`, `score`. Split pages by section. Rank with BM25 implemented with the Python standard library, so it runs with no installs. Optionally add an embedding ranker behind a flag, with the API key read from an environment variable and never committed.
3. `wiki/answer.py`: answers a question with an LLM, using only the top retrieved sections, and cites every claim as `[page §section]`. If nothing relevant is found, it says so instead of guessing. LLM access goes through one small adapter; provide a scripted fake model for tests.
4. Contract with the agent: your teammate Joe Zou's agent calls `wiki.search(query, k)` exactly as defined above. Keep that signature stable.

## Evaluation
Create `wiki/eval_questions.json` with 15 to 20 questions about procedures and definitions, each with the page and section that answers it. Examples: "What priority should a 4-hour delay get?", "Why might a late-aircraft alert have an on-time previous leg?", "When is a previous leg not linked?".

`wiki/eval.py` writes `report/results/wiki_eval.json` and a short `report/results/wiki_eval.md` with: retrieval hit@1 and hit@3, and the share of answers that cite the correct page and section.

## Rules
- Do not change `ontology.py`, `load.py` or `actions.py`.
- Add tests in `test_wiki.py` (generation, search ranking on a known query, citation format, fake model) and make sure `make test` still passes.
- Keep pages short and factual. Every rule in an SOP must be one the team agrees on; if you choose a threshold, say in the page that it is the team's choice.

## When you are done
1. Push branch `llm-wiki` and open a pull request into `final-report`.
2. In the pull request description, include: (a) 150 to 250 words for the report's Methodology and Results describing what you built and your evaluation numbers, and (b) two sentences describing your own contribution, for section 1.5 Team Member Contributions. Write only what you actually did.
