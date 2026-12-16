# Team Work Split: Agent and LLM Wiki

Proposed plan, 15 December 2026. Section 1.5 of the final report must describe the work each person actually did,
so write it only after this work exists.

## What Palantir's pages describe (summary)

Sources: Palantir docs, read 15 December 2026.
- AIP Chatbot Studio, Core concepts: https://www.palantir.com/docs/foundry/chatbot-studio/core-concepts
- AIP Assist overview and custom content sources: https://www.palantir.com/docs/foundry/assist/overview
- May 2024 announcement (custom documentation for AIP Assist): https://www.palantir.com/docs/foundry/announcements/2024-05

| Palantir concept | What it is |
|---|---|
| AIP Chatbots (formerly AIP Agents) | Assistants equipped with enterprise-specific information and tools |
| Instructions and descriptions | Task instructions plus tool and variable descriptions, compiled into the system prompt |
| Application state | Variables in the prompt that change the assistant's behaviour, such as the object the user is viewing |
| Retrieval context | For each message: fetch relevant content from configured sources, then send it with the message to the LLM |
| Tools | Functions the LLM can call to act or fetch information |
| Embeddings | Vectors used to find relevant documents |
| Custom content sources (May 2024) | Organization documentation (program docs, SOPs, "wiki-inspired" process notes) that the assistant can cite; admins control which docs and when |

## How our project maps to it

| Palantir layer | Our project now | Missing |
|---|---|---|
| Ontology (objects, links, actions) | Done: 5 objects, 6 links, 3 rule-checked actions | Nothing |
| Tools for the LLM | Not built | Ontology functions exposed as tools (Joe) |
| Chatbot / agent | Not built | An agent that answers "why is this alert late?" by walking links (Joe) |
| Custom content sources (wiki) | Not built; knowledge sits in the README | A small operations wiki with retrieval and citations (Ni) |
| Application state | The UI knows which alert is open | Pass the open alert to the agent (Joe) |

## Joe Zou: agent

Goal: an LLM agent that explains a delay alert by calling ontology tools, not by writing SQL.

1. Tools, generated from `ontology.py`: `get_object(type, id)`, `follow_link(type, id, link)`, `list_links(type)`, and the three actions.
2. Instructions: build the system prompt from the ontology's object, link and action descriptions, following Palantir's advice to state the task first, then the tools.
3. Actions stay safe: every action the agent proposes goes through `actions.py`, so the rules still apply. The agent cannot write to the database directly.
4. Evaluation: 20 to 30 questions with answers computed by SQL, for example "What delayed alert X?" and "How many legs back does the delay start?". Report the share answered correctly, the number of tool calls, and how many invalid actions the rules blocked.

## Ni Li: LLM wiki

Goal: a small operations wiki the agent can search and cite, like Palantir's custom content sources.

1. Pages: one per object type, generated from `ontology.py` (what an alert is, how the previous leg is derived). Hand-written SOPs: how to set priority, when to assign, what counts as resolved. Data caveats: aircraft swaps, scheduled-order problems, missing cause codes.
2. Retrieval: split pages into chunks; rank by embeddings, or BM25 if no embedding model is available; return the top chunks with page and section IDs.
3. Citations: every answer that uses the wiki names the page and section.
4. Evaluation: 15 to 20 procedure questions. Report retrieval hit@3, and whether each answer cites the right page.

## Siyuan (Ash) Liang

Ontology design, data pipeline and previous-leg link, action rules, the one-month analysis and figures, the final report.

## Integration

The agent answers with two kinds of context, as Palantir's chatbots do: structured facts from the ontology tools, and procedures from the wiki.
Example: "Alert X is 3 h late because the aircraft's previous leg was 2.5 h late (ontology). Per SOP 2.1, a 3 h delay is High priority (wiki)."

## Before this goes in the report

- The work has to exist and run before submission on 18 December. If it is not finished, write only what was done.
- The report is already at the 5-page limit. Adding agent and wiki results means cutting elsewhere, for example Figure 4 and part of Previous Work.
