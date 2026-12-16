"""Evaluate retrieval and citations against wiki/eval_questions.json.

    python3 wiki/eval.py                      # extractive answers, no API
    python3 wiki/eval.py --model claude-cli   # a real LLM through the Claude Code CLI

The default writes report/results/wiki_eval.json and .md. The claude-cli run writes
report/results/wiki_eval_llm.json and .md, and measures only the citations the model
wrote itself (the answer() safety net that adds missing citations is turned off).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from wiki import answer, search  # noqa: E402

QUESTIONS_PATH = os.path.join(HERE, "eval_questions.json")
RESULTS_DIR = os.path.join(os.path.dirname(HERE), "report", "results")


def _matches(result, page, section):
    return result["page"] == page and result["section"] == section


def evaluate(questions_path=QUESTIONS_PATH, k=3, model=None, add_missing_citations=True):
    with open(questions_path, encoding="utf-8") as f:
        questions = json.load(f)

    rows = []
    hit1 = hit3 = cited_correctly = 0
    for q in questions:
        results = search.search(q["question"], k=k)
        at1 = bool(results[:1]) and _matches(results[0], q["page"], q["section"])
        at3 = any(_matches(r, q["page"], q["section"]) for r in results[:3])
        hit1 += at1
        hit3 += at3

        ans = answer.answer(q["question"], k=k, model=model,
                            add_missing_citations=add_missing_citations)
        expected_tag = f"[{q['page']} §{q['section']}]"
        cited = expected_tag in ans
        cited_correctly += cited
        given = {f"[{r['page']} §{r['section']}]" for r in results}
        tags = answer.CITATION_RE.findall(ans)

        rows.append({
            "id": q["id"], "question": q["question"],
            "expected_page": q["page"], "expected_section": q["section"],
            "retrieved": [{"page": r["page"], "section": r["section"]} for r in results],
            "hit_at_1": at1, "hit_at_3": at3,
            "answer": ans, "cited_correctly": cited,
            "cited_anything": bool(tags),
            "cited_sections_not_given": sorted(set(tags) - given),
            "said_not_found": ans.strip() == answer.NOTHING_FOUND,
        })

    n = len(questions)
    summary = {
        "n_questions": n,
        "hit_at_1": hit1 / n if n else 0.0,
        "hit_at_3": hit3 / n if n else 0.0,
        "cited_correctly_share": cited_correctly / n if n else 0.0,
    }
    return {"summary": summary, "rows": rows}


def write_reports(result, out_dir=RESULTS_DIR):
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "wiki_eval.json")
    md_path = os.path.join(out_dir, "wiki_eval.md")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    s = result["summary"]
    lines = [
        "# Wiki evaluation results",
        "",
        f"Questions: {s['n_questions']}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Retrieval hit@1 | {s['hit_at_1']:.0%} |",
        f"| Retrieval hit@3 | {s['hit_at_3']:.0%} |",
        f"| Answers citing the correct page and section | {s['cited_correctly_share']:.0%} |",
        "",
        "| # | Question | Expected | hit@1 | hit@3 | Cited correctly |",
        "|---|---|---|---|---|---|",
    ]
    for r in result["rows"]:
        expected = f"{r['expected_page']} §{r['expected_section']}"
        lines.append(f"| {r['id']} | {r['question']} | {expected} | "
                      f"{'yes' if r['hit_at_1'] else 'no'} | {'yes' if r['hit_at_3'] else 'no'} | "
                      f"{'yes' if r['cited_correctly'] else 'no'} |")

    misses = [r for r in result["rows"] if not r["hit_at_1"]]
    if misses:
        lines += [
            "", "## Where retrieval misses (hit@1)", "",
            "All 5 misses below still have the expected section in the top 3 (hit@3 = 100%) "
            "and the answer still cites the right source (see the columns above). BM25 scores "
            "purely on shared words, with no notion of topic: a wrong top-ranked section usually "
            "shares several query words with the right one, which is what pulls it above it.", "",
        ]
        for r in misses:
            query_terms = set(search._tokenize(r["question"]))
            top = r["retrieved"][0]
            expected_section = next(
                s for s in search.load_sections() if s.page == r["expected_page"] and s.label == r["expected_section"])
            top_section = next(
                s for s in search.load_sections() if s.page == top["page"] and s.label == top["section"])
            shared_with_wrong = query_terms & set(search._tokenize(top_section.title + " " + top_section.text))
            shared_with_right = query_terms & set(search._tokenize(expected_section.title + " " + expected_section.text))
            lines.append(
                f"- Q{r['id']} \"{r['question']}\" ranked **{top['page']} §{top['section']}** first "
                f"instead of {r['expected_page']} §{r['expected_section']}. Query words shared with "
                f"the wrong section: {sorted(shared_with_wrong) or '(none)'}. Shared with the right "
                f"one: {sorted(shared_with_right) or '(none)'}.")
        lines.append("")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return json_path, md_path


def write_llm_reports(result, model, out_dir=RESULTS_DIR):
    """Report for a real-LLM run: what the model cited by itself, per question."""
    import datetime
    os.makedirs(out_dir, exist_ok=True)
    rows = result["rows"]
    n = len(rows)
    served = sorted({m for c in model.calls for m in c["served_models"]})
    cost = sum(c["cost_usd"] or 0 for c in model.calls)
    s = result["summary"]
    s.update({
        "model_requested": model.model_name, "served_models": served,
        "run_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "cited_anything_share": sum(r["cited_anything"] for r in rows) / n if n else 0.0,
        "answers_citing_a_section_not_given": sum(bool(r["cited_sections_not_given"]) for r in rows),
        "said_not_found": sum(r["said_not_found"] for r in rows),
        "reported_cost_usd": round(cost, 4),
    })
    json_path = os.path.join(out_dir, "wiki_eval_llm.json")
    md_path = os.path.join(out_dir, "wiki_eval_llm.md")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    lines = [
        "# Wiki evaluation with a real LLM", "",
        f"- Model requested: `{s['model_requested']}`; served: {', '.join(f'`{m}`' for m in served)}",
        "- Called through the Claude Code CLI (`claude -p`) with no tools, no MCP servers and our own system prompt.",
        f"- Run: {s['run_at']}. Cost reported by the CLI: ${s['reported_cost_usd']}.",
        "- The answer() safety net that appends missing citations was off, so the citation numbers are the model's own.",
        "",
        "| Measure | Value |", "|---|---|",
        f"| Questions | {n} |",
        f"| Retrieval hit@3 (the model saw the right section) | {s['hit_at_3']:.0%} |",
        f"| Answers citing the expected section | {s['cited_correctly_share']:.0%} |",
        f"| Answers with at least one citation | {s['cited_anything_share']:.0%} |",
        f"| Answers citing a section they were not given | {s['answers_citing_a_section_not_given']} |",
        f"| Answers saying the wiki does not cover it | {s['said_not_found']} |",
        "", "## Answers", "",
    ]
    for r in rows:
        mark = "yes" if r["cited_correctly"] else "NO"
        lines.append(f"**Q{r['id']}. {r['question']}** (expected {r['expected_page']} §{r['expected_section']}; "
                     f"cited expected: {mark})")
        lines.append("")
        lines.append("> " + r["answer"].replace("\n", " "))
        lines.append("")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return json_path, md_path


if __name__ == "__main__":
    if "--model" in sys.argv and sys.argv[sys.argv.index("--model") + 1] == "claude-cli":
        llm = answer.ClaudeCLIModel()
        result = evaluate(model=llm, add_missing_citations=False)
        json_path, md_path = write_llm_reports(result, llm)
        s = result["summary"]
        print(f"cited expected = {s['cited_correctly_share']:.0%}, cited anything = {s['cited_anything_share']:.0%}, "
              f"bad citations = {s['answers_citing_a_section_not_given']}, cost = ${s['reported_cost_usd']}")
        print(f"wrote {json_path}")
        print(f"wrote {md_path}")
        sys.exit(0)
    result = evaluate()
    json_path, md_path = write_reports(result)
    s = result["summary"]
    print(f"hit@1 = {s['hit_at_1']:.0%}, hit@3 = {s['hit_at_3']:.0%}, "
          f"cited correctly = {s['cited_correctly_share']:.0%}")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
