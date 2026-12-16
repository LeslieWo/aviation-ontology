"""Search the wiki pages and rank sections with BM25.

    from wiki import search
    search.search("how do I set priority", k=3)

Contract with the agent (do not change this signature): search(query, k=3)
returns a list of dicts, each {"page": str, "section": str, "text": str,
"score": float}, best first.

Pages are split into sections on "## N. Title" headers. Ranking uses BM25,
implemented with only the Python standard library (math, re, collections),
so this runs with nothing to install. An optional embedding ranker can be
turned on with use_embeddings=True; it reads its API key from the
WIKI_EMBEDDING_API_KEY environment variable and is never committed.
"""
import collections
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PAGES_DIR = os.path.join(HERE, "pages")

_SECTION_RE = re.compile(r"^## (\d+)\.\s+(.+?)\s*$", re.MULTILINE)
_WORD_RE = re.compile(r"[a-z0-9]+")

# BM25 parameters, standard defaults.
_K1 = 1.5
_B = 0.75

# A short stopword list so generic question words ("what", "is", "the") do not
# drag in unrelated sections just because they appear everywhere.
_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "what", "when", "where", "who", "why", "how", "which", "does", "do",
    "did", "to", "of", "in", "on", "for", "and", "or", "it", "its", "this",
    "that", "these", "those", "as", "at", "by", "with", "from", "not",
    "can", "should", "would", "will", "may", "might", "if", "than",
}


def _stem(word):
    """Light, cheap stemming: just strip a trailing plural 's', so "flights"
    and "flight" count as the same term. No stdlib stemmer exists, and a
    real one (e.g. Porter) is overkill for a few dozen short pages.

    Words that end in 's' but are not plurals (previous, status, basis, ...)
    are left alone: stripping their 's' would wrongly conflate them with an
    unrelated word that happens to share the resulting stem.
    """
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is", "os")):
        return word[:-1]
    return word


def _tokenize(text):
    # len(w) > 1 drops stray single letters, e.g. the "s" left over when
    # "[a-z0-9]+" splits "flight's" into "flight" and "s".
    return [_stem(w) for w in _WORD_RE.findall(text.lower()) if w not in _STOPWORDS and len(w) > 1]


class Section:
    __slots__ = ("page", "number", "title", "text")

    def __init__(self, page, number, title, text):
        self.page = page
        self.number = number
        self.title = title
        self.text = text

    @property
    def label(self):
        return f"{self.number}. {self.title}"


def load_sections(pages_dir=PAGES_DIR):
    """Read every *.md file in pages_dir and split it into Section objects."""
    sections = []
    for name in sorted(os.listdir(pages_dir)):
        if not name.endswith(".md"):
            continue
        page = name[:-3]
        with open(os.path.join(pages_dir, name), encoding="utf-8") as f:
            content = f.read()
        matches = list(_SECTION_RE.finditer(content))
        for i, m in enumerate(matches):
            start = m.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
            body = content[start:end].strip()
            sections.append(Section(page, m.group(1), m.group(2), body))
    return sections


class BM25Index:
    """BM25 over a fixed list of Section objects."""

    def __init__(self, sections):
        self.sections = sections
        self.doc_tokens = [_tokenize(s.title + " " + s.text) for s in sections]
        self.doc_lens = [len(toks) for toks in self.doc_tokens]
        self.avgdl = (sum(self.doc_lens) / len(self.doc_lens)) if self.doc_lens else 0.0
        self.df = collections.Counter()
        for toks in self.doc_tokens:
            for term in set(toks):
                self.df[term] += 1
        self.n = len(sections)

    def _idf(self, term):
        n_q = self.df.get(term, 0)
        return math.log((self.n - n_q + 0.5) / (n_q + 0.5) + 1)

    def score(self, query_tokens, i):
        toks = self.doc_tokens[i]
        if not toks:
            return 0.0
        counts = collections.Counter(toks)
        dl = self.doc_lens[i]
        total = 0.0
        for term in query_tokens:
            if term not in counts:
                continue
            f = counts[term]
            idf = self._idf(term)
            denom = f + _K1 * (1 - _B + _B * dl / (self.avgdl or 1))
            total += idf * (f * (_K1 + 1)) / denom
        return total

    def search(self, query, k=3):
        query_tokens = _tokenize(query)
        scored = [(self.score(query_tokens, i), i) for i in range(self.n)]
        scored = [(sc, i) for sc, i in scored if sc > 0]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        out = []
        for sc, i in scored[:k]:
            s = self.sections[i]
            out.append({"page": s.page, "section": s.label, "text": s.text, "score": sc})
        return out


_index = None


def _get_index():
    global _index
    if _index is None:
        _index = BM25Index(load_sections())
    return _index


def reset_index():
    """Drop the cached index so the next search() rebuilds it from disk."""
    global _index
    _index = None


def _embedding_search(query, k):
    """Optional embedding-based ranker. Off by default; needs an API key in
    WIKI_EMBEDDING_API_KEY. Kept separate so the default path never needs
    network access or an API key."""
    raise NotImplementedError(
        "Embedding search is not wired to a provider in this project. "
        "Set WIKI_EMBEDDING_API_KEY and implement a provider call here to enable it.")


def search(query, k=3, use_embeddings=False):
    """Return up to k sections most relevant to query, best first.

    Each result is {"page": str, "section": str, "text": str, "score": float}.
    """
    if use_embeddings:
        if not os.environ.get("WIKI_EMBEDDING_API_KEY"):
            raise RuntimeError("use_embeddings=True requires WIKI_EMBEDDING_API_KEY to be set")
        return _embedding_search(query, k)
    return _get_index().search(query, k)
