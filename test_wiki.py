"""Checks for the LLM wiki: page generation, search ranking, citation
format, and the fake model used in place of a real LLM.

    python3 test_wiki.py
"""
import os
import re
import shutil
import tempfile
import unittest

import ontology
from wiki import answer, generate, search

HERE = os.path.dirname(os.path.abspath(__file__))
CITATION_RE = re.compile(r"\[[^\[\]]+ §[^\[\]]+\]")


class GenerationCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_one_page_per_object_type(self):
        written = generate.generate(self.tmp)
        self.assertEqual({os.path.basename(p) for p in written},
                         {f"{name}.md" for name in ontology.OBJECT_TYPES})

    def test_properties_match_ontology(self):
        generate.generate(self.tmp)
        with open(os.path.join(self.tmp, "airline.md"), encoding="utf-8") as f:
            content = f.read()
        for prop in ontology.OBJECT_TYPES["airline"]["properties"]:
            self.assertIn(f"**{prop}**", content)

    def test_actions_section_only_where_actions_exist(self):
        generate.generate(self.tmp)
        with open(os.path.join(self.tmp, "flight_alert.md"), encoding="utf-8") as f:
            alert_content = f.read()
        with open(os.path.join(self.tmp, "airline.md"), encoding="utf-8") as f:
            airline_content = f.read()
        self.assertIn("## 3. Actions and rules", alert_content)
        self.assertIn("Resolve", alert_content)
        self.assertNotIn("## 3.", airline_content)

    def test_links_both_directions(self):
        # flight has an outgoing self-link ("Previous leg...") and an incoming
        # one ("Next leg..."), plus an incoming link from flight_alert.
        generate.generate(self.tmp)
        with open(os.path.join(self.tmp, "flight.md"), encoding="utf-8") as f:
            content = f.read()
        self.assertIn("Previous leg of the same aircraft", content)
        self.assertIn("Next leg of the same aircraft", content)
        self.assertIn("Alerts for this flight", content)


class SearchCase(unittest.TestCase):
    def test_ranking_on_a_known_query(self):
        results = search.search("What priority should a 4-hour delay get?", k=3)
        self.assertTrue(results)
        top = results[0]
        self.assertEqual(top["page"], "sop")
        self.assertTrue(top["section"].startswith("1."))
        self.assertGreater(top["score"], 0)

    def test_results_are_ordered_best_first(self):
        results = search.search("How is a flight's previous leg found?", k=3)
        scores = [r["score"] for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_result_shape(self):
        results = search.search("resolution note", k=2)
        for r in results:
            self.assertEqual(set(r), {"page", "section", "text", "score"})

    def test_irrelevant_query_returns_nothing(self):
        results = search.search("What is the capital of France?", k=3)
        self.assertEqual(results, [])

    def test_stemmer_does_not_mangle_non_plural_words(self):
        # "previous" is not the plural of "previou"; a naive trailing-s
        # stripper would wrongly conflate it with an unrelated word.
        self.assertEqual(search._stem("previous"), "previous")
        self.assertEqual(search._stem("status"), "status")
        self.assertEqual(search._stem("flights"), "flight")

    def test_tokenize_drops_stray_single_letters(self):
        # "[a-z0-9]+" splits "flight's" into "flight" and "s"; the lone "s"
        # should not become a token.
        self.assertEqual(search._tokenize("flight's previous leg"), ["flight", "previous", "leg"])

    def test_search_over_a_custom_pages_dir(self):
        tmp = tempfile.mkdtemp()
        try:
            with open(os.path.join(tmp, "only.md"), "w", encoding="utf-8") as f:
                f.write("# Only page\n\n## 1. Zebra crossing rules\nZebras only cross here.\n")
            index = search.BM25Index(search.load_sections(tmp))
            results = index.search("zebra crossing", k=3)
            self.assertEqual(results[0]["page"], "only")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class CitationFormatCase(unittest.TestCase):
    def test_answer_cites_page_and_section(self):
        text = answer.answer("When is a previous leg not linked?")
        self.assertRegex(text, CITATION_RE)
        self.assertIn("[data_definitions §2. How the previous leg is derived]", text)

    def test_no_relevant_section_says_so_instead_of_guessing(self):
        text = answer.answer("What is the capital of France?")
        self.assertEqual(text, answer.NOTHING_FOUND)
        self.assertNotRegex(text, CITATION_RE)


class FakeModelCase(unittest.TestCase):
    def test_fake_model_is_used_when_passed_in(self):
        fake = answer.FakeModel({"priority": "Use the team's threshold table. [sop §1. test]"})
        text = answer.answer("What priority should this get?", model=fake)
        self.assertIn("Use the team's threshold table.", text)

    def test_fake_model_adds_citation_if_missing(self):
        fake = answer.FakeModel({"priority": "Use the team's threshold table."})
        text = answer.answer("What priority should this get?", model=fake)
        self.assertRegex(text, CITATION_RE)

    def test_fake_model_falls_back_to_extractive(self):
        fake = answer.FakeModel()  # no scripted answers at all
        text = answer.answer("What priority should a 4-hour delay get?", model=fake)
        self.assertRegex(text, CITATION_RE)

    def test_safety_net_can_be_turned_off(self):
        # The LLM evaluation measures the model's own citations, so the net must stay out of the way.
        fake = answer.FakeModel({"priority": "Use the team's threshold table."})
        text = answer.answer("What priority should this get?", model=fake, add_missing_citations=False)
        self.assertNotRegex(text, CITATION_RE)


class ClaudeCLIModelCase(unittest.TestCase):
    """The CLI adapter, with the subprocess replaced: no network, no account needed."""

    def fake_run(self, reply):
        seen = {}

        def run(args, prompt):
            seen["args"], seen["prompt"] = args, prompt
            return reply
        return run, seen

    def test_sends_sections_and_reads_result(self):
        import json
        run, seen = self.fake_run(json.dumps({
            "result": "High. [sop §1. Setting an alert's priority]", "is_error": False,
            "modelUsage": {"claude-sonnet-5-5": {}}, "total_cost_usd": 0.01}))
        model = answer.ClaudeCLIModel(run=run)
        text = model.generate("What priority?", [{"page": "sop", "section": "1. Setting an alert's priority",
                                                  "text": "High: 180 minutes or more.", "score": 3.0}])
        self.assertEqual(text, "High. [sop §1. Setting an alert's priority]")
        self.assertIn("[sop §1. Setting an alert's priority]\nHigh: 180 minutes or more.", seen["prompt"])
        self.assertEqual(seen["args"][seen["args"].index("--tools") + 1], "")      # no tools
        self.assertEqual(model.calls, [{"served_models": ["claude-sonnet-5-5"], "cost_usd": 0.01}])

    def test_cli_error_is_raised_not_answered(self):
        import json
        run, _ = self.fake_run(json.dumps({"result": "rate limited", "is_error": True}))
        with self.assertRaises(RuntimeError):
            answer.ClaudeCLIModel(run=run).generate("q", [{"page": "p", "section": "1. s", "text": "t", "score": 1}])


if __name__ == "__main__":
    unittest.main()
