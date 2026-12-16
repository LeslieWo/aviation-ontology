"""The one place that talks to a language model.

Both models below answer one question: given the system prompt, the tool
definitions and the conversation so far, what is the next turn? A turn is some
text, some tool calls, or both. run.py only ever sees a Turn, so swapping the
real model for the scripted fake changes nothing else.

The real model is Claude through Anthropic's Python SDK. It is imported only
when a Claude object is created, so the rest of the project, and `make test`,
still need nothing beyond the standard library and no network.

    pip install anthropic
    set ANTHROPIC_API_KEY in the environment (never in a file in this repository)
    optional: AGENT_MODEL to use another model than the default
"""
import copy
import dataclasses
import os

DEFAULT_MODEL = "claude-opus-5-5"


@dataclasses.dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclasses.dataclass
class Turn:
    text: str
    tool_calls: list
    content: list            # the assistant message exactly as the model sent it, to send back next time
    usage: dict = dataclasses.field(default_factory=dict)


class Claude:
    def __init__(self, model=None, effort="medium", max_tokens=16000):
        try:
            import anthropic
        except ImportError:
            raise RuntimeError("The real model needs the Anthropic SDK: pip install anthropic") from None
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("Set the environment variable ANTHROPIC_API_KEY to run the real model")
        self.client = anthropic.Anthropic(api_key=key)
        self.model = model or os.environ.get("AGENT_MODEL") or DEFAULT_MODEL
        self.effort = effort
        self.max_tokens = max_tokens

    def next_turn(self, system, tools, messages):
        response = self.client.beta.messages.create(
            model=self.model, max_tokens=self.max_tokens, system=system, tools=tools,
            messages=messages,
            # Effort is set explicitly because its default differs between models.
            output_config={"effort": self.effort},
            # If the model declines a request on policy grounds, the API retries it
            # on its default fallback model instead of returning nothing. On a
            # model without fallbacks, "default" simply runs that model alone.
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
        text = "".join(b.text for b in response.content if b.type == "text")
        if response.stop_reason == "refusal":
            text = text or "The model declined to answer this request."
        calls = [ToolCall(b.id, b.name, b.input) for b in response.content if b.type == "tool_use"]
        usage = {"input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens}
        return Turn(text, calls, response.content, usage)


class ScriptedModel:
    """A fake model for tests: it plays back a fixed list of turns.

    Each step is a dict {"text": "...", "calls": [(tool name, input), ...]}, or a
    function that receives the conversation so far and returns such a dict, for
    a step that depends on what a tool returned. Every request is recorded in
    `seen`, so a test can check the prompt and the tool results it was given.
    """

    def __init__(self, steps):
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
