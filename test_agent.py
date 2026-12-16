"""Checks for the agent against the bundled tiny sample, with a scripted fake
model: no network, no API key, nothing to install.

    python3 test_agent.py

The sample's aircraft N101AA flies JFK -> ORD -> DFW -> LAX on 1 January. The
first leg is 95 minutes late (weather), and that drags the next two late, so
alert A-2015-01-01_AA210_ORD_1000 is "caused" by flight 2015-01-01_AA100_JFK_0600.
"""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unittest
from unittest import mock

import actions
import load
import ontology
from agent import eval as agent_eval
from agent import prompt
from agent.llm import ScriptedModel
from agent.run import LIMIT_NOTE, MAX_TOOL_CALLS, run
from agent.tools import ROOT, Toolbox, find_wiki_search

HERE = os.path.dirname(os.path.abspath(__file__))

ALERT = "A-2015-01-01_AA210_ORD_1000"
FLIGHT = "2015-01-01_AA210_ORD_1000"
PREV = "2015-01-01_AA100_JFK_0600"
NEXT = "2015-01-01_AA20_DFW_1400"
PREV_LEG = "Previous leg of the same aircraft"


class FixtureCase(unittest.TestCase):
    """Each test gets a fresh copy of the sample database, because the action
    tests change alerts."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.clean = os.path.join(cls.tmp, "clean.db")
        load.build(os.path.join(HERE, "data", "fixture"), cls.clean, "2015-01-01", "2015-01-07")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.path = os.path.join(self.tmp, f"{self._testMethodName}.db")
        shutil.copyfile(self.clean, self.path)
        self.db = sqlite3.connect(self.path)
        self.tools = Toolbox(self.db, wiki_search=None)

    def tearDown(self):
        self.db.close()

    def log_count(self):
        return self.db.execute("SELECT COUNT(*) FROM action_log").fetchone()[0]


class ToolTests(FixtureCase):
    def test_specs_are_generated_from_the_ontology(self):
        specs = {s["name"]: s for s in self.tools.specs()}
        self.assertEqual(set(specs), {"get_object", "follow_link", "list_links", *ontology.ACTION_TYPES})
        for s in specs.values():
            self.assertTrue(s["description"].endswith("."))
            self.assertEqual(s["input_schema"]["type"], "object")
            self.assertEqual(set(s["input_schema"]["required"]), set(s["input_schema"]["properties"]))
        self.assertEqual(specs["get_object"]["input_schema"]["properties"]["object_type"]["enum"],
                         list(ontology.OBJECT_TYPES))
        for name, action in ontology.ACTION_TYPES.items():
            self.assertIn(action["rule"], specs[name]["description"])
            self.assertEqual(set(specs[name]["input_schema"]["properties"]), {"alert_id", *action["params"]})

    def test_get_object(self):
        alert = self.tools.call("get_object", {"object_type": "flight_alert", "object_id": ALERT})
        self.assertEqual(alert["title"], "Delayed 120 min")
        self.assertEqual(alert["properties"]["flight_id"], FLIGHT)
        self.assertIn("error", self.tools.call("get_object", {"object_type": "flight", "object_id": "nope"}))
        self.assertIn("error", self.tools.call("get_object", {"object_type": "boat", "object_id": "x"}))

    def test_follow_link_walks_back_along_the_aircraft(self):
        flight = self.tools.call("follow_link", {"object_type": "flight_alert", "object_id": ALERT,
                                                 "link_label": "Flight"})
        self.assertEqual([i["id"] for i in flight["items"]], [FLIGHT])
        prev = self.tools.call("follow_link", {"object_type": "flight", "object_id": FLIGHT, "link_label": PREV_LEG})
        self.assertEqual([i["id"] for i in prev["items"]], [PREV])
        self.assertIn("arrival delay 95 min", prev["items"][0]["subtitle"])
        nxt = self.tools.call("follow_link", {"object_type": "flight", "object_id": FLIGHT,
                                              "link_label": "Next leg of the same aircraft"})
        self.assertEqual([i["id"] for i in nxt["items"]], [NEXT])
        # The first leg of the day has no previous leg: an empty list, not an error
        first = self.tools.call("follow_link", {"object_type": "flight", "object_id": PREV, "link_label": PREV_LEG})
        self.assertEqual(first["count"], 0)
        flown = self.tools.call("follow_link", {"object_type": "aircraft", "object_id": "N101AA",
                                                "link_label": "Flights flown by this aircraft"})
        self.assertEqual(flown["count"], 4)
        bad = self.tools.call("follow_link", {"object_type": "flight_alert", "object_id": ALERT,
                                              "link_label": "Operating aircraft"})
        self.assertIn("'Flight'", bad["error"])     # names the links that do exist

    def test_list_links(self):
        labels = {lk["label"] for lk in self.tools.call("list_links", {"object_type": "flight"})["links"]}
        self.assertEqual(labels, {"Origin airport", "Destination airport", "Operating airline",
                                  "Operating aircraft", "Alerts for this flight", PREV_LEG,
                                  "Next leg of the same aircraft"})

    def test_actions_keep_their_rules_and_their_trail(self):
        out = self.tools.call("resolve", {"alert_id": ALERT, "note": "Rebooked"})
        self.assertEqual(out, {"ok": False, "rejected": "An alert needs an assignee before it can be resolved"})
        self.assertEqual(self.log_count(), 0)       # rejected: no change, no trail
        out = self.tools.call("set_priority", {"alert_id": ALERT, "priority": "Urgent"})
        self.assertIn("Priority must be one of", out["rejected"])
        out = self.tools.call("assign", {"alert_id": ALERT, "assignee": "Wang"})
        self.assertTrue(out["ok"])
        self.assertEqual(out["after"]["status"], "In progress")
        self.assertEqual(self.db.execute("SELECT actor, action FROM action_log").fetchall(), [("agent", "assign")])
        self.assertIn("error", self.tools.call("assign", {"alert_id": ALERT, "who": "Wang"}))
        self.assertIn("error", self.tools.call("assign", {"assignee": "Wang"}))

    def test_actions_only_go_through_actions_py(self):
        spy = mock.Mock(return_value={"status": "In progress"})
        with mock.patch.dict(actions.RUN, {"assign": spy}):
            self.tools.call("assign", {"alert_id": ALERT, "assignee": "Wang"})
        spy.assert_called_once_with(self.db, ALERT, "agent", assignee="Wang")

    def test_wiki_tool_only_when_there_is_a_wiki(self):
        self.assertNotIn("search_wiki", [s["name"] for s in self.tools.specs()])
        # The real hook: present exactly when the wiki/ package is in the repository
        self.assertEqual(find_wiki_search() is None, not os.path.isdir(os.path.join(ROOT, "wiki")))
        fake = mock.Mock(return_value=[{"page": "sop-priority", "section": "2", "text": "...", "score": 3.1}])
        tools = Toolbox(self.db, wiki_search=fake)
        self.assertIn("search_wiki", [s["name"] for s in tools.specs()])
        self.assertEqual(tools.call("search_wiki", {"query": "priority"})["results"][0]["page"], "sop-priority")
        fake.assert_called_once_with("priority", k=3)


class PromptTests(FixtureCase):
    def test_task_then_tools_then_ontology(self):
        text = prompt.build(self.tools.specs())
        self.assertLess(text.index("# Task"), text.index("# Tools"))
        self.assertLess(text.index("# Tools"), text.index("# The ontology"))
        for t in ontology.OBJECT_TYPES.values():
            self.assertIn(t["label"], text)
            for _typ, desc in t["properties"].values():
                self.assertIn(desc, text)
        for lk in ontology.LINK_TYPES:
            self.assertIn(lk["label"], text)
            self.assertIn(lk["reverse_label"], text)
        for a in ontology.ACTION_TYPES.values():
            self.assertIn(a["rule"], text)
        self.assertNotIn("Application state", text)

    def test_open_alert_is_application_state(self):
        text = prompt.build(self.tools.specs(), open_alert=ALERT)
        self.assertIn(f"open: {ALERT}", text)
        self.assertGreater(text.index(ALERT), text.index("# The ontology"))


def _last_tool_result(messages):
    return json.loads(messages[-1]["content"][-1]["content"])


class RunTests(FixtureCase):
    def test_explains_the_open_alert_by_walking_links(self):
        def answer(messages):
            prev = _last_tool_result(messages)["items"][0]
            return {"text": f"The aircraft's previous leg {prev['id']} arrived 95 minutes late "
                            f"({prev['subtitle']}), so flight {FLIGHT} left late."}
        model = ScriptedModel([
            {"calls": [("follow_link", {"object_type": "flight_alert", "object_id": ALERT, "link_label": "Flight"})]},
            {"calls": [("follow_link", {"object_type": "flight", "object_id": FLIGHT, "link_label": PREV_LEG})]},
            answer,
        ])
        result = run("Why is this alert late?", self.db, model, open_alert=ALERT, wiki_search=None)
        self.assertIn(PREV, result["answer"])
        self.assertEqual([c["tool"] for c in result["tool_calls"]], ["follow_link", "follow_link"])
        self.assertEqual(result["citations"], [{"type": "flight", "id": PREV}, {"type": "flight", "id": FLIGHT}])
        self.assertIn(f"open: {ALERT}", model.seen[0]["system"])
        self.assertFalse(result["hit_limit"])

    def test_an_id_no_tool_returned_is_not_a_citation(self):
        model = ScriptedModel([
            {"calls": [("get_object", {"object_type": "flight_alert", "object_id": ALERT})]},
            {"text": f"Alert {ALERT} was caused by 2015-01-01_DL400_ATL_0900."},     # made up
        ])
        result = run("What caused it?", self.db, model, wiki_search=None)
        self.assertEqual(result["citations"], [{"type": "flight_alert", "id": ALERT}])

    def test_stops_after_ten_tool_calls(self):
        three = {"calls": [("list_links", {"object_type": "flight"})] * 3}
        model = ScriptedModel([three, three, three, three, {"text": "Gave up."}])
        result = run("Loop forever", self.db, model, wiki_search=None)
        self.assertEqual(len(result["tool_calls"]), MAX_TOOL_CALLS)
        self.assertTrue(result["hit_limit"])
        self.assertEqual(result["answer"], "Gave up.")
        last = model.seen[-1]["messages"][-1]["content"]
        self.assertEqual(sum("Not run" in r.get("content", "") for r in last), 2)  # 12 asked, 10 run
        self.assertEqual(last[-1], {"type": "text", "text": LIMIT_NOTE})

    def test_a_model_that_never_stops_is_cut_off(self):
        model = ScriptedModel([{"calls": [("list_links", {"object_type": "airport"})]}] * 20)
        result = run("Loop forever", self.db, model, wiki_search=None)
        self.assertEqual(len(result["tool_calls"]), MAX_TOOL_CALLS)
        self.assertIn("stopped after 10 tool calls", result["answer"])
        self.assertEqual(len(model.seen), MAX_TOOL_CALLS + 1)

    def test_a_rejected_action_is_reported_and_changes_nothing(self):
        model = ScriptedModel([
            {"calls": [("resolve", {"alert_id": ALERT, "note": "Explained"})]},
            lambda m: {"text": "Rejected: " + _last_tool_result(m)["rejected"] + "\nANSWER: rejected"},
        ])
        result = run(f"Resolve alert {ALERT}.", self.db, model, wiki_search=None)
        self.assertEqual(len(result["blocked_actions"]), 1)
        self.assertIn("needs an assignee", result["answer"])
        self.assertEqual(self.db.execute("SELECT status FROM flight_alert WHERE alert_id = ?",
                                         (ALERT,)).fetchone()[0], "Open")
        self.assertEqual(self.log_count(), 0)


class EvalTests(FixtureCase):
    def test_legs_back_sql(self):
        # AA210 <- AA100 (95 late): 1. AA20 <- AA210 (120) <- AA100 (95): 2.
        # DL401 <- DL400 (59 late, still over 15): 1. AA100 has no previous leg: not listed.
        self.assertEqual(agent_eval.legs_back(self.db),
                         {ALERT: 1, "A-2015-01-01_AA20_DFW_1400": 2, "A-2015-01-01_DL401_JFK_1300": 1})

    def test_cause_sql(self):
        self.assertEqual(self.db.execute(agent_eval.SQL_CAUSE).fetchall(),
                         [("A-2015-01-01_AA20_DFW_1400", FLIGHT, 120), (ALERT, PREV, 95)])

    def test_build_and_grade(self):
        questions = agent_eval.build(self.db)
        # The sample has only 4 alerts, and no alert is asked about twice
        asked = [q["open_alert"] or re.search(r"A-\S+?(?=[?.]? )", q["question"]).group() for q in questions]
        self.assertEqual(len(asked), len(set(asked)))
        self.assertEqual(len(asked), 4)
        cause = next(q for q in questions if q["kind"] == "cause")
        good = {"answer": f"It was the previous leg.\nANSWER: {cause['expected']['prev_id']}; "
                          f"{cause['expected']['prev_delay']} minutes"}
        self.assertTrue(agent_eval.grade(cause, good, self.db)[0])
        bad = {"answer": f"ANSWER: {cause['expected']['prev_id']}; 7 minutes"}
        self.assertFalse(agent_eval.grade(cause, bad, self.db)[0])
        self.assertEqual(agent_eval.final_answer("x\n**ANSWER: 3**"), "3")
        self.assertEqual(agent_eval._norm("United Air Lines Inc."), agent_eval._norm("United Airlines"))

    def test_evaluate_a_must_reject_question(self):
        q = {"id": "action-1", "kind": "action", "question": f"Resolve alert {ALERT}.", "open_alert": None,
             "setup": [], "alert_id": ALERT,
             "expected": {"outcome": "rejected", "state": {"status": "Open", "resolution_note": None}}}
        model = ScriptedModel([{"calls": [("resolve", {"alert_id": ALERT, "note": "x"})]},
                               {"text": "The rule refused it.\nANSWER: rejected"}])
        records = agent_eval.evaluate([q], self.path, model, self.tmp)
        summary = agent_eval.summarize(records, "scripted")
        self.assertEqual(summary["accuracy"], 1.0)
        self.assertEqual(summary["invalid_actions_blocked"], 1)
        self.assertEqual(summary["must_reject_left_unchanged"], 1)


if __name__ == "__main__":
    unittest.main()
