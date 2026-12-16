"""The tool-calling loop.

    python -m agent.run "Why is this alert late?" --alert A-2015-01-01_AA210_ORD_1000
    python -m agent.run "What caused alert A-...?" --db data/month/aviation_2015-01.db

Input: a question and, optionally, the alert the user has open.
Output: the answer, every tool call made (with what it returned), and the IDs
of the objects the answer cites.
"""
import argparse
import json
import os
import re
import sqlite3

import ontology
from agent import prompt
from agent.llm import ModelError
from agent.tools import Toolbox

# A hard stop so that a confused model cannot loop, or keep spending, forever.
# Ten is enough to walk an alert back several legs (alert -> flight -> previous
# leg -> ...) and still read a property or two along the way.
MAX_TOOL_CALLS = 10

LIMIT_NOTE = (f"You have used all {MAX_TOOL_CALLS} tool calls. Answer now with what you have read; "
              "say what you could not check. Do not call more tools.")


def run(question, db, model, open_alert=None, actor="agent", wiki_search="auto"):
    toolbox = Toolbox(db, actor=actor, wiki_search=wiki_search)
    tools = toolbox.specs()
    system = prompt.build(tools, open_alert)
    messages = [{"role": "user", "content": question}]
    calls, usage, hit_limit, error = [], {"input_tokens": 0, "output_tokens": 0}, False, ""
    served = []          # the model each reply says it came from, in order, without repeats

    while True:
        try:
            turn = model.next_turn(system, tools, messages)
        except ModelError as e:
            # Keep what was done so far: an action may already have run.
            answer, error = "", str(e)
            break
        for k in usage:
            usage[k] += turn.usage.get(k, 0)
        if turn.served_model and turn.served_model not in served:
            served.append(turn.served_model)
        if not turn.tool_calls or hit_limit:
            answer = turn.text or f"(stopped after {len(calls)} tool calls without an answer)"
            break
        messages.append({"role": "assistant", "content": turn.content})
        results = []
        for call in turn.tool_calls:
            if len(calls) < MAX_TOOL_CALLS:
                out = {"error": call.error} if call.error else toolbox.call(call.name, call.input)
                calls.append({"tool": call.name, "input": call.input, "output": out})
            else:
                # The API requires an answer to every tool call it was sent, so a
                # call over the limit gets a result that says it was not run.
                out = {"error": "Not run: the tool call limit is reached"}
            results.append({"type": "tool_result", "tool_use_id": call.id,
                            "content": json.dumps(out, ensure_ascii=False, default=str)})
        if len(calls) >= MAX_TOOL_CALLS:
            hit_limit = True
            results.append({"type": "text", "text": LIMIT_NOTE})
        messages.append({"role": "user", "content": results})

    return {"question": question, "open_alert": open_alert, "answer": answer,
            "tool_calls": calls, "citations": citations(answer, calls),
            "blocked_actions": [c for c in calls if c["output"].get("rejected")],
            "hit_limit": hit_limit, "usage": usage, "error": error, "served_models": served}


def _objects_touched(calls):
    """(type, id) of every object a tool call asked about or returned, in order."""
    for c in calls:
        args, out = c["input"], c["output"]
        if "object_id" in args and "object_type" in args:
            yield args["object_type"], args["object_id"]
        for name, a in ontology.ACTION_TYPES.items():
            if c["tool"] == name and args.get(ontology.OBJECT_TYPES[a["on"]]["pk"]):
                yield a["on"], args[ontology.OBJECT_TYPES[a["on"]]["pk"]]
        for item in out.get("items", []):
            yield out["to_type"], item["id"]
        if c["tool"] == "search_wiki":
            for r in out.get("results", []):
                yield "wiki", f"{r.get('page')} §{r.get('section')}"


# Some models typeset text: gpt-oss writes "2015‑01‑04" with non-breaking
# hyphens (U+2011) and puts narrow no-break spaces before IDs. The ID is the
# same, so these are turned back into plain ASCII before IDs are matched.
_TYPOGRAPHY = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "−": "-",
                             " ": " ", " ": " ", " ": " "})


def plain(text):
    return (text or "").translate(_TYPOGRAPHY)


def citations(answer, calls):
    """The objects the answer cites: an ID counts only if a tool call asked
    about it or returned it (so it is grounded in the data) and the answer
    mentions it (so the answer actually relies on it). An ID the answer makes
    up is never a citation, however it looks. Listed in the order the answer
    mentions them."""
    answer = plain(answer)
    found = {}
    for typ, oid in _objects_touched(calls):
        if typ == "wiki":
            where = answer.find(str(oid).split(" §")[0])
        else:
            # Whole IDs only: airline "AA" must not match inside flight "AA210".
            m = re.search(rf"(?<![\w-]){re.escape(str(oid))}(?![\w-])", answer)
            where = m.start() if m else -1
        if where >= 0 and (typ, oid) not in found:
            found[(typ, oid)] = where
    return [{"type": typ, "id": oid} for (typ, oid), _ in sorted(found.items(), key=lambda kv: kv[1])]


def main():
    from agent.llm import make_model
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--alert", help="the alert the user has open (application state)")
    ap.add_argument("--db", default=os.path.join(here, "aviation.db"))
    a = ap.parse_args()
    model = make_model()
    print(f"Provider {model.provider}, model {model.model}")
    db = sqlite3.connect(a.db)
    try:
        result = run(a.question, db, model, open_alert=a.alert)
    finally:
        db.close()
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
