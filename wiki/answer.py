"""Answer a question using only the top sections search.search() retrieves,
citing every claim as "[page §section]". If nothing relevant is found, say
so instead of guessing.

LLM access goes through one small adapter (the Model classes below), so the
real provider can be swapped without touching answer(). Tests use FakeModel,
a scripted stand-in that needs no network and no API key.
"""
import os

from wiki import search as search_mod

NOTHING_FOUND = "I don't have information about that in the wiki."

# Below this BM25 score, treat the top result as not actually relevant.
_RELEVANCE_FLOOR = 0.5

CITATION_RE = __import__("re").compile(r"\[[^\[\]]+ §[^\[\]]+\]")


class Model:
    """Adapter interface: generate(question, sections) -> answer text.

    `sections` is the list of dicts search.search() returns. Implementations
    should cite every section they use as "[page §section]".
    """

    def generate(self, question, sections):
        raise NotImplementedError


class FakeModel(Model):
    """Scripted model for tests: looks up a canned answer by (a substring of)
    the question, falling back to ExtractiveModel's behaviour otherwise."""

    def __init__(self, scripted=None):
        self.scripted = scripted or {}
        self._fallback = ExtractiveModel()

    def generate(self, question, sections):
        for key, response in self.scripted.items():
            if key.lower() in question.lower():
                return response
        return self._fallback.generate(question, sections)


class ExtractiveModel(Model):
    """No-API default: for each retrieved section, takes its first sentence
    and cites it. Deterministic and needs nothing installed, matching the
    rest of this project's standard-library-only approach."""

    def generate(self, question, sections):
        parts = []
        for s in sections:
            first_sentence = s["text"].strip().split(". ")[0].strip()
            if not first_sentence.endswith((".", ":")):
                first_sentence += "."
            parts.append(f"{first_sentence} [{s['page']} §{s['section']}]")
        return " ".join(parts)


class AnthropicModel(Model):
    """Real LLM adapter, used only if ANTHROPIC_API_KEY is set. Not used by
    tests. Kept separate so importing this module never requires the
    `anthropic` package or network access."""

    def __init__(self, api_key=None, model_name="claude-sonnet-5-5"):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise RuntimeError("AnthropicModel requires ANTHROPIC_API_KEY")
        self.model_name = model_name

    def generate(self, question, sections):
        import anthropic  # imported lazily: optional dependency, not in this project's stdlib-only core

        context = "\n\n".join(f"[{s['page']} §{s['section']}]\n{s['text']}" for s in sections)
        prompt = (
            "Answer the question using only the information in the sections below. "
            "Cite every claim you make with the section's tag, exactly as written, "
            "e.g. [page §section]. If the sections do not answer the question, say so.\n\n"
            f"Sections:\n{context}\n\nQuestion: {question}"
        )
        client = anthropic.Anthropic(api_key=self.api_key)
        resp = client.messages.create(
            model=self.model_name, max_tokens=500,
            messages=[{"role": "user", "content": prompt}])
        return resp.content[0].text


ANSWER_INSTRUCTIONS = (
    "You answer questions for flight-delay operations staff, using only the wiki "
    "sections you are given. Cite every claim with the section's tag, exactly as "
    "written, for example [sop §1. Setting an alert's priority]. Do not use outside "
    "knowledge. If the sections do not answer the question, reply exactly: "
    + NOTHING_FOUND + " Keep the answer to three sentences or fewer."
)


def _sections_prompt(question, sections):
    context = "\n\n".join(f"[{s['page']} §{s['section']}]\n{s['text']}" for s in sections)
    return f"Sections:\n{context}\n\nQuestion: {question}"


class ClaudeCLIModel(Model):
    """Real LLM through the Claude Code CLI (`claude -p`), billed to the account the
    CLI is logged in to. Needs no API key in the environment. The CLI runs with no
    tools, no MCP servers and no settings files, and with our own system prompt,
    so the model sees only the instructions and the retrieved sections.

    `run` is injectable so tests can replace the subprocess call."""

    def __init__(self, model_name="sonnet", run=None):
        self.model_name = model_name
        self._run = run or self._subprocess
        self.calls = []          # per call: served model IDs and reported cost

    @staticmethod
    def _subprocess(args, prompt):
        import subprocess
        done = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=300)
        if done.returncode != 0:
            raise RuntimeError(f"claude CLI failed ({done.returncode}): {done.stderr.strip()[:300]}")
        return done.stdout

    def generate(self, question, sections):
        import json
        args = ["claude", "-p", "--model", self.model_name, "--tools", "",
                "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
                "--system-prompt", ANSWER_INSTRUCTIONS, "--output-format", "json"]
        out = json.loads(self._run(args, _sections_prompt(question, sections)))
        if out.get("is_error"):
            raise RuntimeError(f"claude CLI returned an error: {str(out.get('result'))[:300]}")
        self.calls.append({"served_models": sorted((out.get("modelUsage") or {}).keys()),
                           "cost_usd": out.get("total_cost_usd")})
        return out.get("result", "").strip()


def _default_model():
    return ExtractiveModel()


def answer(question, k=3, model=None, search_fn=None, add_missing_citations=True):
    """Answer `question`, citing every claim as "[page §section]".

    Returns a plain string. If no relevant section is found, returns
    NOTHING_FOUND instead of guessing. The evaluation of a real LLM passes
    add_missing_citations=False, so it measures the citations the model wrote
    itself rather than the ones the safety net below adds.
    """
    search_fn = search_fn or search_mod.search
    results = search_fn(question, k)
    if not results or results[0]["score"] < _RELEVANCE_FLOOR:
        return NOTHING_FOUND

    model = model or _default_model()
    text = model.generate(question, results)

    # Safety net: if the model (a real LLM, say) forgot to cite, append
    # citations for the sections it was given so every answer still names
    # its sources.
    if add_missing_citations and text != NOTHING_FOUND and not CITATION_RE.search(text):
        cites = " ".join(f"[{s['page']} §{s['section']}]" for s in results)
        text = f"{text} {cites}"
    return text
