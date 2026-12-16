"""The one place that talks to a language model.

Every model below answers one question: given the system prompt, the tool
definitions and the conversation so far, what is the next turn? A turn is some
text, some tool calls, or both. run.py only ever sees a Turn, so swapping one
model for another changes nothing else.

Which model is used is set by the environment, never by a file in the repository:

    AGENT_PROVIDER   groq, anthropic or fake. Unset: groq if GROQ_API_KEY is set,
                     else anthropic if ANTHROPIC_API_KEY is set, else fake, so that
                     `make test` never touches the network.
    AGENT_MODEL      the model ID. Required for groq, whose model list changes:
                     `python -m agent.llm models` lists what is available now.
    AGENT_BASE_URL   for anthropic: another server that offers Anthropic's Messages API.
    GROQ_API_KEY, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN (Bearer)
                     the keys. Read here, never written anywhere.

Groq is called with urllib from the standard library, so it needs no install.
Claude needs Anthropic's SDK (pip install anthropic), imported only when used.
"""
import copy
import dataclasses
import json
import os
import sys
import time
import urllib.error
import urllib.request

GROQ_URL = "https://api.groq.com/openai/v1"
CLAUDE_DEFAULT_MODEL = "claude-opus-5-5"


class ModelError(Exception):
    """The model's API failed (network, rate limit, bad request). An eval counts
    this as an error, not as a wrong answer."""


@dataclasses.dataclass
class ToolCall:
    id: str
    name: str
    input: dict
    error: str = ""          # set when the model's arguments could not be read


@dataclasses.dataclass
class Turn:
    text: str
    tool_calls: list
    content: object          # the assistant message as the model sent it, to send back next time
    usage: dict = dataclasses.field(default_factory=dict)
    # The model the server says produced this turn. It can differ from the one
    # asked for (an alias such as "selected-large"), and the eval reports it.
    served_model: str = ""


# ---------------------------------------------------------------- Groq

def to_openai_tools(tool_specs):
    """Our tool definitions (name, description, input_schema) in OpenAI's shape."""
    return [{"type": "function",
             "function": {"name": t["name"], "description": t["description"], "parameters": t["input_schema"]}}
            for t in tool_specs]


def to_openai_messages(system, messages):
    """run.py's conversation in OpenAI's shape.

    run.py keeps the conversation in one shape whatever the model: a user
    message is a string, or a list of tool_result blocks (plus maybe a text
    note); an assistant message is whatever the model's Turn.content was, which
    for Groq is already an OpenAI message."""
    out = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "assistant":
            msg = m["content"]
            # Send back only what the API accepts as input; a reply can carry
            # extra fields (such as a model's reasoning) that a request may not.
            out.append({k: msg[k] for k in ("role", "content", "tool_calls") if msg.get(k) is not None})
        elif isinstance(m["content"], str):
            out.append({"role": "user", "content": m["content"]})
        else:
            for block in m["content"]:
                if block["type"] == "tool_result":
                    out.append({"role": "tool", "tool_call_id": block["tool_use_id"], "content": block["content"]})
                elif block["type"] == "text":
                    out.append({"role": "user", "content": block["text"]})
    return out


def from_openai_reply(data):
    """A Chat Completions response as a Turn."""
    msg = data["choices"][0]["message"]
    calls = []
    for tc in msg.get("tool_calls") or []:
        raw = tc["function"].get("arguments") or "{}"
        try:
            args, error = json.loads(raw), ""
            if not isinstance(args, dict):
                raise ValueError("not a JSON object")
        except ValueError as e:
            # A malformed call is the model's mistake, not a crash: run.py hands
            # this error back to the model as the tool's result.
            args, error = {"_unparsed_arguments": raw}, f"The arguments were not valid JSON ({e}): {raw[:200]}"
        calls.append(ToolCall(tc["id"], tc["function"]["name"], args, error))
    usage = data.get("usage") or {}
    return Turn(msg.get("content") or "", calls, msg,
                {"input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0)},
                served_model=data.get("model", ""))


class Groq:
    provider = "groq"

    def __init__(self, model=None, api_key=None, opener=urllib.request.urlopen, sleep=time.sleep,
                 max_retries=5, first_wait=2.0):
        self.key = api_key or os.environ.get("GROQ_API_KEY")
        if not self.key:
            raise RuntimeError("Set the environment variable GROQ_API_KEY to use Groq")
        self.model = model or os.environ.get("AGENT_MODEL")
        if not self.model:
            raise RuntimeError("Set AGENT_MODEL to a Groq model that supports tool use "
                               "(python -m agent.llm models lists them)")
        # opener and sleep are parameters so tests can play back canned replies without the network or the wait.
        self.opener, self.sleep = opener, sleep
        self.max_retries, self.first_wait = max_retries, first_wait

    def _request(self, method, path, body=None):
        req = urllib.request.Request(
            GROQ_URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json",
                     # Groq sits behind a proxy that refuses urllib's default User-Agent.
                     "User-Agent": "aviation-ontology-agent/1.0"})
        for attempt in range(self.max_retries + 1):
            try:
                with self.opener(req, timeout=120) as resp:
                    return json.loads(resp.read())
            except urllib.error.HTTPError as e:
                detail = _error_message(e)
                if e.code != 429:
                    raise ModelError(f"Groq HTTP {e.code}: {detail}") from None
                if attempt == self.max_retries:
                    raise ModelError(f"Groq rate limit: still HTTP 429 after {self.max_retries} retries: "
                                     f"{detail}") from None
                self.sleep(_retry_after(e) or self.first_wait * 2 ** attempt)
            except urllib.error.URLError as e:
                raise ModelError(f"Could not reach Groq: {e.reason}") from None

    def next_turn(self, system, tools, messages):
        data = self._request("POST", "/chat/completions", {
            "model": self.model, "messages": to_openai_messages(system, messages),
            "tools": to_openai_tools(tools), "tool_choice": "auto"})
        return from_openai_reply(data)

    def list_models(self):
        return sorted(m["id"] for m in self._request("GET", "/models")["data"])


def _retry_after(err):
    """Seconds to wait, from the retry-after header Groq sends with a 429, if any."""
    try:
        return float(err.headers.get("retry-after"))
    except (TypeError, ValueError, AttributeError):
        return None


def _error_message(err):
    try:
        return json.loads(err.read())["error"]["message"][:300]
    except Exception:            # the body is only for the message; any shape will do
        return err.reason


# ---------------------------------------------------------------- Claude

class Claude:
    """Anthropic's Messages API: Anthropic itself, or any server that offers the
    same API at another address (AGENT_BASE_URL).

    Keys: ANTHROPIC_API_KEY is sent as x-api-key, Anthropic's own scheme;
    ANTHROPIC_AUTH_TOKEN is sent as "Authorization: Bearer", which other
    servers of the same API often use instead.
    """
    provider = "anthropic"

    def __init__(self, model=None, effort="medium", max_tokens=16000, fallback=True):
        try:
            import anthropic
        except ImportError:
            raise RuntimeError("The Claude provider needs the Anthropic SDK: pip install anthropic") from None
        key, token = os.environ.get("ANTHROPIC_API_KEY"), os.environ.get("ANTHROPIC_AUTH_TOKEN")
        if not (key or token):
            raise RuntimeError("Set ANTHROPIC_API_KEY (Anthropic) or ANTHROPIC_AUTH_TOKEN (a Bearer token)")
        # The SDK appends /v1/messages itself, so an address given as ".../v1" loses that suffix.
        self.base_url = os.environ.get("AGENT_BASE_URL", "").rstrip("/").removesuffix("/v1") or None
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(api_key=key, auth_token=None if key else token, base_url=self.base_url)
        self.model = model or os.environ.get("AGENT_MODEL") or CLAUDE_DEFAULT_MODEL
        self.effort, self.max_tokens = effort, max_tokens
        # With fallback on, a request the model declines on policy grounds is
        # re-run on another model. An eval turns it off, so that every answer
        # comes from the model named in the results.
        self.fallback = fallback
        if self.base_url:
            self.provider = f"anthropic-compatible ({self.base_url})"

    def next_turn(self, system, tools, messages):
        args = dict(model=self.model, max_tokens=self.max_tokens, system=system, tools=tools, messages=messages)
        # Effort and fallbacks are Anthropic features of particular Claude models.
        # Another server, or a model behind an alias, may not accept them, so
        # they are sent to Anthropic only.
        anthropic_itself = self.base_url is None
        if anthropic_itself:
            args["output_config"] = {"effort": self.effort}
        try:
            if self.fallback and anthropic_itself:
                response = self.client.beta.messages.create(
                    **args, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            else:
                response = self.client.messages.create(**args)
        except self.anthropic.APIError as e:
            raise ModelError(f"Anthropic API: {e}") from None
        text = "".join(b.text for b in response.content if b.type == "text")
        if response.stop_reason == "refusal":
            text = text or "The model declined to answer this request."
        calls = [ToolCall(b.id, b.name, b.input) for b in response.content if b.type == "tool_use"]
        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
        return Turn(text, calls, response.content, usage, served_model=response.model)


# ---------------------------------------------------------------- fake

class ScriptedModel:
    """A fake model for tests: it plays back a fixed list of turns.

    Each step is a dict {"text": "...", "calls": [(tool name, input), ...]}, or a
    function that receives the conversation so far and returns such a dict, for
    a step that depends on what a tool returned. Every request is recorded in
    `seen`, so a test can check the prompt and the tool results it was given.
    With no steps it just answers that its script has ended.
    """
    provider = "fake"
    model = "scripted"

    def __init__(self, steps=()):
        self.steps = list(steps)
        self.seen = []
        self._next_id = 0

    def next_turn(self, system, tools, messages):
        self.seen.append({"system": system, "tools": tools, "messages": copy.deepcopy(messages)})
        step = self.steps.pop(0) if self.steps else {"text": "(the script has ended)"}
        if callable(step):
            step = step(messages)
        text = step.get("text", "")
        calls = []
        for name, args in step.get("calls", []):
            self._next_id += 1
            calls.append(ToolCall(f"call_{self._next_id}", name, args))
        content = ([{"type": "text", "text": text}] if text else []) + \
                  [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls]
        return Turn(text, calls, content)


def provider_name():
    """The provider the environment asks for; fake unless a key is set."""
    chosen = os.environ.get("AGENT_PROVIDER", "").strip().lower()
    if chosen:
        return chosen
    if os.environ.get("GROQ_API_KEY"):
        return "groq"
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "anthropic"
    return "fake"


def make_model(fallback=True):
    name = provider_name()
    if name == "groq":
        return Groq()
    if name == "anthropic":
        return Claude(fallback=fallback)
    if name == "fake":
        return ScriptedModel()
    raise RuntimeError(f"AGENT_PROVIDER must be groq, anthropic or fake, not {name!r}")


if __name__ == "__main__":
    if sys.argv[1:] == ["models"]:
        print("\n".join(Groq(model="(listing only)").list_models()))
    else:
        sys.exit("usage: python -m agent.llm models     list the models Groq serves now")
