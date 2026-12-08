"""Dynamic agent tools from the platform: custom tools, connectors, MCP servers, knowledge bases,
long-term memory and the cross-agent communication hub.

Tool names must match the agent protocol (letters and underscores), e.g. TOOL: weather | Paris.
Secrets are never stored: connectors name the environment variable that holds them.
"""

import contextvars
import json
import math
import re
import smtplib
from collections import Counter, defaultdict
from email.message import EmailMessage
from urllib.parse import quote

import requests
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from . import agent_tools, models
from . import platform_store as store
from .agent_tools import Tool
from .retrieval import bm25_rank, tokenize

NAME_RE = re.compile(r"^[a-z][a-z_]{1,40}$")
CONNECTOR_TYPES = ("rest", "database", "github", "slack", "teams", "gmail", "mcp")
TOOL_TYPES = ("http", "template", "python")
MAX_OUT = 3000

# The agent currently running (set by the memory prompt hook) and the agent-to-agent call depth.
current_agent: contextvars.ContextVar = contextvars.ContextVar("current_agent", default=None)
hub_depth: contextvars.ContextVar = contextvars.ContextVar("hub_depth", default=0)


class ToolInputError(Exception):
    pass


def check_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not NAME_RE.match(name):
        raise ValueError("Use 2-41 lowercase letters or underscores (agents call tools by this name).")
    if name in agent_tools.REGISTRY or name in BUILTIN_NAMES:
        raise ValueError(f"'{name}' is a built-in tool name.")
    return name


def _public(url: str) -> str:
    from .webpage import check_url
    return check_url(url)


# --- custom tools (tool builder) ----------------------------------------------------------------

def run_custom(data: dict, tool_input: str, db: Session) -> str:
    kind = data.get("type")
    if kind == "template":
        return (data.get("template") or "{input}").replace("{input}", tool_input)
    if kind == "http":
        url = (data.get("url") or "").replace("{input}", quote(tool_input.strip(), safe=""))
        _public(url)
        headers = {}
        if data.get("auth_env"):
            headers[data.get("auth_header") or "Authorization"] = store.secret(data["auth_env"])
        if (data.get("method") or "GET").upper() == "POST":
            body = (data.get("body") or '{"input": "{input}"}').replace("{input}", json.dumps(tool_input)[1:-1])
            response = requests.post(url, data=body.encode(), headers={**headers, "Content-Type": "application/json"},
                                     timeout=(5, 15), allow_redirects=False)
        else:
            response = requests.get(url, headers=headers, timeout=(5, 15), allow_redirects=False)
        return f"HTTP {response.status_code}\n{response.text[:MAX_OUT]}"
    if kind == "python":
        code = f"INPUT = {json.dumps(tool_input)}\n" + (data.get("code") or "print(INPUT)")
        return agent_tools.REGISTRY["run_python"].run(code, db)
    return "This custom tool has no valid type."


# --- connectors -----------------------------------------------------------------------------

def _rest(data: dict, tool_input: str) -> str:
    method, _, rest = tool_input.strip().partition(" ")
    method = method.upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        raise ToolInputError("Start with the HTTP method, e.g. 'GET /users/1' or 'POST /items {\"a\": 1}'.")
    if method != "GET" and not data.get("allow_writes"):
        raise ToolInputError("This connector is read-only (GET).")
    path, _, body = rest.strip().partition(" ")
    if not path.startswith("/"):
        raise ToolInputError("The path must start with '/'.")
    url = (data.get("base_url") or "").rstrip("/") + path
    _public(url)
    headers = {"Accept": "application/json"}
    if data.get("auth_env"):
        headers[data.get("auth_header") or "Authorization"] = store.secret(data["auth_env"])
    response = requests.request(method, url, data=body.encode() or None, timeout=(5, 20), allow_redirects=False,
                                headers={**headers, **({"Content-Type": "application/json"} if body else {})})
    return f"HTTP {response.status_code}\n{response.text[:MAX_OUT]}"


READ_ONLY_SQL = re.compile(r"^\s*(select|with)\b", re.I)
BAD_SQL = re.compile(r";|\b(insert|update|delete|drop|alter|create|grant|truncate|copy|attach|pragma)\b", re.I)


def _database(data: dict, tool_input: str) -> str:
    query = tool_input.strip().rstrip(";")
    if not READ_ONLY_SQL.match(query) or BAD_SQL.search(query):
        raise ToolInputError("Only a single read-only SELECT query is allowed.")
    url = store.secret(data.get("dsn_env"))
    if not url:
        raise ToolInputError(f"Set the environment variable {data.get('dsn_env')} to the database URL.")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as connection:
            result = connection.execute(text(f"SELECT * FROM ({query}) AS q LIMIT 50"))
            columns = list(result.keys())
            rows = result.fetchall()
    finally:
        engine.dispose()
    lines = [" | ".join(columns)] + [" | ".join(str(v) for v in row) for row in rows]
    return "\n".join(lines)[:MAX_OUT] or "(no rows)"


def github_api(path: str, token_env: str | None = None, accept: str = "application/vnd.github+json") -> requests.Response:
    headers = {"Accept": accept, "User-Agent": "little-agent-lab"}
    token = store.secret(token_env or "GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return requests.get(f"https://api.github.com{path}", headers=headers, timeout=(5, 20))


def _github(data: dict, tool_input: str) -> str:
    op, _, arg = tool_input.strip().partition(" ")
    arg = arg.strip()
    token_env = data.get("token_env")
    if op == "repo":
        r = github_api(f"/repos/{arg}", token_env).json()
        return json.dumps({k: r.get(k) for k in ("full_name", "description", "stargazers_count", "open_issues_count",
                                                 "language", "default_branch", "updated_at", "message")})
    if op == "issues":
        r = github_api(f"/repos/{arg}/issues?state=open&per_page=10", token_env).json()
        return "\n".join(f"#{i['number']} {i['title']}" for i in r if isinstance(i, dict)) if isinstance(r, list) else str(r)[:500]
    if op == "pr":
        repo, _, number = arg.partition("#")
        return github_api(f"/repos/{repo}/pulls/{number}", token_env, "application/vnd.github.diff").text[:MAX_OUT]
    if op == "file":
        repo, _, path = arg.partition(" ")
        return github_api(f"/repos/{repo}/contents/{path}", token_env, "application/vnd.github.raw").text[:MAX_OUT]
    raise ToolInputError("Use: repo owner/name | issues owner/name | pr owner/name#12 | file owner/name path")


def _chat_webhook(data: dict, tool_input: str, kind: str) -> str:
    url = store.secret(data.get("webhook_env"))
    if not url:
        raise ToolInputError(f"Set {data.get('webhook_env')} to the {kind} incoming-webhook URL.")
    _public(url)
    payload = {"text": tool_input[:3000]}
    response = requests.post(url, json=payload, timeout=(5, 15))
    return f"Sent to {kind} (HTTP {response.status_code})."


def _gmail(data: dict, tool_input: str) -> str:
    parts = [p.strip() for p in tool_input.split("|", 2)]
    if len(parts) != 3:
        raise ToolInputError("Use: to@example.com | subject | body")
    to, subject, body = parts
    allowed = [a.lower() for a in data.get("allowed_recipients", [])]
    if to.lower() not in allowed:
        raise ToolInputError("That recipient is not on this connector's allowed list.")
    user, password = store.secret(data.get("user_env")), store.secret(data.get("password_env"))
    if not user or not password:
        raise ToolInputError("Set the Gmail address and app-password environment variables.")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = user, to, subject[:200]
    message.set_content(body[:10000])
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
        smtp.login(user, password)
        smtp.send_message(message)
    return f"Email sent to {to}."


# --- MCP (Model Context Protocol) client over streamable HTTP -------------------------------------

class MCPClient:
    def __init__(self, url: str, headers: dict | None = None):
        _public(url)
        self.url, self.headers, self.session_id, self.next_id = url, headers or {}, None, 1

    def _post(self, payload: dict) -> dict | None:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   **self.headers}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        response = requests.post(self.url, json=payload, headers=headers, timeout=(5, 30))
        self.session_id = response.headers.get("Mcp-Session-Id", self.session_id)
        if "id" not in payload:
            return None
        response.raise_for_status()
        if "text/event-stream" in response.headers.get("Content-Type", ""):
            for line in response.text.splitlines():
                if line.startswith("data:"):
                    message = json.loads(line[5:].strip())
                    if message.get("id") == payload["id"]:
                        return message
            return {}
        return response.json()

    def request(self, method: str, params: dict | None = None) -> dict:
        payload = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        self.next_id += 1
        message = self._post(payload) or {}
        if message.get("error"):
            raise RuntimeError(message["error"].get("message", "MCP error"))
        return message.get("result") or {}

    def initialize(self) -> dict:
        result = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                             "clientInfo": {"name": "little-agent-lab", "version": "1.13"}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result

    def tools(self) -> list[dict]:
        return self.request("tools/list").get("tools", [])

    def call(self, name: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        texts = [c.get("text", "") for c in result.get("content", []) if c.get("type") == "text"]
        return ("\n".join(texts) or json.dumps(result))[:MAX_OUT]


def mcp_client(data: dict) -> MCPClient:
    headers = {}
    if data.get("auth_env"):
        headers["Authorization"] = store.secret(data["auth_env"])
    client = MCPClient(data.get("url", ""), headers)
    client.initialize()
    return client


def _mcp(data: dict, tool_input: str) -> str:
    name, _, raw = tool_input.strip().partition(" ")
    try:
        arguments = json.loads(raw) if raw.strip() else {}
    except ValueError as exc:
        raise ToolInputError("Use: <tool name> {json arguments}") from exc
    return mcp_client(data).call(name, arguments)


CONNECTOR_RUNNERS = {"rest": _rest, "database": _database, "github": _github, "gmail": _gmail, "mcp": _mcp,
                     "slack": lambda d, i: _chat_webhook(d, i, "Slack"),
                     "teams": lambda d, i: _chat_webhook(d, i, "Microsoft Teams")}
CONNECTOR_HELP = {
    "rest": "Call the {base} REST API. Input: 'GET /path' (or POST/PUT with a JSON body if writes are allowed).",
    "database": "Run one read-only SQL SELECT on the {name} database (max 50 rows).",
    "github": "GitHub: 'repo owner/name', 'issues owner/name', 'pr owner/name#12' (diff) or 'file owner/name path'.",
    "slack": "Post a message to the team's Slack channel. Input: the message text.",
    "teams": "Post a message to the Microsoft Teams channel. Input: the message text.",
    "gmail": "Send an email to an allowed recipient. Input: 'to | subject | body'.",
    "mcp": "Call a tool on the {name} MCP server. Input: '<tool name> {{json arguments}}'. Tools: {tools}",
}


def run_connector(data: dict, tool_input: str) -> str:
    runner = CONNECTOR_RUNNERS.get(data.get("type"))
    if runner is None:
        return "Unknown connector type."
    try:
        return runner(data, tool_input)[:MAX_OUT]
    except ToolInputError as exc:
        return str(exc)
    except Exception as exc:
        return f"Connector error: {type(exc).__name__}: {str(exc)[:200]}"


# --- knowledge bases: hybrid search (BM25 + trigram, fused) and Graph RAG ----------------------

def kb_chunks(db: Session, kb_name: str | None = None) -> list[dict]:
    chunks = []
    for page in store.items(db, "kb_page", limit=5000):
        data = store.data_of(page)
        if kb_name and data.get("kb") != kb_name:
            continue
        body = data.get("text", "")
        for start in range(0, len(body), 900):
            chunks.append({"kb": data.get("kb"), "url": data.get("url"), "title": data.get("title", ""),
                           "text": body[start:start + 1000]})
    return chunks


def _trigrams(value: str) -> Counter:
    value = f"  {value.lower()}  "
    return Counter(value[i:i + 3] for i in range(len(value) - 2))


def trigram_rank(query: str, texts: list[str]) -> list[tuple[int, float]]:
    q = _trigrams(query)
    qn = math.sqrt(sum(v * v for v in q.values())) or 1
    scores = []
    for i, t in enumerate(texts):
        c = _trigrams(t[:2000])
        dot = sum(v * c.get(k, 0) for k, v in q.items())
        scores.append((i, dot / (qn * (math.sqrt(sum(v * v for v in c.values())) or 1))))
    return sorted(scores, key=lambda s: -s[1])


def hybrid_search(query: str, chunks: list[dict], limit: int = 5) -> list[dict]:
    """Hybrid search: keyword (BM25) and fuzzy (character trigram) rankings, merged with
    reciprocal rank fusion, so exact terms and near-misses (typos, word forms) both match."""
    if not chunks:
        return []
    texts = [c["text"] for c in chunks]
    fused: dict[int, float] = defaultdict(float)
    for ranking in (bm25_rank(query, texts), trigram_rank(query, texts)):
        for position, (index, score) in enumerate(ranking[:50]):
            if score > 0:
                fused[index] += 1 / (60 + position)
    best = sorted(fused.items(), key=lambda kv: -kv[1])[:limit]
    return [{**chunks[i], "score": round(s, 4)} for i, s in best]


ENTITY_RE = re.compile(r"\b(?:[A-Z][a-zA-Z0-9&.-]+(?:\s+[A-Z][a-zA-Z0-9&.-]+){0,3})\b")
STOP_ENTITIES = {"The", "This", "That", "These", "It", "In", "On", "For", "And", "But", "A", "An", "If", "We", "You"}


def entities(text_value: str) -> list[str]:
    return [e for e in dict.fromkeys(ENTITY_RE.findall(text_value)) if e not in STOP_ENTITIES and len(e) > 2][:40]


def kb_graph(chunks: list[dict]) -> dict:
    """Entity co-occurrence graph over knowledge-base chunks (for Graph RAG and the explorer)."""
    counts: Counter = Counter()
    edges: Counter = Counter()
    where: dict[str, set] = defaultdict(set)
    for i, chunk in enumerate(chunks):
        found = entities(chunk["text"])[:15]
        counts.update(found)
        for e in found:
            where[e].add(i)
        for a in range(len(found)):
            for b in range(a + 1, len(found)):
                edges[tuple(sorted((found[a], found[b])))] += 1
    return {"counts": counts, "edges": edges, "where": where}


def graph_rag(query: str, chunks: list[dict], limit: int = 5) -> tuple[list[dict], list[str]]:
    """Graph RAG: find the query's entities, expand to their strongest neighbours in the graph,
    and add the chunks that mention them to the hybrid-search results."""
    graph = kb_graph(chunks)
    q_tokens = set(tokenize(query))
    seeds = [e for e in graph["counts"] if set(tokenize(e)) & q_tokens][:5]
    neighbours: Counter = Counter()
    for (a, b), weight in graph["edges"].items():
        if a in seeds and b not in seeds:
            neighbours[b] += weight
        elif b in seeds and a not in seeds:
            neighbours[a] += weight
    expanded = seeds + [n for n, _ in neighbours.most_common(5)]
    results = hybrid_search(query + " " + " ".join(expanded), chunks, limit)
    seen = {(r["url"], r["text"][:50]) for r in results}
    for entity in seeds:
        for index in list(graph["where"][entity])[:2]:
            key = (chunks[index]["url"], chunks[index]["text"][:50])
            if key not in seen:
                results.append({**chunks[index], "score": 0, "via": entity})
                seen.add(key)
    return results[:limit + 3], expanded


def _kb_search(tool_input: str, db: Session) -> str:
    kb, _, query = tool_input.partition(":") if ":" in tool_input[:40] else ("", "", tool_input)
    chunks = kb_chunks(db, kb.strip() or None)
    if not chunks:
        return "No knowledge-base pages yet. Add a knowledge base and crawl it first."
    results, expanded = graph_rag(query.strip(), chunks)
    lines = [f"[{r['title'] or r['url']}]({r['url']}): {r['text'][:500]}" for r in results]
    return ("Related entities: " + ", ".join(expanded[:8]) + "\n\n" if expanded else "") + "\n\n".join(lines)


# --- long-term memory and the cross-agent communication hub -----------------------------------

def memories_for(db: Session, agent_id: int | None) -> list[models.PlatformItem]:
    key = str(agent_id or "shared")
    return [m for m in store.items(db, "agent_memory", limit=1000) if m.name in (key, "shared")]


def recall(db: Session, agent_id: int | None, task: str, limit: int = 5) -> list[str]:
    rows = memories_for(db, agent_id)
    facts = [store.data_of(m).get("fact", "") for m in rows]
    if not facts:
        return []
    ranked = [i for i, score in bm25_rank(task, facts) if score > 0][:limit]
    return [facts[i] for i in (ranked or range(min(limit, len(facts))))]


def _remember(tool_input: str, db: Session) -> str:
    spec = current_agent.get() or {}
    fact = tool_input.strip()[:500]
    if not fact:
        return "Nothing to remember."
    store.create(db, "agent_memory", str(spec.get("id") or "shared"),
                 {"fact": fact, "agent": spec.get("name"), "source": "agent"})
    return "Saved to long-term memory."


def _message_agent(tool_input: str, db: Session) -> str:
    from . import agent_engine as engine
    name, _, message = tool_input.partition("|")
    if not message.strip():
        return "Use: <agent name> | <message>"
    if hub_depth.get() >= 2:
        return "Agent-to-agent messages are limited to 2 hops."
    target = db.query(models.Agent).filter(models.Agent.name.ilike(name.strip())).first()
    if target is None:
        return f"No agent named '{name.strip()}'."
    sender = (current_agent.get() or {}).get("name", "user")
    token = hub_depth.set(hub_depth.get() + 1)
    try:
        step = engine.run_agent(engine.spec_of(target), message.strip(), db, reflect=False)
    finally:
        hub_depth.reset(token)
    store.create(db, "hub_message", target.name, {"from": sender, "to": target.name, "message": message.strip()[:2000],
                                                  "reply": step["output"][:2000]})
    store.publish("hub.message", {"from": sender, "to": target.name})
    return step["output"]


BUILTIN = {
    "knowledge_base": Tool("knowledge_base", "Search the crawled knowledge bases (hybrid + graph search). "
                           "Input: a question, or '<kb name>: question'.", "knowledge", "read", _kb_search),
    "remember": Tool("remember", "Save one important fact to your long-term memory for future tasks.",
                     "memory", "read", _remember),
    "message_agent": Tool("message_agent", "Ask another agent for help. Input: '<agent name> | <message>'.",
                          "collaboration", "compute", _message_agent),
}
BUILTIN_NAMES = set(BUILTIN)


def dynamic_tools() -> dict[str, Tool]:
    """Provider registered with agent_tools: built-in platform tools plus every custom tool and connector."""
    from .database import SessionLocal
    tools = dict(BUILTIN)
    db = SessionLocal()
    try:
        for item in store.items(db, "tool"):
            data = store.data_of(item)
            tools[item.name] = Tool(item.name, data.get("description") or "Custom tool.", "custom",
                                    "network" if data.get("type") == "http" else "compute",
                                    lambda i, s, d=data: run_custom(d, i, s)[:MAX_OUT])
        for item in store.items(db, "connector"):
            data = store.data_of(item)
            kind = data.get("type")
            help_text = CONNECTOR_HELP.get(kind, "Connector.").format(
                base=data.get("base_url", ""), name=item.name, tools=", ".join(data.get("tool_names", [])[:12]) or "?")
            tools[item.name] = Tool(item.name, help_text, "connector",
                                    "read" if kind in ("database", "github") else "network",
                                    lambda i, s, d=data: run_connector(d, i))
    finally:
        db.close()
    return tools
