"""Checks for the agent against the bundled tiny sample, with a scripted fake
model: no network, no API key, nothing to install.

    python3 test_agent.py

The sample's aircraft N101AA flies JFK -> ORD -> DFW -> LAX on 1 January. The
first leg is 95 minutes late (weather), and that drags the next two late, so
alert A-2015-01-01_AA210_ORD_1000 is "caused" by flight 2015-01-01_AA100_JFK_0600.
"""
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import types
import unittest
import urllib.error
from unittest import mock

import actions
import load
import ontology
from agent import eval as agent_eval
from agent import llm, prompt
from agent.llm import Groq, ScriptedModel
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

    def test_a_typeset_id_is_still_a_citation(self):
        model = ScriptedModel([
            {"calls": [("get_object", {"object_type": "flight_alert", "object_id": ALERT})]},
            {"text": "Alert " + ALERT.replace("-", "‑") + " is open."},
        ])
        result = run("Is it open?", self.db, model, wiki_search=None)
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
        # gpt-oss typesets IDs with non-breaking hyphens (U+2011); the ID is the same
        typeset = cause["expected"]["prev_id"].replace("-", "‑")
        self.assertTrue(agent_eval.grade(cause, {"answer": f"ANSWER: {typeset}; "
                                                           f"{cause['expected']['prev_delay']}"}, self.db)[0])
        self.assertEqual(agent_eval._norm("United Air Lines Inc."), agent_eval._norm("United Airlines"))

    def test_evaluate_a_must_reject_question(self):
        q = {"id": "action-1", "kind": "action", "question": f"Resolve alert {ALERT}.", "open_alert": None,
             "setup": [], "alert_id": ALERT,
             "expected": {"outcome": "rejected", "state": {"status": "Open", "resolution_note": None}}}
        model = ScriptedModel([{"calls": [("resolve", {"alert_id": ALERT, "note": "x"})]},
                               {"text": "The rule refused it.\nANSWER: rejected"}])
        records = agent_eval.evaluate([q], self.path, model, self.tmp)
        summary = agent_eval.summarize(records, "fake", "scripted")
        self.assertEqual(summary["accuracy"], 1.0)
        self.assertEqual(summary["invalid_actions_blocked"], 1)
        self.assertEqual(summary["must_reject_left_unchanged"], 1)


# ---------------------------------------------------------------- Groq, with canned replies

def _reply(message, finish="stop"):
    return {"choices": [{"message": {"role": "assistant", **message}, "finish_reason": finish}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20}}


def _tool_reply(name, arguments, call_id="call_a"):
    return _reply({"content": None, "tool_calls": [
        {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}]}, "tool_calls")


FINAL = _reply({"content": f"The previous leg {PREV} arrived 95 minutes late.\nANSWER: {PREV}; 95"})


class FakeHTTP:
    """Stands in for urllib's urlopen: plays back canned Groq replies in order.
    A dict is a 200 reply body; (status, headers) is an HTTP error."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append(json.loads(req.data) if req.data else None)
        reply = self.replies.pop(0)
        if isinstance(reply, tuple):
            status, headers = reply
            raise urllib.error.HTTPError(req.full_url, status, "error", headers,
                                         io.BytesIO(b'{"error": {"message": "Rate limit reached"}}'))
        return io.BytesIO(json.dumps(reply).encode())


class GroqTests(FixtureCase):
    def groq(self, replies):
        self.http, self.waits = FakeHTTP(replies), []
        return Groq(model="test-model", api_key="test-key", opener=self.http, sleep=self.waits.append)

    def test_tool_definitions_in_openai_shape(self):
        spec = self.tools.specs()[0]
        self.assertEqual(llm.to_openai_tools([spec]),
                         [{"type": "function", "function": {"name": spec["name"], "description": spec["description"],
                                                            "parameters": spec["input_schema"]}}])

    def test_one_tool_call_then_a_final_answer(self):
        args = json.dumps({"object_type": "flight", "object_id": FLIGHT, "link_label": PREV_LEG})
        model = self.groq([_tool_reply("follow_link", args), FINAL])
        result = run("What caused this alert?", self.db, model, open_alert=ALERT, wiki_search=None)
        self.assertEqual(result["error"], "")
        self.assertIn(f"ANSWER: {PREV}; 95", result["answer"])
        self.assertEqual(result["tool_calls"][0]["output"]["items"][0]["id"], PREV)
        self.assertEqual(result["usage"], {"input_tokens": 200, "output_tokens": 40})
        first, second = self.http.requests
        self.assertEqual(first["model"], "test-model")
        self.assertEqual(first["messages"][0]["role"], "system")
        self.assertEqual(first["tools"][0]["type"], "function")
        # The second request carries the call back, then its result as a "tool" message with the same id
        assistant, tool = second["messages"][-2:]
        self.assertEqual(assistant["tool_calls"][0]["id"], "call_a")
        self.assertEqual(tool["role"], "tool")
        self.assertEqual(tool["tool_call_id"], "call_a")
        self.assertEqual(json.loads(tool["content"])["items"][0]["id"], PREV)

    def test_a_final_answer_reply(self):
        turn = llm.from_openai_reply(FINAL)
        self.assertEqual(turn.tool_calls, [])
        self.assertIn("ANSWER:", turn.text)

    def test_invalid_argument_json_is_a_failed_tool_call(self):
        model = self.groq([_tool_reply("get_object", '{"object_type": "flight_alert", "object_id": '), FINAL])
        result = run("What caused this alert?", self.db, model, open_alert=ALERT, wiki_search=None)
        self.assertEqual(result["error"], "")                    # no crash, no API error
        self.assertIn("not valid JSON", result["tool_calls"][0]["output"]["error"])
        tool = self.http.requests[1]["messages"][-1]
        self.assertEqual(tool["role"], "tool")
        self.assertIn("not valid JSON", tool["content"])         # the model is told what went wrong

    def test_429_then_success(self):
        model = self.groq([(429, {"retry-after": "3"}), FINAL])
        self.assertIn("ANSWER:", model.next_turn("system", [], [{"role": "user", "content": "q"}]).text)
        self.assertEqual(self.waits, [3.0])                      # waited as long as Groq asked
        model = self.groq([(429, {}), (429, {}), FINAL])
        model.next_turn("system", [], [{"role": "user", "content": "q"}])
        self.assertEqual(self.waits, [2.0, 4.0])                 # no header: back off from 2 seconds

    def test_rate_limit_that_never_clears_is_an_error_not_a_wrong_answer(self):
        model = self.groq([(429, {})] * 6)
        q = {"id": "cause-1", "kind": "cause", "question": "What caused this alert?", "open_alert": ALERT,
             "setup": [], "expected": {"prev_id": PREV, "prev_delay": 95}}
        records = agent_eval.evaluate([q], self.path, model, self.tmp)
        self.assertEqual(self.waits, [2.0, 4.0, 8.0, 16.0, 32.0])
        self.assertEqual(records[0]["status"], "error")
        self.assertIn("after 5 retries", records[0]["why"])
        summary = agent_eval.summarize(records, "groq", "test-model")
        self.assertEqual((summary["passed"], summary["failed"], summary["errors"]), (0, 0, 1))

    def test_a_wait_longer_than_an_hour_fails_now_to_be_resumed_later(self):
        model = self.groq([(429, {"retry-after": "7200"})])
        with self.assertRaisesRegex(llm.ModelError, "wait 2.0 h"):
            model.next_turn("system", [], [{"role": "user", "content": "q"}])
        self.assertEqual(self.waits, [])

    def test_openrouter_keeps_the_model_and_its_tools(self):
        self.http, self.waits = FakeHTTP([{**FINAL, "model": "z-ai/glm-5.3:free", "provider": "Z.AI"}]), []
        model = llm.OpenRouter(model="z-ai/glm-5.3:free", api_key="test-key", opener=self.http,
                               sleep=self.waits.append)
        turn = model.next_turn("system", self.tools.specs(), [{"role": "user", "content": "q"}])
        sent = self.http.requests[0]
        self.assertEqual(sent["provider"], {"require_parameters": True})   # only hosts that take tools
        self.assertNotIn("models", sent)                                   # no fallback to another model
        self.assertEqual(turn.served_model, "z-ai/glm-5.3:free via Z.AI")

    def test_an_error_inside_a_200_reply_is_an_api_error(self):
        model = self.groq([{"error": {"code": 502, "message": "Provider returned error"}}])
        with self.assertRaisesRegex(llm.ModelError, "Provider returned error"):
            model.next_turn("system", [], [{"role": "user", "content": "q"}])

    def test_other_http_errors_fail_at_once(self):
        model = self.groq([(401, {})])
        with self.assertRaises(llm.ModelError):
            model.next_turn("system", [], [{"role": "user", "content": "q"}])
        self.assertEqual(self.waits, [])

    def test_provider_switch(self):
        keys = AnthropicApiTests.KEYS
        clean = {k: v for k, v in os.environ.items() if k not in keys}
        with mock.patch.dict(os.environ, clean, clear=True):
            self.assertIsInstance(llm.make_model(), ScriptedModel)     # no key: offline fake
            os.environ.update(GROQ_API_KEY="test-key")
            with self.assertRaises(RuntimeError):                       # Groq needs a model named
                llm.make_model()
            os.environ.update(AGENT_MODEL="some-model")
            self.assertEqual(llm.make_model().model, "some-model")
            os.environ.update(AGENT_PROVIDER="fake")
            self.assertIsInstance(llm.make_model(), ScriptedModel)


# ---------------------------------------------------------------- Anthropic's API, on Anthropic or elsewhere

def fake_anthropic_sdk(served="real-model-x"):
    """A stand-in for the anthropic package, so these tests need no install and
    no network. It records how the client was built and every request sent."""
    sdk = types.ModuleType("anthropic")
    sdk.APIError = type("APIError", (Exception,), {})
    sdk.built, sdk.sent = [], []

    def create(kind):
        def _create(**kwargs):
            sdk.sent.append((kind, kwargs))
            return types.SimpleNamespace(
                content=[types.SimpleNamespace(type="text", text="ANSWER: done")], stop_reason="end_turn",
                usage=types.SimpleNamespace(input_tokens=5, output_tokens=2), model=served)
        return _create

    def client(**kwargs):
        sdk.built.append(kwargs)
        return types.SimpleNamespace(messages=types.SimpleNamespace(create=create("plain")),
                                     beta=types.SimpleNamespace(messages=types.SimpleNamespace(create=create("beta"))))
    sdk.Anthropic = client
    return sdk


class AnthropicApiTests(FixtureCase):
    KEYS = ("AGENT_PROVIDER", "AGENT_MODEL", "AGENT_BASE_URL", "OPENROUTER_API_KEY", "GROQ_API_KEY",
            "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")

    def env(self, **values):
        clean = {k: v for k, v in os.environ.items() if k not in self.KEYS}
        return mock.patch.dict(os.environ, {**clean, **values}, clear=True)

    def test_another_server_with_a_bearer_token(self):
        sdk = fake_anthropic_sdk()
        with self.env(AGENT_BASE_URL="https://api.example.test/v1", ANTHROPIC_AUTH_TOKEN="test-token",
                      AGENT_MODEL="selected-large"), mock.patch.dict(sys.modules, {"anthropic": sdk}):
            model = llm.make_model(fallback=True)
            result = run("Is it open?", self.db, model, open_alert=ALERT, wiki_search=None)
        # The SDK adds /v1/messages itself; the token goes as Bearer, not as x-api-key
        self.assertEqual(sdk.built, [{"api_key": None, "auth_token": "test-token",
                                      "base_url": "https://api.example.test"}])
        kind, sent = sdk.sent[0]
        self.assertEqual(kind, "plain")                       # no Anthropic-only fallback beta
        self.assertNotIn("output_config", sent)               # nor Anthropic-only effort
        self.assertEqual(sent["model"], "selected-large")
        self.assertIn("api.example.test", model.provider)
        self.assertEqual(result["served_models"], ["real-model-x"])   # what answered, behind the alias

    def test_anthropic_itself_keeps_effort_and_fallback_unless_the_eval_turns_it_off(self):
        sdk = fake_anthropic_sdk()
        with self.env(ANTHROPIC_API_KEY="test-key"), mock.patch.dict(sys.modules, {"anthropic": sdk}):
            llm.make_model(fallback=True).next_turn("system", [], [{"role": "user", "content": "q"}])
            llm.make_model(fallback=False).next_turn("system", [], [{"role": "user", "content": "q"}])
        (kind1, sent1), (kind2, sent2) = sdk.sent
        self.assertEqual((kind1, sent1["fallbacks"]), ("beta", "default"))
        self.assertEqual(kind2, "plain")
        self.assertNotIn("fallbacks", sent2)
        self.assertEqual(sent2["output_config"], {"effort": "medium"})
        self.assertIsNone(sdk.built[0]["base_url"])

    def test_served_models_reach_the_report(self):
        records = [{"id": "lookup-1", "kind": "lookup", "status": "pass", "tool_calls": [], "hit_limit": False,
                    "blocked_actions": [], "citations": [], "usage": {"input_tokens": 1, "output_tokens": 1},
                    "served_models": ["real-model-x"], "answered_at": "2026-12-16T01:00:00"}]
        summary = agent_eval.summarize(records, "anthropic-compatible", "selected-large")
        self.assertEqual(summary["served_models"], ["real-model-x"])
        out = os.path.join(self.tmp, "results", "trial")
        agent_eval.write_report(summary, records, out)
        with open(out + ".md", encoding="utf-8") as f:
            self.assertIn("`real-model-x`", f.read())


class ClaudeCLICase(FixtureCase):
    """The Claude Code CLI provider and the web page's /api/ask, with the CLI replaced."""

    def cli(self, replies):
        """A fake `claude -p`: plays back JSON replies and records each prompt."""
        seen = []

        def run(args, prompt):
            seen.append({"args": args, "prompt": prompt})
            text = replies.pop(0)
            return json.dumps({"result": text, "is_error": False, "usage": {"input_tokens": 10, "output_tokens": 5},
                               "modelUsage": {"claude-sonnet-5-5": {}}})
        return llm.ClaudeCLI(run=run), seen

    def test_tool_call_then_answer(self):
        model, seen = self.cli([
            json.dumps({"tool_calls": [{"name": "follow_link", "input": {
                "object_type": "flight", "object_id": FLIGHT, "link_label": PREV_LEG}}]}),
            json.dumps({"answer": f"The previous leg {PREV} arrived 95 minutes late."})])
        out = run("Why is this flight late?", self.db, model, open_alert=ALERT, wiki_search=None)
        self.assertEqual([c["tool"] for c in out["tool_calls"]], ["follow_link"])
        self.assertIn(PREV, [c["id"] for c in out["citations"]])
        self.assertEqual(out["served_models"], ["claude-sonnet-5-5"])
        # The second prompt carries the tool result back to the model.
        self.assertIn("TOOL RESULT for call cli_1", seen[1]["prompt"])
        self.assertIn(PREV, seen[1]["prompt"])
        args = seen[0]["args"]
        self.assertEqual(args[args.index("--tools") + 1], "")          # the CLI's own tools are off

    def test_reply_with_text_around_the_json(self):
        model, _ = self.cli(['Sure! {"answer": "Done."} Hope that helps.'])
        out = run("Hi", self.db, model, wiki_search=None)
        self.assertEqual(out["answer"], "Done.")

    def test_cli_error_becomes_model_error(self):
        def run_cli(args, prompt):
            return json.dumps({"result": "usage limit reached", "is_error": True})
        out = run("Hi", self.db, llm.ClaudeCLI(run=run_cli), wiki_search=None)
        self.assertEqual(out["answer"], "")
        self.assertIn("usage limit reached", out["error"])

    def test_web_ask_returns_answer_steps_and_citations(self):
        import app
        self.db.row_factory = sqlite3.Row          # as app.connect() opens it
        model, _ = self.cli([
            json.dumps({"tool_calls": [{"name": "get_object", "input": {"object_type": "flight_alert", "object_id": ALERT}}]}),
            json.dumps({"answer": f"Alert {ALERT} is about flight {FLIGHT}."})])
        r = app.ask(self.db, "What is this alert about?", ALERT, model=model)
        self.assertEqual(r["answer"], f"Alert {ALERT} is about flight {FLIGHT}.")
        self.assertEqual(r["steps"][0]["tool"], "get_object")
        self.assertFalse(r["changed_alert"])
        self.assertEqual(r["provider"], "claude-cli")
        self.assertEqual(app.ask(self.db, "   ", ALERT, model=model)["error"], "Type a question first.")


if __name__ == "__main__":
    unittest.main()
