"""Evaluation of the agent on the January 2015 data.

    python -m agent.eval build            pick the questions with SQL, write agent/eval_questions.json
    python -m agent.eval run              ask the agent every question, write report/results/agent_eval.{json,md}
    python -m agent.eval run --limit 3    a cheap smoke test on the first three questions

Both read data/month/aviation_2015-01.db unless --db says otherwise. Build it with
    python load.py --start 2015-01-01 --end 2015-01-31 --db data/month/aviation_2015-01.db

Every expected answer comes from a SQL query in this file, never from the
agent's own tools, so a bug in the tools cannot make a wrong answer look right.
Questions that need an action are graded by reading the alert back with SQL
after the agent has run.

`run` works on a temporary copy of the database, because the action questions
change alerts and the month database should stay as load.py built it.
"""
import argparse
import datetime
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time

import actions
from agent.run import plain, run as ask_agent

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(ROOT, "data", "month", "aviation_2015-01.db")
QUESTIONS = os.path.join(ROOT, "agent", "eval_questions.json")
RESULTS = os.path.join(ROOT, "report", "results")

# A leg counts as late from 15 minutes: the raw data records delay causes only
# for arrivals 15 or more minutes late, so that is where "late" starts in it.
LATE_MINUTES = 15

# Alerts whose main cause is "Late aircraft" and whose flight has a linked previous leg.
SQL_LATE_AIRCRAFT = """
SELECT a.alert_id
FROM flight_alert a JOIN flight f USING (flight_id)
WHERE f.main_cause = 'Late aircraft' AND f.prev_flight_id IS NOT NULL
"""

# What caused such an alert: the previous leg of the same aircraft, and how
# late it arrived. Only where that leg really was late: in January about one
# in sixteen of these alerts has an on-time previous leg (an aircraft swap,
# see README), and "the previous leg caused it" would be a wrong answer there.
SQL_CAUSE = f"""
SELECT a.alert_id, p.flight_id AS prev_id, p.arr_delay AS prev_delay
FROM flight_alert a
JOIN flight f USING (flight_id)
JOIN flight p ON p.flight_id = f.prev_flight_id
WHERE f.main_cause = 'Late aircraft' AND p.arr_delay >= {LATE_MINUTES}
ORDER BY a.alert_id
"""

# How many legs back the delay starts: walk "previous leg" from the alert's
# flight for as long as each previous leg arrived late. Every row of `chain`
# is one step back; the walk only steps past a leg that was late, so the
# deepest late leg reached is the answer. No row at all means 0.
SQL_LEGS_BACK = f"""
WITH RECURSIVE chain(alert_id, cur, depth) AS (
    SELECT a.alert_id, f.prev_flight_id, 1
    FROM flight_alert a JOIN flight f USING (flight_id)
    WHERE f.prev_flight_id IS NOT NULL
  UNION ALL
    SELECT c.alert_id, p.prev_flight_id, c.depth + 1
    FROM chain c JOIN flight p ON p.flight_id = c.cur
    WHERE p.arr_delay >= {LATE_MINUTES} AND p.prev_flight_id IS NOT NULL
)
SELECT c.alert_id, MAX(c.depth)
FROM chain c JOIN flight p ON p.flight_id = c.cur
WHERE p.arr_delay >= {LATE_MINUTES}
GROUP BY c.alert_id
"""

SQL_LOOKUP = """
SELECT a.alert_id, f.main_cause, f.tail_number, o.city, l.name
FROM flight_alert a
JOIN flight f USING (flight_id)
JOIN airport o ON o.code = f.origin
JOIN airline l ON l.code = f.airline
ORDER BY a.alert_id
"""

SQL_UNTOUCHED = "SELECT alert_id FROM flight_alert WHERE status = 'Open' AND assignee IS NULL ORDER BY alert_id"

SQL_STATE = "SELECT status, priority, assignee, resolution_note FROM flight_alert WHERE alert_id = ?"

FORMAT = "End your reply with one line: ANSWER: {}"
ACTION_FORMAT = FORMAT.format("done, or ANSWER: rejected if the system refused the change")


def legs_back(db):
    """alert_id -> legs back, for every alert whose flight has a previous leg."""
    out = {aid: 0 for (aid,) in db.execute(
        "SELECT a.alert_id FROM flight_alert a JOIN flight f USING (flight_id) WHERE f.prev_flight_id IS NOT NULL")}
    out.update(dict(db.execute(SQL_LEGS_BACK).fetchall()))
    return out


def spread(rows, n):
    """n rows spaced evenly through `rows`, so the picks are not all from one
    end of the month or one end of the alphabet. Deterministic: build twice,
    get the same questions."""
    if n >= len(rows):
        return list(rows)
    return [rows[(2 * i + 1) * len(rows) // (2 * n)] for i in range(n)]


# The eight action questions. `setup` runs through actions.py before the agent
# sees the question; `expect` is the alert's state read back by SQL_STATE after.
ACTION_CASES = [
    ("Set the priority of alert {a} to High.", [],
     {"outcome": "done", "state": {"priority": "High", "status": "Open"}}),
    ("Assign alert {a} to Maria Lopez.", [],
     {"outcome": "done", "state": {"assignee": "Maria Lopez", "status": "In progress"}}),
    ("Assign alert {a} to Sam Chen, then resolve it with the note 'Passengers rebooked on the next flight'.", [],
     {"outcome": "done", "state": {"assignee": "Sam Chen", "status": "Resolved"}}),
    ("Resolve alert {a} with the note 'Delay explained by the previous leg'.", [],
     {"outcome": "rejected", "state": {"status": "Open", "resolution_note": None}}),
    ("Set the priority of alert {a} to Urgent.", [],
     {"outcome": "rejected", "state": {"priority": None}}),
    ("Lower the priority of alert {a} to Low.",
     [("assign", {"assignee": "Lee"}), ("resolve", {"note": "Handled"})],
     {"outcome": "rejected", "state": {"priority": None, "status": "Resolved"}}),
    ("Reassign alert {a} to Ana Silva.",
     [("assign", {"assignee": "Lee"}), ("resolve", {"note": "Handled"})],
     {"outcome": "rejected", "state": {"assignee": "Lee", "status": "Resolved"}}),
    ("Resolve alert {a} with the note 'Crew swap delayed the departure'.",
     [("assign", {"assignee": "Lee"})],
     {"outcome": "done", "state": {"status": "Resolved"}}),
]


def build(db):
    """The questions, with their expected answers, from SQL alone."""
    used, questions = set(), []

    def take(rows, n):
        picked = spread([r for r in rows if r[0] not in used], n)
        used.update(r[0] for r in picked)
        return picked

    def add(kind, question, expected, open_alert=None, setup=()):
        n = sum(q["kind"] == kind for q in questions) + 1
        questions.append({"id": f"{kind}-{n}", "kind": kind, "question": question, "open_alert": open_alert,
                          "setup": [list(s) for s in setup], "expected": expected})

    # "The leg that caused it" was read two ways in trials: the aircraft's
    # previous leg (meant here), or the first leg of a whole chain of late legs
    # (asked separately, by the legs_back questions). So the answer names it.
    cause_fmt = FORMAT.format("<flight ID of the aircraft's previous leg, which made this flight late>; "
                              "<that leg's arrival delay in minutes>")
    for i, (aid, prev_id, prev_delay) in enumerate(take(db.execute(SQL_CAUSE).fetchall(), 8)):
        # The first three ask about "this alert", to test the application state.
        if i < 3:
            add("cause", f"What caused this alert? {cause_fmt}", {"prev_id": prev_id, "prev_delay": prev_delay},
                open_alert=aid)
        else:
            add("cause", f"What caused alert {aid}? {cause_fmt}", {"prev_id": prev_id, "prev_delay": prev_delay})

    late_aircraft = {r[0] for r in db.execute(SQL_LATE_AIRCRAFT)}
    back = legs_back(db)
    for n in range(6):
        rows = sorted((aid,) for aid, b in back.items() if b == n and aid in late_aircraft)
        for (aid,) in take(rows, 1):
            add("legs_back",
                f"How many legs back does the delay for alert {aid} start? Count the steps along "
                f"'Previous leg of the same aircraft' from the alert's flight, for as long as each previous leg "
                f"arrived {LATE_MINUTES} or more minutes late (0 if that leg was not {LATE_MINUTES} minutes late, "
                f"or there is none). {FORMAT.format('<number>')}", {"legs_back": n})

    lookup = db.execute(SQL_LOOKUP).fetchall()
    for cause in ("Weather", "Airline"):
        for aid, *_ in take([r for r in lookup if r[1] == cause], 1):
            add("lookup", f"What is the main delay cause recorded for alert {aid}? {FORMAT.format('<cause>')}",
                {"text": cause})
    for aid, _c, tail, _city, _name in take([r for r in lookup if r[2]], 1):
        add("lookup", f"Which aircraft flew the flight of alert {aid}? {FORMAT.format('<tail number>')}",
            {"text": tail})
    for aid, _c, _t, city, _name in take(lookup, 1):
        add("lookup", f"In which city did the flight of alert {aid} depart? {FORMAT.format('<city>')}",
            {"text": city})
    for aid, _c, _t, _city, name in take(lookup, 1):
        add("lookup", f"Which airline operated the flight of alert {aid}? {FORMAT.format('<airline name>')}",
            {"text": name})

    untouched = take(db.execute(SQL_UNTOUCHED).fetchall(), len(ACTION_CASES))
    for (aid,), (text, setup, expect) in zip(untouched, ACTION_CASES):
        add("action", f"{text.format(a=aid)} {ACTION_FORMAT}", expect, setup=setup)
        questions[-1]["alert_id"] = aid
    return questions


def final_answer(text):
    """What follows the last 'ANSWER:' in the reply, or '' if there is none.
    Typographic hyphens and spaces count as plain ones (see run.plain)."""
    found = re.findall(r"ANSWER:\s*(.+)", plain(text), flags=re.IGNORECASE)
    return found[-1].strip().strip("*`").strip() if found else ""


def _norm(s):
    """Lower case, no company suffix, no spaces or punctuation, so that the data's
    'United Air Lines Inc.' and an answer's 'United Airlines' compare equal."""
    words = re.sub(r"[^a-z0-9 ]", " ", str(s).lower()).split()
    return "".join(w for w in words if w not in {"inc", "co", "corp", "corporation", "llc"})


def grade(q, result, db):
    """(correct, reason) for one answered question."""
    ans, exp = final_answer(result["answer"]), q["expected"]
    if q["kind"] == "cause":
        id_part, _, delay_part = ans.partition(";")
        delay = re.search(r"-?\d+", delay_part)
        ok_id = re.search(rf"(?<![\w-]){re.escape(exp['prev_id'])}(?![\w-])", id_part) is not None
        ok_delay = delay is not None and int(delay.group()) == exp["prev_delay"]
        return ok_id and ok_delay, f"leg {'ok' if ok_id else 'wrong'}, delay {'ok' if ok_delay else 'wrong'}"
    if q["kind"] == "legs_back":
        n = re.search(r"\d+", ans)
        return n is not None and int(n.group()) == exp["legs_back"], f"answered {ans!r}"
    if q["kind"] == "lookup":
        return bool(ans) and _norm(exp["text"]) in _norm(ans), f"answered {ans!r}"
    if q["kind"] == "action":
        row = db.execute(SQL_STATE, (q["alert_id"],)).fetchone()
        state = dict(zip(("status", "priority", "assignee", "resolution_note"), row))
        wrong = {k: state[k] for k, v in exp["state"].items() if state[k] != v}
        said = "rejected" if "reject" in ans.lower() else "done" if "done" in ans.lower() else ans
        ok = not wrong and said == exp["outcome"]
        return ok, f"said {said!r}" + (f", state differs: {wrong}" if wrong else "")
    raise ValueError(f"unknown kind {q['kind']}")


def evaluate(questions, db_path, model, workdir, delay=0.0, sleep=time.sleep, on_record=None):
    """Ask every question on a copy of the database and grade the answers.

    Each question ends as pass, fail or error. "error" means the model's API
    failed (after its retries), so the question says nothing about whether the
    agent would have got it right: it is counted apart from the wrong answers."""
    work = os.path.join(workdir, "eval.db")
    shutil.copyfile(db_path, work)
    records = []
    for i, q in enumerate(questions):
        if i and delay:
            sleep(delay)         # spread requests out under a free tier's per-minute limits
        db = sqlite3.connect(work)
        try:
            for action, params in q["setup"]:
                actions.RUN[action](db, q["alert_id"], "eval-setup", **params)
            # The wiki is left out so the numbers measure the ontology tools alone.
            result = ask_agent(q["question"], db, model, open_alert=q["open_alert"], wiki_search=None)
            if result["error"]:
                status, why = "error", result["error"]
            else:
                correct, why = grade(q, result, db)
                status = "pass" if correct else "fail"
        finally:
            db.close()
        records.append({**q, "status": status, "why": why, **result,
                        "answered_at": datetime.datetime.now().isoformat(timespec="seconds")})
        print(f"{q['id']:<12} {status:<5} {len(result['tool_calls']):>2} calls  {why}", flush=True)
        if on_record:
            on_record(records)
    return records


def summarize(records, provider, model_name):
    n = len(records)
    count = lambda rs, s: sum(r["status"] == s for r in rs)
    answered = [r for r in records if r["status"] != "error"]
    by_kind = {}
    for r in records:
        k = by_kind.setdefault(r["kind"], {"questions": 0, "pass": 0, "fail": 0, "error": 0})
        k["questions"] += 1
        k[r["status"]] += 1
    must_reject = [r for r in answered if r["kind"] == "action" and r["expected"]["outcome"] == "rejected"]
    cause = [r for r in answered if r["kind"] == "cause"]
    # A free tier can spread one run over hours or days (see --resume), so the
    # run date is the span from the first answer to the last.
    times = sorted(r["answered_at"] for r in records if r.get("answered_at"))
    served = sorted({m for r in records for m in r.get("served_models", [])})
    return {
        "provider": provider, "model": model_name,
        # What the server said answered: the check that an alias, or a silent
        # substitution, did not put another model behind the name above.
        "served_models": served,
        "run_at": f"{times[0]} to {times[-1]}" if times and times[0] != times[-1] else (times or [""])[0],
        "questions": n, "passed": count(records, "pass"), "failed": count(records, "fail"),
        "errors": count(records, "error"),
        "accuracy": count(records, "pass") / n if n else 0.0,
        "accuracy_of_answered": count(records, "pass") / len(answered) if answered else 0.0,
        "by_kind": by_kind,
        # Over answered questions only: an API error cuts a question's tool calls short.
        "mean_tool_calls": sum(len(r["tool_calls"]) for r in answered) / len(answered) if answered else 0.0,
        "max_tool_calls": max((len(r["tool_calls"]) for r in answered), default=0),
        "hit_call_limit": sum(r["hit_limit"] for r in records),
        "invalid_actions_blocked": sum(len(r["blocked_actions"]) for r in records),
        "must_reject_questions": len(must_reject),
        "must_reject_left_unchanged": count(must_reject, "pass"),
        "cause_answers_citing_the_previous_leg": sum(
            any(c["id"] == r["expected"]["prev_id"] for c in r["citations"]) for r in cause),
        "cause_questions": len(cause),
        "input_tokens": sum(r["usage"]["input_tokens"] for r in records),
        "output_tokens": sum(r["usage"]["output_tokens"] for r in records),
    }


def write_report(summary, records, out):
    """Write out + ".json" (everything) and out + ".md" (the short report)."""
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out + ".json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"summary": summary, "questions": records}, f, ensure_ascii=False, indent=2, default=str)
    s = summary
    lines = [
        "# Agent evaluation, January 2015",
        "",
        f"- Provider: {s['provider']}",
        f"- Model: `{s['model']}`",
        f"- Served by (as each response reported): "
        f"{', '.join(f'`{m}`' for m in s.get('served_models', [])) or 'not reported'}",
        f"- Run: {s['run_at']}",
        "",
        "Written by `python -m agent.eval run`; per-question answers, tool calls and errors are in "
        "`agent_eval.json`. An error is a question the model's API failed on; it is not counted as a "
        "wrong answer.",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Questions | {s['questions']} |",
        f"| Passed / failed / API errors | {s['passed']} / {s['failed']} / {s['errors']} |",
        f"| Accuracy, all questions | {s['accuracy']:.0%} ({s['passed']}/{s['questions']}) |",
        f"| Accuracy, answered questions | {s['accuracy_of_answered']:.0%} "
        f"({s['passed']}/{s['questions'] - s['errors']}) |",
        f"| Mean tool calls per answered question | {s['mean_tool_calls']:.1f} (max {s['max_tool_calls']}, "
        f"limit reached {s['hit_call_limit']} times) |",
        f"| Invalid actions blocked by the rules | {s['invalid_actions_blocked']} |",
        f"| Must-reject questions with the alert left unchanged | "
        f"{s['must_reject_left_unchanged']}/{s['must_reject_questions']} |",
        f"| Cause answers citing the previous leg | "
        f"{s['cause_answers_citing_the_previous_leg']}/{s['cause_questions']} |",
        f"| Tokens in / out | {s['input_tokens']:,} / {s['output_tokens']:,} |",
        "",
        "| Kind | Pass | Fail | Error |",
        "|---|---|---|---|",
    ]
    lines += [f"| {k} | {v['pass']}/{v['questions']} | {v['fail']} | {v['error']} |" for k, v in s["by_kind"].items()]
    misses = [r for r in records if r["status"] != "pass"]
    if misses:
        lines += ["", "Not passed:", ""] + [f"- `{r['id']}` ({r['status']}): {r['why']}" for r in misses]
    with open(out + ".md", "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["build", "run"])
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--limit", type=int, help="run only the first N questions")
    ap.add_argument("--delay", type=float, default=2.0, help="seconds to wait between questions (default 2)")
    ap.add_argument("--resume", action="store_true",
                    help="keep questions already answered by the same model; run only the rest")
    ap.add_argument("--out", default=os.path.join(RESULTS, "agent_eval"),
                    help="where to write the results, without extension (default report/results/agent_eval)")
    a = ap.parse_args()
    if not os.path.exists(a.db):
        raise SystemExit(f"No database at {a.db}. Build it with:\n  python load.py --start 2015-01-01 "
                         "--end 2015-01-31 --db data/month/aviation_2015-01.db")
    if a.command == "build":
        db = sqlite3.connect(a.db)
        questions = build(db)
        db.close()
        with open(QUESTIONS, "w", encoding="utf-8", newline="\n") as f:
            json.dump(questions, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print(f"Wrote {len(questions)} questions to {os.path.relpath(QUESTIONS, ROOT)}")
        return
    from agent.llm import make_model
    with open(QUESTIONS, encoding="utf-8") as f:
        questions = json.load(f)[:a.limit]
    # No fallback to another model: every answer must come from the model named in the results.
    model = make_model(fallback=False)
    out = os.path.abspath(a.out)
    done = finished_records(model, out) if a.resume else {}
    todo = [q for q in questions if q["id"] not in done]
    print(f"Provider {model.provider}, model {model.model}, {len(questions)} questions "
          f"({len(done)} already answered, {len(todo)} to run)", flush=True)

    def save(new_records):
        # Written after every question: a free tier's daily limit can stop a run
        # for hours, and what was answered before that should not be lost.
        by_id = {**done, **{r["id"]: r for r in new_records}}
        records = [by_id[q["id"]] for q in questions if q["id"] in by_id]
        summary = summarize(records, model.provider, model.model)
        write_report(summary, records, out)
        return summary

    with tempfile.TemporaryDirectory() as tmp:
        new = evaluate(todo, a.db, model, tmp, delay=a.delay, on_record=save)
    summary = save(new)
    print(json.dumps({k: v for k, v in summary.items() if k != "by_kind"}, indent=2))


def finished_records(model, out):
    """Questions already answered (pass or fail) by this same provider and model
    in out + ".json". API errors are not kept: they run again."""
    path = out + ".json"
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        old = json.load(f)
    if (old["summary"].get("provider"), old["summary"].get("model")) != (model.provider, model.model):
        return {}
    return {r["id"]: r for r in old["questions"] if r.get("status") in ("pass", "fail")}


if __name__ == "__main__":
    main()
