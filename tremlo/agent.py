"""`tremlo ask`: a tool-calling LLM agent over the graph (optional; needs an API key).

The model never sees the database directly. It calls the same deterministic queries the
CLI uses (find_node, blast_radius, root_cause, pci_scope, neighbors) plus a read-only
`run_cypher`, and must answer only from what those return.

One provider is active at a time, chosen by LLM_PROVIDER ("anthropic" or "openai"). Each has a
small backend class that hides its API shape; the loop and tools are shared.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any

import relate
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

from tremlo import config, graph, queries, render, search
from tremlo.queries import NodeNotFound, QueryResult

MAX_TOOL_CALLS = 6
MAX_TOKENS = 16000
MAX_RESULT_CHARS = 12000
MAX_CYPHER_ROWS = 50
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM_PROMPT = """\
You are Tremlo, an assistant that answers questions about an infrastructure dependency graph \
(Terraform resources, Kubernetes services, CI/CD pipelines and recent changes) stored in Relate.

Rules:
- Answer only from tool results. Never invent nodes, changes or relationships. If the tools do not show \
it, say you do not know.
- Always cite the evidence: quote the path(s) the tools returned, exactly as given, for example \
`checkout ─DEPENDS_ON→ payments ─DEPENDS_ON→ sg-payments ←MODIFIES─ chg-0412`.
- Node ids are exact, lower-case and hyphenated. The query tools accept an id or plain text such as \
"checkout 502s" or "the payments firewall"; use find_node when you need to see what a phrase matches.
- Choose the most specific tool: root_cause for "why is X failing / what changed", blast_radius for "what \
breaks if I change X", pci_scope for PCI or compliance scope, neighbors to explore, run_cypher only when \
none of them fit.
- DEPENDS_ON, READS_FROM and WRITES_TO point from the dependent to its dependency.
- Lead with the conclusion, then the evidence path, then any caveat. root_cause scores are a heuristic: say \
"most likely", not "proved", and mention close runners-up.
- You may make at most 6 tool calls per question, so plan them."""

SCHEMA_NOTE = """\
Graph schema. Every node also has the label Node and the properties id, name, kind, description, source.
Labels: Resource (provider, type, env), Service (namespace, replicas, image, owner_team), \
DataStore (engine, classification: pci|pii|internal), Pipeline (trigger, repo, paths), \
Change (ts ISO-8601 UTC, author, summary, pr).
Relationships (dependent -> dependency): DEPENDS_ON, READS_FROM, WRITES_TO (Service/Resource -> ...), \
DEPLOYS (Pipeline -> node), MODIFIES (Change -> node), PRODUCED_BY (Change -> Pipeline)."""

NODE = {"type": "string", "description": "A node id (e.g. sg-payments) or plain text (e.g. 'the payments firewall')."}
TOOLS: list[dict[str, Any]] = [
    {
        "name": "find_node",
        "description": "Search nodes by plain text over names and descriptions. Returns the best matches with scores.",
        "input_schema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "What to look for, e.g. 'checkout 502s'."},
                "k": {"type": "integer", "description": "Maximum matches (1-10, default 5)."},
            },
            "required": ["text"],
        },
    },
    {
        "name": "blast_radius",
        "description": "What could be affected if a node changes: every node that depends on it (up to 6 hops), with the "
        "dependency path, the pipelines that deploy them, and any PCI data involved.",
        "input_schema": {"type": "object", "properties": {"node": NODE}, "required": ["node"]},
    },
    {
        "name": "root_cause",
        "description": "Why a node is failing: recent changes to it or anything it depends on, ranked most "
        "suspect first, each with the path from the failing node to the changed node.",
        "input_schema": {
            "type": "object",
            "properties": {
                "node": NODE,
                "at": {"type": "string", "description": "Failure time, ISO-8601 UTC. Default: the stored incident time."},
                "window": {"type": "string", "description": "How far back to look, e.g. 30m, 24h, 3d. Default 24h."},
            },
            "required": ["node"],
        },
    },
    {
        "name": "pci_scope",
        "description": "Which nodes are in PCI scope and why: PCI data stores, services that reach them, and the "
        "infrastructure they depend on, each with its path.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "neighbors",
        "description": "Nodes directly connected to a node in either direction, optionally 2 hops out, with the edges.",
        "input_schema": {
            "type": "object",
            "properties": {"node": NODE, "depth": {"type": "integer", "description": "1 or 2 (default 1)."}},
            "required": ["node"],
        },
    },
    {
        "name": "run_cypher",
        "description": "Run one READ-ONLY Cypher query (MATCH ... RETURN ...) when no other tool fits. Writes are "
        f"rejected. At most {MAX_CYPHER_ROWS} rows are returned. Use $name placeholders with `params`.\n"
        + SCHEMA_NOTE,
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "A single read-only Cypher statement."},
                "params": {"type": "object", "description": "Values for $placeholders in the query."},
            },
            "required": ["query"],
        },
    },
]

# --- read-only guard for run_cypher ----------------------------------------------

FORBIDDEN = re.compile(
    r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|ALTER|LOAD|FOREACH|INSERT|CALL|GRANT|REVOKE|DENY|"
    r"START|STOP|TERMINATE|RENAME|FINISH)\b",
    re.IGNORECASE,
)
_NOISE = re.compile(
    r"""//[^\n]*|/\*.*?\*/|'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`[^`]*`""", re.DOTALL
)


class CypherRejected(ValueError):
    """The statement is not a single read-only query."""


def guard_cypher(query: str) -> str:
    """Return the query if it is a single read-only statement, else raise CypherRejected.

    Strings, comments and quoted identifiers are ignored when scanning. The connection is also
    opened read-only, so this is a second line of defence with a clearer error message.
    """
    if not isinstance(query, str) or not query.strip():
        raise CypherRejected("query is empty")
    code = _NOISE.sub(" ", query)
    if ";" in code.rstrip().rstrip(";"):
        raise CypherRejected("only one statement is allowed")
    found = FORBIDDEN.search(code)
    if found:
        raise CypherRejected(f"{found.group(1).upper()} is not allowed: run_cypher is read-only")
    return query.strip().rstrip(";")


# --- tools -----------------------------------------------------------------------


@dataclass
class ToolOutcome:
    content: str  # JSON text sent back to the model
    summary: str  # one line shown to the user
    is_error: bool = False
    result: Any = None  # the QueryResult behind it (graph queries only), for showing the evidence


def _compact(result: QueryResult) -> dict:
    """A QueryResult as the model should see it: answers plus readable path strings."""
    extra = {k: v for k, v in result.extra.items() if k not in {"reasons"}}
    return {
        "result": result.kind,
        "subject": result.subject,
        "answer": result.answer_nodes,
        "paths": [render.format_path(p) for p in result.paths],
        "details": extra,
    }


def _clip(text: str) -> str:
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return text[:MAX_RESULT_CHARS] + f'… [truncated: {len(text) - MAX_RESULT_CHARS} more characters]'


def _resolve(conn: relate.Connection, text: Any) -> tuple[str, dict]:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("`node` must be a non-empty string")
    res = search.resolve(conn, text)
    note = {} if res.via == "id" else {"resolved_from": res.text, "also_close": res.alternatives}
    return res.id, note


def _int(value: Any, name: str, low: int, high: int, default: int) -> int:
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"`{name}` must be an integer from {low} to {high}")
    return value


def run_tool(conn: relate.Connection, name: str, args: dict[str, Any]) -> ToolOutcome:
    """Execute one tool call. Never raises: failures come back as an error outcome for the model."""
    if not isinstance(args, dict):
        return ToolOutcome(json.dumps({"error": "tool input must be an object"}), "bad input", True)
    try:
        if name == "find_node":
            text = args.get("text")
            if not isinstance(text, str):
                raise ValueError("`text` must be a string")
            result = search.find_node(conn, text, k=_int(args.get("k"), "k", 1, 10, 5))
            payload, summary = _compact(result), f"{len(result.answer_nodes)} match(es)"
        elif name in {"blast_radius", "root_cause", "neighbors"}:
            node_id, note = _resolve(conn, args.get("node"))
            if name == "blast_radius":
                result = queries.blast_radius(conn, node_id)
            elif name == "root_cause":
                result = queries.root_cause(conn, node_id, at=args.get("at"), window=args.get("window") or "24h")
            else:
                result = queries.neighbors(conn, node_id, depth=_int(args.get("depth"), "depth", 1, 2, 1))
            payload = {**note, **_compact(result)}
            summary = f"{node_id}: {len(result.answer_nodes)} result(s)"
        elif name == "pci_scope":
            result = queries.pci_scope(conn)
            payload, summary = _compact(result), f"{len(result.answer_nodes)} node(s) in scope"
        elif name == "run_cypher":
            query = guard_cypher(args.get("query"))
            params = args.get("params") or {}
            if not isinstance(params, dict):
                raise ValueError("`params` must be an object")
            rows = graph.run(conn, query, params)
            shown = rows[:MAX_CYPHER_ROWS]
            payload = {"rows": shown, "row_count": len(rows), "truncated": len(rows) > len(shown)}
            summary = f"{len(rows)} row(s)"
        else:
            return ToolOutcome(json.dumps({"error": f"unknown tool {name!r}"}), "unknown tool", True)
    except NodeNotFound as exc:
        hint = f" Did you mean: {', '.join(exc.suggestions)}?" if exc.suggestions else ""
        return ToolOutcome(json.dumps({"error": f"nothing matches {exc.node_id!r}.{hint}"}), "no match", True)
    except (ValueError, relate.Error) as exc:  # bad arguments, rejected Cypher, Cypher syntax errors
        return ToolOutcome(json.dumps({"error": str(exc)}), f"error: {exc}"[:80], True)
    query_result = None if name == "run_cypher" else result
    return ToolOutcome(_clip(json.dumps(payload, default=str)), summary, result=query_result)


# --- providers ----------------------------------------------------------------------

DEFAULT_MODELS = config.DEFAULT_MODELS
KEY_VARS = {"anthropic": ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"), "openai": ("OPENAI_API_KEY",)}
SUPPORTED_PROVIDERS = tuple(KEY_VARS)
EXTRAS = {"anthropic": "anthropic", "openai": "openai"}  # pip extra that installs each SDK


class LLMError(RuntimeError):
    """The provider answered, but not with a usable response (failed or cancelled)."""


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]
    error: str | None = None  # set when the model's arguments could not be read


@dataclass
class Turn:
    """One model response, in provider-neutral form."""

    text: str
    calls: list[ToolCall]
    stop: str  # "end", "tool_use", "refusal" or "truncated"


class Backend:
    """What the agent loop needs from a provider. Each backend keeps its own conversation state."""

    provider = ""
    key_hint = ""  # environment variable named in error messages
    model = ""

    @property
    def errors(self):
        """The SDK module that defines the typed exceptions (AuthenticationError, ...)."""
        return None

    def begin(self, question: str) -> None:
        raise NotImplementedError

    def next_turn(self) -> Turn:
        raise NotImplementedError

    def add_tool_results(self, results: list[tuple[ToolCall, "ToolOutcome"]]) -> None:
        raise NotImplementedError

    def describe_error(self, exc: Exception) -> str | None:
        """A friendly message for this provider's API errors, or None if `exc` is not one."""
        e = self.errors
        if e is None:
            return None
        if isinstance(exc, e.AuthenticationError):
            return f"the API key was rejected. Check {self.key_hint}."
        if isinstance(exc, e.RateLimitError):
            return "rate limited by the API, or the account is out of credit. Check your plan and billing, then try again."
        if isinstance(exc, e.APIConnectionError):
            return "could not reach the API. Check your network connection."
        if isinstance(exc, e.APIStatusError):
            return f"the API returned {exc.status_code}: {exc.message}"
        return None


class AnthropicBackend(Backend):
    provider, key_hint = "anthropic", "ANTHROPIC_API_KEY"

    def __init__(self, client: Any, model: str | None = None, fallbacks: bool = True):
        self.client, self.model, self.fallbacks = client, model or DEFAULT_MODELS["anthropic"], fallbacks
        self.messages: list[dict] = []

    @property
    def errors(self):
        try:
            import anthropic
        except ImportError:
            return None
        return anthropic

    def begin(self, question: str) -> None:
        self.messages = [{"role": "user", "content": question}]

    def _create(self):
        common = dict(
            model=self.model,
            max_tokens=MAX_TOKENS,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=self.messages,
            output_config={"effort": "medium"},
        )
        if self.fallbacks:
            # A safety decline re-runs the request on a fallback model inside the same call.
            return self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **common)
        return self.client.messages.create(**common)

    def next_turn(self) -> Turn:
        response = self._create()
        if response.stop_reason == "refusal":
            return Turn("", [], "refusal")
        text = "".join(b.text for b in response.content if b.type == "text").strip()
        if response.stop_reason != "tool_use":
            return Turn(text, [], "truncated" if response.stop_reason == "max_tokens" else "end")
        self.messages.append({"role": "assistant", "content": response.content})
        calls = [ToolCall(b.id, b.name, b.input) for b in response.content if b.type == "tool_use"]
        return Turn(text, calls, "tool_use")

    def add_tool_results(self, results) -> None:
        # Every tool_result goes back in ONE user message, as the API expects.
        blocks = [
            {"type": "tool_result", "tool_use_id": call.id, "content": outcome.content,
             **({"is_error": True} if outcome.is_error else {})}
            for call, outcome in results
        ]
        self.messages.append({"role": "user", "content": blocks})


class OpenAIBackend(Backend):
    """OpenAI Responses API. Turns are chained with `previous_response_id`, so only new items are sent."""

    provider, key_hint = "openai", "OPENAI_API_KEY"

    def __init__(self, client: Any, model: str | None = None):
        self.client, self.model = client, model or DEFAULT_MODELS["openai"]
        self.tools = [
            {"type": "function", "name": t["name"], "description": t["description"],
             "parameters": t["input_schema"], "strict": False}  # `strict` is required; our schemas have optional fields
            for t in TOOLS
        ]
        self.pending: list[dict] = []
        self.previous_id: str | None = None

    @property
    def errors(self):
        try:
            import openai
        except ImportError:
            return None
        return openai

    def begin(self, question: str) -> None:
        self.pending = [{"role": "user", "content": question}]
        self.previous_id = None

    def next_turn(self) -> Turn:
        kwargs: dict[str, Any] = dict(
            model=self.model,
            instructions=SYSTEM_PROMPT,  # not carried over by previous_response_id, so sent every turn
            tools=self.tools,
            input=self.pending,
            max_output_tokens=MAX_TOKENS,
        )
        if self.previous_id:
            kwargs["previous_response_id"] = self.previous_id
        response = self.client.responses.create(**kwargs)
        self.previous_id = response.id

        status = getattr(response, "status", None)
        if status == "failed":
            error = getattr(response, "error", None)
            raise LLMError(f"the model run failed: {getattr(error, 'message', None) or 'no details given'}")
        calls: list[ToolCall] = []
        refused = False
        for item in response.output:
            if item.type == "function_call":
                try:
                    args = json.loads(item.arguments or "{}")
                    problem = None if isinstance(args, dict) else "arguments were not a JSON object"
                except json.JSONDecodeError:
                    args, problem = {}, "arguments were not valid JSON"
                calls.append(ToolCall(item.call_id, item.name, args if isinstance(args, dict) else {}, problem))
            elif item.type == "message":
                refused = refused or any(part.type == "refusal" for part in item.content)
        text = (response.output_text or "").strip()
        if calls:
            return Turn(text, calls, "tool_use")
        if refused and not text:
            return Turn("", [], "refusal")
        if status == "incomplete":
            reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
            return Turn(text, [], "refusal" if reason == "content_filter" and not text else "truncated")
        if status not in (None, "completed"):
            raise LLMError(f"the model run ended with status {status!r}")
        return Turn(text, [], "end")

    def add_tool_results(self, results) -> None:
        # The Responses API has no error flag on results: errors travel in the JSON text itself.
        self.pending = [
            {"type": "function_call_output", "call_id": call.id, "output": outcome.content}
            for call, outcome in results
        ]


# --- the agent loop ----------------------------------------------------------------


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[dict] = field(default_factory=list)  # {name, input, summary, is_error, result}
    stop_reason: str | None = None
    refused: bool = False
    budget_exhausted: bool = False


def _short(args: dict) -> str:
    return ", ".join(f"{k}={json.dumps(v)}" for k, v in args.items())


class Agent:
    """Runs one question: model -> tool calls -> model -> ... -> answer."""

    def __init__(
        self,
        conn: relate.Connection,
        backend: Backend,
        console: Console | None = None,
        max_tool_calls: int = MAX_TOOL_CALLS,
    ):
        self.conn, self.backend = conn, backend
        self.console = console or Console()
        self.max_tool_calls = max_tool_calls

    def _run(self, call: ToolCall, executed: int) -> ToolOutcome:
        self.console.print(f"[bold cyan]tool {executed}[/bold cyan]  {call.name}({_short(call.input)})")
        if call.error:
            outcome = ToolOutcome(json.dumps({"error": f"could not read the tool call: {call.error}"}), "bad arguments", True)
        else:
            outcome = run_tool(self.conn, call.name, call.input)
        style = "red" if outcome.is_error else "dim"
        self.console.print(f"       [{style}]→ {outcome.summary}[/{style}]")
        return outcome

    def ask(self, question: str) -> AgentResult:
        self.backend.begin(question)
        result = AgentResult(answer="")
        executed = 0
        while True:
            turn = self.backend.next_turn()
            result.stop_reason = turn.stop
            if turn.stop == "refusal":
                result.refused = True
                result.answer = "The model declined to answer this question."
                return result
            if turn.stop != "tool_use":
                result.answer = turn.text
                if turn.stop == "truncated":
                    result.answer += "\n\n(The answer was cut off at the length limit.)"
                return result

            outcomes = []
            for call in turn.calls:
                if executed >= self.max_tool_calls:
                    result.budget_exhausted = True
                    outcome = ToolOutcome(
                        json.dumps({"error": f"tool-call budget of {self.max_tool_calls} used up; "
                                    "answer now from the results you already have"}),
                        "budget used up",
                        True,
                    )
                else:
                    executed += 1
                    outcome = self._run(call, executed)
                result.tool_calls.append(
                    {"name": call.name, "input": call.input, "summary": outcome.summary,
                     "is_error": outcome.is_error, "result": outcome.result}
                )
                outcomes.append((call, outcome))
            self.backend.add_tool_results(outcomes)


# --- setup helpers used by the CLI -------------------------------------------------


def provider_name() -> str:
    """The configured provider. Read from the environment at call time (set by .env or the shell)."""
    return (os.environ.get("LLM_PROVIDER") or "anthropic").strip().lower()


def model_name(provider: str) -> str:
    return (os.environ.get("LLM_MODEL") or "").strip() or DEFAULT_MODELS[provider]


def fallbacks_enabled() -> bool:
    return os.environ.get("LLM_FALLBACKS", "on").strip().lower() not in {"off", "0", "false", "no"}


def provider_error(provider: str | None = None) -> str | None:
    """A message if the provider is unsupported, else None."""
    provider = provider or provider_name()
    if provider in SUPPORTED_PROVIDERS:
        return None
    return f"LLM_PROVIDER={provider!r} is not supported. Use one of: {', '.join(SUPPORTED_PROVIDERS)}."


def has_api_key(provider: str | None = None) -> bool:
    return any(os.environ.get(var) for var in KEY_VARS[provider or provider_name()])


def make_backend(provider: str | None = None, model: str | None = None) -> Backend:
    """Build the configured backend. The SDK is imported lazily so the core install works without it."""
    provider = provider or provider_name()
    model = model or model_name(provider)
    try:
        if provider == "anthropic":
            import anthropic

            return AnthropicBackend(anthropic.Anthropic(), model, fallbacks=fallbacks_enabled())
        import openai

        return OpenAIBackend(openai.OpenAI(), model)
    except ImportError:
        raise RuntimeError(f"the {provider} SDK is not installed. Run: pip install 'tremlo[{EXTRAS[provider]}]'") from None


def suggest_command(question: str) -> str:
    """The deterministic command closest to a question, for users with no API key."""
    q = question.lower()
    text = json.dumps(question)
    if re.search(r"\bpci\b|compliance|in scope|card data", q):
        return "tremlo pci"
    if re.search(r"break|blast|affect|impact|depend on|if i (change|modify|delete|remove)", q):
        return f"tremlo blast {text}"
    if re.search(r"why|fail|502|500|503|error|outage|down|broke|caused|changed|cause", q):
        return f"tremlo why {text}"
    return f"tremlo find {text}"


def print_answer(console: Console, result: AgentResult) -> None:
    console.print(Panel(Markdown(result.answer or "(no answer)"), title="Answer", title_align="left"))
    used = len(result.tool_calls)
    note = f"{used} tool call(s)" + (" (budget reached)" if result.budget_exhausted else "")
    console.print(f"[dim]{note}. Every number and path above came from the graph tools.[/dim]")
