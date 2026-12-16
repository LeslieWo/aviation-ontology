You are working on a CS 5100 final project: an ontology for flight-delay alerts. Your task is to add an LLM agent that explains delay alerts by calling the ontology as tools. The final report is due on Gradescope on 18 December 2026 at 23:59, so push your work by 17 December 2026 at 18:00.

## Setup
1. Clone https://github.com/LeslieWo/aviation-ontology and check out the branch `final-report`. Create a new branch `agent` from it.
2. Read, in this order: `README.md`, `ontology.py`, `actions.py`, `app.py`, `load.py`, `test_ontology.py`, `report/team_plan.md`.
3. Run `make demo` and `make test`. Both must work before you change anything. `make demo` builds `aviation.db` from the bundled fixture data in `data/fixture/` (10 flights).

## What to build
Create a package `agent/` with:
1. `agent/tools.py`: tools generated from `ontology.py`, not hand-written per object type.
   - `get_object(object_type, object_id)` returns the object's properties.
   - `follow_link(object_type, object_id, link_label)` returns the linked objects (use the link definitions in `ontology.LINK_TYPES`, as `app.py` does).
   - `list_links(object_type)` returns the link labels available from that type.
   - `set_priority`, `assign`, `resolve`: thin wrappers that call the functions in `actions.py`. They must never write to the database any other way, so the existing rules and audit log still apply. Return the rejection message when `actions.Rejected` is raised.
   - Each tool has a JSON schema and a one-sentence description built from the ontology's labels.
2. `agent/prompt.py`: builds the system prompt from the ontology (object types, properties, links, actions, and their rules). Put the task first, then the tools.
3. `agent/run.py`: a tool-calling loop. Input: a question and, optionally, the alert the user has open (application state). Output: the answer, the list of tool calls made, and the object IDs used as citations. Stop after at most 10 tool calls.
4. LLM access goes through one small adapter (`agent/llm.py`). Read the API key from an environment variable. Never commit a key. Also provide a scripted fake model for the tests, so `make test` runs with no network.
5. Wiki hook: your teammate Ni Li is building `wiki/` with `wiki.search(query: str, k: int = 3) -> list[dict]`, where each dict has `page`, `section`, `text`, `score`. Add a `search_wiki(query)` tool that calls it if `wiki/` exists, and is left out of the tool list if it does not.

## Evaluation
Create `agent/eval_questions.json` with 20 to 30 questions on the January 2015 data, each with an answer computed by a SQL query you write in `agent/eval.py`. Include:
- "What caused alert X?" (answer: the previous leg and its delay).
- "How many legs back does the delay for alert X start?"
- Questions that need an action, including ones the rules must reject (for example resolving an unassigned alert).

`agent/eval.py` runs every question and writes `report/results/agent_eval.json` and a short `report/results/agent_eval.md` with: accuracy, mean tool calls per question, and the number of invalid actions the rules blocked. To get January 2015 data, follow `data/raw/README.md` and run `python3 load.py --start 2015-01-01 --end 2015-01-31 --db data/month/aviation_2015-01.db`.

## Rules
- Do not change `ontology.py`, `load.py` or `actions.py` behaviour. If you need something there, add it without breaking `make test`.
- Add tests in `test_agent.py` (fake model, fixture data) and make sure `make test` still passes.
- Keep the agent's code readable; comment the why, not the what.

## When you are done
1. Push branch `agent` and open a pull request into `final-report`.
2. In the pull request description, include: (a) 150 to 250 words for the report's Methodology and Results describing what you built and your evaluation numbers, and (b) two sentences describing your own contribution, for section 1.5 Team Member Contributions. Write only what you actually did.
