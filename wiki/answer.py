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


def _default_model():
    return ExtractiveModel()


def answer(question, k=3, model=None, search_fn=None):
    """Answer `question`, citing every claim as "[page §section]".

    Returns a plain string. If no relevant section is found, returns
    NOTHING_FOUND instead of guessing.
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
    if not CITATION_RE.search(text):
        cites = " ".join(f"[{s['page']} §{s['section']}]" for s in results)
        text = f"{text} {cites}"
    return text
