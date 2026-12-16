"""Evaluate retrieval and citations against wiki/eval_questions.json.

    python3 wiki/eval.py

Writes report/results/wiki_eval.json (per-question detail and the summary
numbers) and report/results/wiki_eval.md (a short human-readable table).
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


def evaluate(questions_path=QUESTIONS_PATH, k=3):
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

        ans = answer.answer(q["question"], k=k)
        expected_tag = f"[{q['page']} §{q['section']}]"
        cited = expected_tag in ans
        cited_correctly += cited

        rows.append({
            "id": q["id"], "question": q["question"],
            "expected_page": q["page"], "expected_section": q["section"],
            "retrieved": [{"page": r["page"], "section": r["section"]} for r in results],
            "hit_at_1": at1, "hit_at_3": at3,
            "answer": ans, "cited_correctly": cited,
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
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return json_path, md_path


if __name__ == "__main__":
    result = evaluate()
    json_path, md_path = write_reports(result)
    s = result["summary"]
    print(f"hit@1 = {s['hit_at_1']:.0%}, hit@3 = {s['hit_at_3']:.0%}, "
          f"cited correctly = {s['cited_correctly_share']:.0%}")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
