"""The one place that talks to a language model.

Every model below answers one question: given the system prompt, the tool
definitions and the conversation so far, what is the next turn? A turn is some
text, some tool calls, or both. run.py only ever sees a Turn, so swapping one
model for another changes nothing else.

Which model is used is set by the environment, never by a file in the repository:

    AGENT_PROVIDER   openrouter, groq, anthropic, claude-cli or fake. claude-cli uses the
                     logged-in Claude Code CLI and needs no key. Unset: the first of those
                     whose key is set, else fake, so that `make test` never touches
                     the network.
    AGENT_MODEL      the model ID. Required for openrouter and groq, whose model lists
                     change: `python -m agent.llm models` lists what Groq serves now.
    AGENT_BASE_URL   for anthropic: another server that offers Anthropic's Messages API.
    OPENROUTER_API_KEY, GROQ_API_KEY, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN (Bearer)
                     the keys. Read here, never written anywhere.

OpenRouter and Groq share OpenAI's Chat Completions format and are called with
urllib from the standard library, so they need no install. Claude needs
Anthropic's SDK (pip install anthropic), imported only when used.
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
OPENROUTER_URL = "https://openrouter.ai/api/v1"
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
    if not data.get("choices"):
        # OpenRouter can answer HTTP 200 with an error body when the model's host fails.
        raise ModelError(f"No reply from the model: {json.dumps(data.get('error', data))[:300]}")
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
    # OpenRouter also says which host ran the model; the model itself is in "model".
    served = data.get("model", "") + (f" via {data['provider']}" if data.get("provider") else "")
    return Turn(msg.get("content") or "", calls, msg,
                {"input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0)},
                served_model=served)


class OpenAICompatible:
    """A server with OpenAI's Chat Completions API. Groq and OpenRouter below
    differ only in their address, the name of their key, and an extra field."""
    provider, base_url, key_env, extra_body = "", "", "", {}

    def __init__(self, model=None, api_key=None, opener=urllib.request.urlopen, sleep=time.sleep,
                 max_retries=5, first_wait=2.0, max_wait=3600.0):
        self.key = api_key or os.environ.get(self.key_env)
        if not self.key:
            raise RuntimeError(f"Set the environment variable {self.key_env} to use {self.provider}")
        self.model = model or os.environ.get("AGENT_MODEL")
        if not self.model:
            raise RuntimeError(f"Set AGENT_MODEL to a {self.provider} model that supports tool use")
        # opener and sleep are parameters so tests can play back canned replies without the network or the wait.
        self.opener, self.sleep = opener, sleep
        # A server that asks for a wait longer than max_wait (a daily limit, say)
        # fails the question now; `python -m agent.eval run --resume` retries it later.
        self.max_retries, self.first_wait, self.max_wait = max_retries, first_wait, max_wait

    def _request(self, method, path, body=None):
        req = urllib.request.Request(
            self.base_url + path, method=method, data=None if body is None else json.dumps(body).encode(),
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
                    raise ModelError(f"{self.provider} HTTP {e.code}: {detail}") from None
                if attempt == self.max_retries:
                    raise ModelError(f"{self.provider} rate limit: still HTTP 429 after {self.max_retries} "
                                     f"retries: {detail}") from None
                wait = _retry_after(e) or self.first_wait * 2 ** attempt
                if wait > self.max_wait:
                    raise ModelError(f"{self.provider} rate limit: asked to wait {wait / 3600:.1f} h: "
                                     f"{detail}") from None
                self.sleep(wait)
            except urllib.error.URLError as e:
                raise ModelError(f"Could not reach {self.provider}: {e.reason}") from None

    def next_turn(self, system, tools, messages):
        data = self._request("POST", "/chat/completions", {
            "model": self.model, "messages": to_openai_messages(system, messages),
            "tools": to_openai_tools(tools), "tool_choice": "auto", **self.extra_body})
        return from_openai_reply(data)

    def list_models(self):
        return sorted(m["id"] for m in self._request("GET", "/models")["data"])


class Groq(OpenAICompatible):
    provider, base_url, key_env = "groq", GROQ_URL, "GROQ_API_KEY"


class OpenRouter(OpenAICompatible):
    provider, base_url, key_env = "openrouter", OPENROUTER_URL, "OPENROUTER_API_KEY"
    # OpenRouter treats tools as a preference: a host that does not support them
    # would silently drop them, leaving an agent with no tools. require_parameters
    # sends the request only to hosts that do. No "models" list is sent, so
    # OpenRouter never answers with a different model than the one asked for.
    extra_body = {"provider": {"require_parameters": True}}


def _retry_after(err):
    """Seconds to wait before retrying a 429, if the server says: Groq sends
    retry-after in seconds; OpenRouter sometimes sends only X-RateLimit-Reset,
    the time the limit resets in milliseconds since 1970."""
    headers = getattr(err, "headers", None) or {}
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        pass
    try:
        return max(0.0, float(headers.get("X-RateLimit-Reset")) / 1000 - time.time())
    except (TypeError, ValueError):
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


# ---------------------------------------------------------------- Claude Code CLI

CLI_PROTOCOL = """You can call tools. Reply with ONE JSON object and nothing else.
To call tools: {"tool_calls": [{"name": "<tool name>", "input": {...}}]}
To finish: {"answer": "<your answer to the user>"}
Use only the tools listed below, with inputs that match their schemas. Tool results
come back in the next message. Never invent a tool result.

Tools:
"""


def _transcript(messages):
    """The conversation as plain text, since the CLI takes one prompt per call."""
    lines = []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            lines.append(f"USER: {content}")
            continue
        for block in content:
            kind = block.get("type") if isinstance(block, dict) else None
            if kind == "text":
                lines.append(("ASSISTANT: " if m["role"] == "assistant" else "NOTE: ") + block["text"])
            elif kind == "tool_use":
                lines.append(f"ASSISTANT called {block['name']} {json.dumps(block['input'], ensure_ascii=False)}"
                             f" (call {block['id']})")
            elif kind == "tool_result":
                lines.append(f"TOOL RESULT for call {block['tool_use_id']}: {block['content']}")
    return "\n".join(lines)


def _first_json_object(text):
    """The first {...} in the reply, so a stray sentence around it does no harm."""
    start = text.find("{")
    while start != -1:
        depth = 0
        for i in range(start, len(text)):
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except ValueError:
                    break
        start = text.find("{", start + 1)
    return None


class ClaudeCLI:
    """Claude through the Claude Code CLI (`claude -p`), billed to the account the CLI
    is logged in to, so it needs no API key. The CLI runs with no tools of its own,
    no MCP servers and no settings files; our tools are described in the prompt and
    the model asks for them in JSON, which this class turns into ToolCalls.

    `run` is injectable so tests replace the subprocess call."""
    provider = "claude-cli"

    def __init__(self, model=None, run=None):
        self.model = model or os.environ.get("AGENT_MODEL") or "sonnet"
        self._run = run or self._subprocess
        self._next_id = 0

    @staticmethod
    def _subprocess(args, prompt):
        import subprocess
        try:
            done = subprocess.run(args, input=prompt, capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ModelError(f"claude CLI: {e}") from None
        if done.returncode != 0:
            raise ModelError(f"claude CLI exited with {done.returncode}: {done.stderr.strip()[:300]}")
        return done.stdout

    def next_turn(self, system, tools, messages):
        tool_text = "\n".join(f"- {t['name']}: {t['description']}\n  input schema: "
                              f"{json.dumps(t['input_schema'], ensure_ascii=False)}" for t in tools)
        args = ["claude", "-p", "--model", self.model, "--tools", "", "--no-session-persistence",
                "--strict-mcp-config", "--setting-sources", "",
                "--system-prompt", system + "\n\n" + CLI_PROTOCOL + tool_text, "--output-format", "json"]
        out = json.loads(self._run(args, _transcript(messages)))
        if out.get("is_error"):
            raise ModelError(f"claude CLI: {str(out.get('result'))[:300]}")
        reply = _first_json_object(out.get("result") or "") or {"answer": out.get("result") or ""}
        calls = []
        for c in reply.get("tool_calls") or []:
            self._next_id += 1
            calls.append(ToolCall(f"cli_{self._next_id}", c.get("name", ""), c.get("input") or {}))
        text = "" if calls else str(reply.get("answer", ""))
        content = ([{"type": "text", "text": text}] if text else []) + \
                  [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input} for c in calls]
        usage = out.get("usage") or {}
        served = sorted((out.get("modelUsage") or {}).keys())
        return Turn(text, calls, content,
                    {"input_tokens": usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0)
                     + usage.get("cache_read_input_tokens", 0),
                     "output_tokens": usage.get("output_tokens", 0)},
                    served_model=", ".join(served))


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
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.environ.get("GROQ_API_KEY"):
        return "groq"
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "anthropic"
    return "fake"


def make_model(fallback=True):
    name = provider_name()
    if name == "openrouter":
        return OpenRouter()
    if name == "groq":
        return Groq()
    if name == "anthropic":
        return Claude(fallback=fallback)
    if name == "claude-cli":
        return ClaudeCLI()
    if name == "fake":
        return ScriptedModel()
    raise RuntimeError(f"AGENT_PROVIDER must be openrouter, groq, anthropic, claude-cli or fake, not {name!r}")


if __name__ == "__main__":
    if sys.argv[1:] == ["models"]:
        print("\n".join(Groq(model="(listing only)").list_models()))
    else:
        sys.exit("usage: python -m agent.llm models     list the models Groq serves now")
