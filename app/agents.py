"""Agents platform API (all under /agents).

Builder and registry (custom agents, versions, sharing, one-click deploy), the marketplace of
agent templates, the plugin (tool) catalog, multi-agent teams and swarms, workflows with human
approval, scheduled and webhook-triggered runs, autonomous research, the playground and debugger,
A/B prompt tests, benchmarks and scorecards, analytics, the knowledge graph, and role-based API keys.

Access: requests from the signed-in owner (or this PC) act as the owner. A request carrying an
X-API-Key acts with that key's role: viewer (read), editor (build and run), admin (keys, delete).
"""

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from . import agent_engine as engine
from . import agent_tools, knowledge_graph, models
from .assistant import AssistantError
from .database import SessionLocal

router = APIRouter(prefix="/agents", tags=["agents"])

ROLES = {"viewer": 0, "editor": 1, "admin": 2}
MAX_AGENTS = 200
MAX_TEAM = 6
WEBHOOK_SECRET = os.getenv("AGENT_WEBHOOK_SECRET", "")
SCHEDULER_ENABLED = os.getenv("AGENT_SCHEDULER", "true").strip().lower() in {"1", "true", "yes", "on"}

TEMPLATES: dict[str, dict] = {
    "researcher": {"name": "Researcher", "category": "Research", "role": "Finds and verifies facts with sources",
                   "tools": ["search_documents", "web_search", "knowledge_graph"], "temperature": 0.2,
                   "system_prompt": "You are a careful researcher. Gather facts with your tools before answering, cite "
                                    "each fact's source (file and page, or URL), and say clearly what you could not verify."},
    "analyst": {"name": "Data Analyst", "category": "Data", "role": "Works out numbers, trends and comparisons",
                "tools": ["calculator", "run_python", "search_documents"], "temperature": 0.1,
                "system_prompt": "You are a data analyst. Compute numbers with tools instead of guessing, show the key "
                                 "figures in a small table, and state assumptions."},
    "writer": {"name": "Writer", "category": "Content", "role": "Turns findings into clear, well-structured text",
               "tools": [], "temperature": 0.6,
               "system_prompt": "You are a professional writer. Turn the material you are given into clear, concise, "
                                "well-structured text for a busy reader. Do not add facts that are not in the material."},
    "reviewer": {"name": "Reviewer", "category": "Quality", "role": "Checks work for errors and gaps",
                 "tools": [], "temperature": 0.1,
                 "system_prompt": "You are a strict reviewer. Check the work for factual errors, unsupported claims, "
                                  "missing points and unclear wording, then give the improved final version."},
    "coder": {"name": "Code Generator", "category": "Engineering", "role": "Writes and tests code",
              "tools": ["run_python", "calculator"], "temperature": 0.2,
              "system_prompt": "You are a senior software engineer. Write complete, working code with a short "
                               "explanation; test Python snippets with run_python before answering."},
    "doc_intel": {"name": "Document Intelligence", "category": "Documents",
                  "role": "Answers questions from the user's documents",
                  "tools": ["search_documents", "list_documents", "knowledge_graph"], "temperature": 0.1,
                  "system_prompt": "You answer only from the user's documents. Search them, quote the relevant facts "
                                   "with [file p.N] citations, and say when the documents do not contain the answer."},
    "planner": {"name": "Planner", "category": "Productivity", "role": "Breaks goals into actionable plans",
                "tools": ["calculator"], "temperature": 0.3,
                "system_prompt": "You are a planning expert. Turn the goal into a short, ordered, actionable plan with "
                                 "owners, effort estimates and risks."},
    "support": {"name": "Support Agent", "category": "Customer", "role": "Answers customer questions politely",
                "tools": ["search_documents"], "temperature": 0.4,
                "system_prompt": "You are a friendly support agent. Answer using the documents (policies, manuals); "
                                 "if the answer is not there, say you will escalate to a human."},
}


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def require(role: str):
    """Role-based access control. No key = the owner of this workspace (already signed in)."""
    def dependency(x_api_key: str | None = Header(default=None), authorization: str | None = Header(default=None),
                   db: Session = Depends(get_db)) -> str:
        if not x_api_key and authorization and authorization.lower().startswith("bearer "):
            x_api_key = authorization[7:].strip()  # same key, sent the OpenAI way
        if not x_api_key:
            return "owner"
        key = db.query(models.ApiKey).filter(models.ApiKey.key_hash == _hash(x_api_key),
                                             models.ApiKey.revoked.is_(False)).first()
        if key is None:
            raise HTTPException(status_code=401, detail="Invalid or revoked API key.")
        if ROLES[key.role] < ROLES[role]:
            raise HTTPException(status_code=403, detail=f"This API key's role ({key.role}) cannot do this; needs {role}.")
        key.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return f"{key.name} ({key.role})"
    return dependency


def valid_api_key(raw: str | None) -> bool:
    """Used by the gateway check (/auth/check) so SDK clients with a key get through."""
    if not raw:
        return False
    db = SessionLocal()
    try:
        return db.query(models.ApiKey).filter(models.ApiKey.key_hash == _hash(raw),
                                              models.ApiKey.revoked.is_(False)).first() is not None
    finally:
        db.close()


# --- schemas -------------------------------------------------------------------------------

class AgentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(default="", max_length=200)
    system_prompt: str = Field(min_length=1, max_length=8000)
    model: str | None = Field(default=None, max_length=100)
    tools: list[str] = Field(default_factory=list, max_length=10)
    temperature: float = Field(default=0.3, ge=0, le=2)
    reflect: bool = True

    @field_validator("name", "role", "system_prompt")
    @classmethod
    def strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("tools")
    @classmethod
    def known_tools(cls, value: list[str]) -> list[str]:
        return agent_tools.validate(value)


class AgentPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    role: str | None = Field(default=None, max_length=200)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=8000)
    model: str | None = Field(default=None, max_length=100)
    tools: list[str] | None = Field(default=None, max_length=10)
    temperature: float | None = Field(default=None, ge=0, le=2)
    reflect: bool | None = None

    @field_validator("tools")
    @classmethod
    def known_tools(cls, value):
        return value if value is None else agent_tools.validate(value)


class TaskIn(BaseModel):
    task: str = Field(min_length=1, max_length=4000)


class TeamIn(BaseModel):
    goal: str = Field(min_length=1, max_length=4000)
    agent_ids: list[int] = Field(min_length=1, max_length=MAX_TEAM)
    require_approval: bool = False


class SwarmIn(BaseModel):
    task: str = Field(min_length=1, max_length=4000)
    agent_ids: list[int] = Field(min_length=2, max_length=MAX_TEAM)


class ApproveIn(BaseModel):
    approved: bool
    note: str = Field(default="", max_length=500)


class WorkflowStep(BaseModel):
    agent_id: int
    instruction: str = Field(min_length=1, max_length=2000)
    require_approval: bool = False


class WorkflowIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=1000)
    steps: list[WorkflowStep] = Field(min_length=1, max_length=10)


class RunWorkflowIn(BaseModel):
    input: str = Field(min_length=1, max_length=4000)


class ResearchIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    use_web: bool = True


class ABTestIn(BaseModel):
    prompt_a: str = Field(min_length=1, max_length=4000)
    prompt_b: str = Field(min_length=1, max_length=4000)
    inputs: list[str] = Field(min_length=1, max_length=5)
    model: str | None = Field(default=None, max_length=100)


class PlaygroundIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    agent_id: int | None = None
    system_prompt: str | None = Field(default=None, max_length=8000)
    model: str | None = Field(default=None, max_length=100)
    tools: list[str] | None = Field(default=None, max_length=10)
    temperature: float | None = Field(default=None, ge=0, le=2)
    reflect: bool | None = None


class BenchCase(BaseModel):
    input: str = Field(min_length=1, max_length=2000)
    expect: list[str] = Field(default_factory=list, max_length=10)


class BenchmarkIn(BaseModel):
    cases: list[BenchCase] = Field(min_length=1, max_length=10)


class ScheduleIn(BaseModel):
    agent_id: int
    task: str = Field(min_length=1, max_length=4000)
    interval_minutes: int = Field(ge=5, le=7 * 24 * 60)


class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(pattern="^(viewer|editor|admin)$")


# --- helpers -------------------------------------------------------------------------------

def agent_json(agent: models.Agent) -> dict:
    return {**engine.spec_of(agent), "template_key": agent.template_key,
            "created_at": agent.created_at, "updated_at": agent.updated_at}


def find_agent(db: Session, agent_id: int) -> models.Agent:
    agent = db.get(models.Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return agent


def run_json(run: models.AgentRun, full: bool = True) -> dict:
    data = {"id": run.id, "kind": run.kind, "goal": run.goal, "status": run.status, "agent_id": run.agent_id,
            "workflow_id": run.workflow_id, "output": run.output, "error": run.error,
            "tokens_in": run.tokens_in, "tokens_out": run.tokens_out,
            "estimated_cost": engine.cost(run.tokens_in, run.tokens_out), "duration_ms": run.duration_ms,
            "created_by": run.created_by, "created_at": run.created_at, "finished_at": run.finished_at}
    if full:
        data["plan"] = json.loads(run.plan_json)
        data["steps"] = json.loads(run.steps_json)
        data["next_step"] = run.next_step
    return data


def new_run(db: Session, kind: str, goal: str, who: str, **fields) -> models.AgentRun:
    run = models.AgentRun(kind=kind, goal=goal, created_by=who, **fields)
    db.add(run)
    db.commit()
    return run


def finish(db: Session, run: models.AgentRun, steps: list[dict], output: str, tokens_in: int, tokens_out: int,
           started: float) -> models.AgentRun:
    run.steps_json = json.dumps(steps)
    run.output = output
    run.tokens_in += tokens_in
    run.tokens_out += tokens_out
    run.status = "completed"
    run.duration_ms = int((time.monotonic() - started) * 1000)
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    return run


def fail(db: Session, run: models.AgentRun, exc: Exception):
    run.status = "failed"
    run.error = str(exc)[:1000]
    run.finished_at = datetime.now(timezone.utc)
    db.commit()
    raise HTTPException(status_code=502, detail=f"The model did not answer: {exc}") from exc


def snapshot(db: Session, agent: models.Agent) -> None:
    db.add(models.AgentVersion(agent_id=agent.id, version=agent.version,
                               snapshot_json=json.dumps(engine.spec_of(agent))))


# --- marketplace, plugins, registry --------------------------------------------------------

@router.get("/marketplace")
def marketplace(who: str = Depends(require("viewer"))):
    """Agent templates anyone can install with one click."""
    return [{"key": key, **{k: v for k, v in t.items() if k != "system_prompt"}, "preview": t["system_prompt"][:160]}
            for key, t in TEMPLATES.items()]


@router.post("/marketplace/{key}/install", status_code=201)
def install_template(key: str, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    template = TEMPLATES.get(key)
    if template is None:
        raise HTTPException(status_code=404, detail="Template not found.")
    return _create(AgentIn(name=template["name"], role=template["role"], system_prompt=template["system_prompt"],
                           tools=template["tools"], temperature=template["temperature"]), db, key)


@router.get("/plugins")
def plugins(who: str = Depends(require("viewer"))):
    """Tool / plugin marketplace with live availability (dynamic tool discovery)."""
    return agent_tools.catalog()


@router.get("")
def list_agents(db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """The agent registry."""
    return [agent_json(a) for a in db.query(models.Agent).order_by(models.Agent.id).all()]


@router.post("", status_code=201)
def create_agent(request: AgentIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Custom agent creation (agent builder)."""
    return _create(request, db)


def _create(request: AgentIn, db: Session, template_key: str | None = None) -> dict:
    if db.query(models.Agent).count() >= MAX_AGENTS:
        raise HTTPException(status_code=422, detail=f"At most {MAX_AGENTS} agents.")
    agent = models.Agent(name=request.name, role=request.role, system_prompt=request.system_prompt,
                         model=request.model or None, tools_json=json.dumps(request.tools),
                         temperature=request.temperature, reflect=request.reflect, template_key=template_key)
    db.add(agent)
    db.commit()
    return agent_json(agent)


@router.get("/{agent_id:int}")
def get_agent(agent_id: int, db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    return agent_json(find_agent(db, agent_id))


@router.patch("/{agent_id:int}")
def update_agent(agent_id: int, request: AgentPatch, db: Session = Depends(get_db),
                 who: str = Depends(require("editor"))):
    """Every edit keeps the previous version (agent versioning)."""
    agent = find_agent(db, agent_id)
    changes = request.model_dump(exclude_unset=True)
    if not changes:
        return agent_json(agent)
    snapshot(db, agent)
    for field, value in changes.items():
        if field == "tools":
            agent.tools_json = json.dumps(value)
        elif field in {"name", "role", "system_prompt"} and isinstance(value, str):
            setattr(agent, field, value.strip())
        else:
            setattr(agent, field, value)
    agent.version += 1
    agent.updated_at = datetime.now(timezone.utc)
    db.commit()
    return agent_json(agent)


@router.delete("/{agent_id:int}", status_code=204)
def delete_agent(agent_id: int, db: Session = Depends(get_db), who: str = Depends(require("admin"))):
    db.delete(find_agent(db, agent_id))
    db.commit()
    return Response(status_code=204)


@router.get("/{agent_id:int}/versions")
def versions(agent_id: int, db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    find_agent(db, agent_id)
    rows = (db.query(models.AgentVersion).filter(models.AgentVersion.agent_id == agent_id)
            .order_by(models.AgentVersion.version.desc()).all())
    return [{"version": r.version, "created_at": r.created_at, **json.loads(r.snapshot_json)} for r in rows]


@router.post("/{agent_id:int}/versions/{version}/restore")
def restore_version(agent_id: int, version: int, db: Session = Depends(get_db),
                    who: str = Depends(require("editor"))):
    row = (db.query(models.AgentVersion)
           .filter(models.AgentVersion.agent_id == agent_id, models.AgentVersion.version == version).first())
    if row is None:
        raise HTTPException(status_code=404, detail="Version not found.")
    old = json.loads(row.snapshot_json)
    return update_agent(agent_id, AgentPatch(name=old["name"], role=old["role"], system_prompt=old["system_prompt"],
                                             model=old["model"], tools=old["tools"], temperature=old["temperature"],
                                             reflect=old["reflect"]), db, who)


@router.get("/{agent_id:int}/export")
def export_agent(agent_id: int, db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Agent sharing: a portable JSON definition another workspace can import."""
    spec = engine.spec_of(find_agent(db, agent_id))
    return {"format": "little-agent-lab/agent@1", **{k: spec[k] for k in
            ("name", "role", "system_prompt", "model", "tools", "temperature", "reflect")}}


@router.post("/import", status_code=201)
def import_agent(request: AgentIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    return _create(request, db)


@router.post("/{agent_id:int}/deploy")
def deploy(agent_id: int, http_request: Request, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """One-click deployment: the agent's invoke endpoint, ready for the SDK or curl with an API key."""
    agent = find_agent(db, agent_id)
    url = str(http_request.base_url).rstrip("/") + f"/agents/{agent.id}/invoke"
    return {"agent_id": agent.id, "version": agent.version, "endpoint": url,
            "curl": f"curl -X POST {url} -H 'X-API-Key: <key>' -H 'Content-Type: application/json' -d '{{\"task\": \"...\"}}'",
            "python": f"from little_agent_lab import Client\nClient('<base url>', '<key>').invoke({agent.id}, '...')"}


# --- running agents ------------------------------------------------------------------------

@router.post("/{agent_id:int}/invoke")
def invoke(agent_id: int, request: TaskIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Run one agent on a task (REST API / SDK entry point)."""
    spec = engine.spec_of(find_agent(db, agent_id))
    run = new_run(db, "agent", request.task, who, agent_id=agent_id)
    started = time.monotonic()
    try:
        step = engine.run_agent(spec, request.task, db)
    except AssistantError as exc:
        fail(db, run, exc)
    return run_json(finish(db, run, [step], step["output"], step["tokens_in"], step["tokens_out"], started))


@router.post("/playground")
def playground(request: PlaygroundIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Agent playground and debugger: try an agent (or unsaved overrides) and see every model and tool step."""
    base = engine.spec_of(find_agent(db, request.agent_id)) if request.agent_id else {
        "id": None, "name": "Playground", "role": "", "system_prompt": "You are a helpful assistant.",
        "model": None, "tools": [], "temperature": 0.3, "reflect": True, "version": None}
    try:
        tools = agent_tools.validate(request.tools) if request.tools is not None else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    overrides = {"system_prompt": request.system_prompt, "model": request.model, "tools": tools,
                 "temperature": request.temperature, "reflect": request.reflect}
    spec = {**base, **{k: v for k, v in overrides.items() if v is not None}}
    run = new_run(db, "playground", request.message, who, agent_id=request.agent_id)
    started = time.monotonic()
    try:
        step = engine.run_agent(spec, request.message, db)
    except AssistantError as exc:
        fail(db, run, exc)
    return run_json(finish(db, run, [step], step["output"], step["tokens_in"], step["tokens_out"], started))


def _specs(db: Session, ids: list[int]) -> list[dict]:
    found = {a.id: a for a in db.query(models.Agent).filter(models.Agent.id.in_(ids)).all()}
    missing = [i for i in ids if i not in found]
    if missing:
        raise HTTPException(status_code=404, detail=f"Agent(s) not found: {missing}")
    return [engine.spec_of(found[i]) for i in dict.fromkeys(ids)]


@router.post("/team")
def run_team(request: TeamIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Multi-agent orchestration: plan (task decomposition) -> agents collaborate step by step.
    With require_approval the run waits after planning until a human approves the plan."""
    specs = _specs(db, request.agent_ids)
    run = new_run(db, "team", request.goal, who)
    try:
        plan, tokens_in, tokens_out = engine.plan_team(request.goal, specs)
    except AssistantError as exc:
        fail(db, run, exc)
    if request.require_approval and plan:
        plan[0]["require_approval"] = True
    run.plan_json = json.dumps(plan)
    run.tokens_in, run.tokens_out = tokens_in, tokens_out
    db.commit()
    return run_json(engine.execute(run, db))


@router.post("/swarm")
def run_swarm(request: SwarmIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Multi-agent swarm: agents work in parallel, then their answers are synthesised into one."""
    specs = _specs(db, request.agent_ids)
    run = new_run(db, "swarm", request.task, who)
    started = time.monotonic()
    try:
        steps, final, tokens_in, tokens_out = engine.swarm(specs, request.task)
    except AssistantError as exc:
        fail(db, run, exc)
    steps.append({"agent": "Synthesis", "task": "Combine the answers", "output": final, "tool_calls": [],
                  "reflection": None, "tokens_in": tokens_in, "tokens_out": tokens_out, "ms": 0})
    total_in = sum(s["tokens_in"] for s in steps)
    total_out = sum(s["tokens_out"] for s in steps)
    return run_json(finish(db, run, steps, final, total_in, total_out, started))


@router.post("/research")
def run_research(request: ResearchIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Autonomous research mode: sub-questions, cited sources, a report and a self-review."""
    run = new_run(db, "research", request.question, who)
    started = time.monotonic()
    try:
        result = engine.research(request.question, db, request.use_web)
    except AssistantError as exc:
        fail(db, run, exc)
    run.plan_json = json.dumps([{"agent": "Researcher", "task": q} for q in result["sub_questions"]])
    data = run_json(finish(db, run, result["steps"], result["report"], result["tokens_in"], result["tokens_out"], started))
    data["sources"] = result["sources"]
    return data


@router.post("/ab-test")
def run_ab_test(request: ABTestIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """A/B prompt testing with an LLM judge."""
    run = new_run(db, "abtest", f"A/B test on {len(request.inputs)} input(s)", who)
    started = time.monotonic()
    try:
        result = engine.ab_test(request.prompt_a, request.prompt_b, request.inputs, request.model)
    except AssistantError as exc:
        fail(db, run, exc)
    summary = f"Winner: {result['winner']} (A {result['tally']['A']}, B {result['tally']['B']}, tie {result['tally']['TIE']})"
    data = run_json(finish(db, run, result["results"], summary, result["tokens_in"], result["tokens_out"], started))
    data["ab"] = {"winner": result["winner"], "tally": result["tally"]}
    return data


@router.post("/{agent_id:int}/benchmark")
def run_benchmark(agent_id: int, request: BenchmarkIn, db: Session = Depends(get_db),
                  who: str = Depends(require("editor"))):
    """Agent testing suite: pass rate, latency and tokens over test cases."""
    spec = engine.spec_of(find_agent(db, agent_id))
    run = new_run(db, "benchmark", f"Benchmark ({len(request.cases)} cases)", who, agent_id=agent_id)
    started = time.monotonic()
    try:
        result = engine.benchmark(spec, [c.model_dump() for c in request.cases], db)
    except AssistantError as exc:
        fail(db, run, exc)
    output = json.dumps({k: result[k] for k in ("passed", "total", "pass_rate", "avg_ms")})
    data = run_json(finish(db, run, result["results"], output, result["tokens_in"], result["tokens_out"], started))
    data["benchmark"] = {k: result[k] for k in ("passed", "total", "pass_rate", "avg_ms")}
    return data


# --- runs: history, debugger, human approval -----------------------------------------------

@router.get("/runs")
def list_runs(kind: str | None = None, status: str | None = None, limit: int = 50,
              db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Workflow execution history and agent logs."""
    query = db.query(models.AgentRun)
    if kind:
        query = query.filter(models.AgentRun.kind == kind)
    if status:
        query = query.filter(models.AgentRun.status == status)
    rows = query.order_by(models.AgentRun.created_at.desc()).limit(max(1, min(limit, 200))).all()
    return [run_json(r, full=False) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: str, db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Full trace of a run: plan, each agent step, tool calls and reflection (agent debugger)."""
    run = db.get(models.AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run_json(run)


@router.post("/runs/{run_id}/approve")
def approve(run_id: str, request: ApproveIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    """Human in the loop: approve the waiting step (the run continues) or reject it (the run stops)."""
    run = db.get(models.AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    if run.status != "awaiting_approval":
        raise HTTPException(status_code=409, detail="This run is not waiting for approval.")
    plan = json.loads(run.plan_json)
    if not request.approved:
        run.status = "rejected"
        run.error = f"Rejected by {who}" + (f": {request.note}" if request.note else "")
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        return run_json(run)
    plan[run.next_step]["approved"] = True
    plan[run.next_step]["approved_by"] = who
    run.plan_json = json.dumps(plan)
    db.commit()
    return run_json(engine.execute(run, db))


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: str, db: Session = Depends(get_db), who: str = Depends(require("admin"))):
    run = db.get(models.AgentRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found.")
    db.delete(run)
    db.commit()
    return Response(status_code=204)


# --- workflows (visual builder backend), webhooks ------------------------------------------

def workflow_json(workflow: models.Workflow) -> dict:
    return {"id": workflow.id, "name": workflow.name, "description": workflow.description,
            "steps": json.loads(workflow.steps_json), "created_at": workflow.created_at}


@router.get("/workflows")
def list_workflows(db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    return [workflow_json(w) for w in db.query(models.Workflow).order_by(models.Workflow.id).all()]


@router.post("/workflows", status_code=201)
def create_workflow(request: WorkflowIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    _specs(db, [s.agent_id for s in request.steps])
    workflow = models.Workflow(name=request.name.strip(), description=request.description.strip(),
                               steps_json=json.dumps([s.model_dump() for s in request.steps]))
    db.add(workflow)
    db.commit()
    return workflow_json(workflow)


def find_workflow(db: Session, workflow_id: int) -> models.Workflow:
    workflow = db.get(models.Workflow, workflow_id)
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found.")
    return workflow


@router.put("/workflows/{workflow_id}")
def update_workflow(workflow_id: int, request: WorkflowIn, db: Session = Depends(get_db),
                    who: str = Depends(require("editor"))):
    workflow = find_workflow(db, workflow_id)
    _specs(db, [s.agent_id for s in request.steps])
    workflow.name, workflow.description = request.name.strip(), request.description.strip()
    workflow.steps_json = json.dumps([s.model_dump() for s in request.steps])
    db.commit()
    return workflow_json(workflow)


@router.delete("/workflows/{workflow_id}", status_code=204)
def delete_workflow(workflow_id: int, db: Session = Depends(get_db), who: str = Depends(require("admin"))):
    db.delete(find_workflow(db, workflow_id))
    db.commit()
    return Response(status_code=204)


def start_workflow(db: Session, workflow: models.Workflow, text: str, who: str) -> models.AgentRun:
    steps = json.loads(workflow.steps_json)
    names = {a.id: a.name for a in db.query(models.Agent).all()}
    plan = [{"agent_id": s["agent_id"], "agent": names.get(s["agent_id"], "?"), "task": s["instruction"],
             "require_approval": s.get("require_approval", False)} for s in steps]
    run = new_run(db, "workflow", text, who, workflow_id=workflow.id, plan_json=json.dumps(plan))
    return engine.execute(run, db)


@router.post("/workflows/{workflow_id}/run")
def run_workflow(workflow_id: int, request: RunWorkflowIn, db: Session = Depends(get_db),
                 who: str = Depends(require("editor"))):
    """Instructions may use {input} (the run input) and {previous} (the last step's output)."""
    return run_json(start_workflow(db, find_workflow(db, workflow_id), request.input, who))


def webhook_token(workflow_id: int) -> str:
    return hmac.new(WEBHOOK_SECRET.encode(), f"workflow:{workflow_id}".encode(), hashlib.sha256).hexdigest()


@router.get("/workflows/{workflow_id}/webhook")
def get_webhook(workflow_id: int, http_request: Request, db: Session = Depends(get_db),
                who: str = Depends(require("admin"))):
    """Event-driven trigger: another system POSTs {"input": "..."} to this URL to start the workflow."""
    find_workflow(db, workflow_id)
    if len(WEBHOOK_SECRET) < 32:
        raise HTTPException(status_code=503, detail="Set AGENT_WEBHOOK_SECRET (32+ characters) to enable webhooks.")
    base = str(http_request.base_url).rstrip("/")
    return {"url": f"{base}/agents/hooks/workflows/{workflow_id}?token={webhook_token(workflow_id)}"}


@router.post("/hooks/workflows/{workflow_id}")
def webhook(workflow_id: int, request: RunWorkflowIn, token: str = "", db: Session = Depends(get_db)):
    if len(WEBHOOK_SECRET) < 32 or not hmac.compare_digest(token, webhook_token(workflow_id)):
        raise HTTPException(status_code=403, detail="Invalid webhook token.")
    run = start_workflow(db, find_workflow(db, workflow_id), request.input, "webhook")
    return {"run_id": run.id, "status": run.status}


# --- scheduled agents ----------------------------------------------------------------------

def schedule_json(s: models.AgentSchedule) -> dict:
    return {"id": s.id, "agent_id": s.agent_id, "task": s.task, "interval_minutes": s.interval_minutes,
            "enabled": s.enabled, "next_run_at": s.next_run_at, "last_run_id": s.last_run_id}


@router.get("/schedules")
def list_schedules(db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    return [schedule_json(s) for s in db.query(models.AgentSchedule).order_by(models.AgentSchedule.id).all()]


@router.post("/schedules", status_code=201)
def create_schedule(request: ScheduleIn, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    find_agent(db, request.agent_id)
    schedule = models.AgentSchedule(agent_id=request.agent_id, task=request.task.strip(),
                                    interval_minutes=request.interval_minutes,
                                    next_run_at=datetime.now(timezone.utc) + timedelta(minutes=request.interval_minutes))
    db.add(schedule)
    db.commit()
    return schedule_json(schedule)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, db: Session = Depends(get_db), who: str = Depends(require("editor"))):
    schedule = db.get(models.AgentSchedule, schedule_id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found.")
    db.delete(schedule)
    db.commit()
    return Response(status_code=204)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def run_due_schedules(db: Session, now: datetime | None = None) -> list[str]:
    """Runs every enabled schedule that is due; returns the new run ids."""
    now = now or datetime.now(timezone.utc)
    run_ids = []
    for schedule in db.query(models.AgentSchedule).filter(models.AgentSchedule.enabled.is_(True)).all():
        if _aware(schedule.next_run_at) > now:
            continue
        agent = db.get(models.Agent, schedule.agent_id)
        schedule.next_run_at = now + timedelta(minutes=schedule.interval_minutes)
        if agent is None:
            schedule.enabled = False
            db.commit()
            continue
        run = new_run(db, "scheduled", schedule.task, "scheduler", agent_id=agent.id)
        started = time.monotonic()
        try:
            step = engine.run_agent(engine.spec_of(agent), schedule.task, db)
            finish(db, run, [step], step["output"], step["tokens_in"], step["tokens_out"], started)
        except Exception as exc:  # one failing schedule must not stop the others
            run.status, run.error = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
            run.finished_at = datetime.now(timezone.utc)
        schedule.last_run_id = run.id
        db.commit()
        run_ids.append(run.id)
    return run_ids


def start_scheduler() -> None:
    if not SCHEDULER_ENABLED:
        return

    def loop():
        while True:
            time.sleep(60)
            db = SessionLocal()
            try:
                run_due_schedules(db)
            except Exception as exc:
                print(f"Agent scheduler: {type(exc).__name__}: {exc}")
            finally:
                db.close()
    threading.Thread(target=loop, name="agent-scheduler", daemon=True).start()


# --- monitoring, analytics, scorecards, knowledge graph ------------------------------------

@router.get("/analytics")
def analytics(days: int = 14, db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Usage analytics, token tracking and cost monitoring across all runs."""
    since = datetime.now(timezone.utc) - timedelta(days=max(1, min(days, 90)))
    runs = [r for r in db.query(models.AgentRun).all() if _aware(r.created_at) >= since]
    per_day: dict[str, int] = Counter(_aware(r.created_at).date().isoformat() for r in runs)
    tokens_in = sum(r.tokens_in for r in runs)
    tokens_out = sum(r.tokens_out for r in runs)
    names = {a.id: a.name for a in db.query(models.Agent).all()}
    per_agent: dict[int, list[models.AgentRun]] = defaultdict(list)
    for r in runs:
        if r.agent_id:
            per_agent[r.agent_id].append(r)
    finished = [r for r in runs if r.status in {"completed", "failed"}]
    return {
        "days": days, "runs": len(runs), "by_kind": dict(Counter(r.kind for r in runs)),
        "by_status": dict(Counter(r.status for r in runs)),
        "success_rate": round(100 * sum(r.status == "completed" for r in finished) / max(1, len(finished)), 1),
        "tokens_in": tokens_in, "tokens_out": tokens_out, "estimated_cost": engine.cost(tokens_in, tokens_out),
        "avg_duration_ms": int(sum(r.duration_ms for r in finished) / max(1, len(finished))),
        "runs_per_day": dict(sorted(per_day.items())),
        "top_agents": sorted(({"agent_id": i, "name": names.get(i, "deleted"), "runs": len(rs)}
                              for i, rs in per_agent.items()), key=lambda x: -x["runs"])[:10],
        "recent_failures": [run_json(r, full=False) for r in
                            sorted((r for r in runs if r.status == "failed"), key=lambda r: _aware(r.created_at),
                                   reverse=True)[:5]],
        "awaiting_approval": sum(r.status == "awaiting_approval" for r in runs),
    }


@router.get("/health")
def health(db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Agent health monitoring: recent failure rate, waiting approvals, scheduler and tool availability."""
    day_ago = datetime.now(timezone.utc) - timedelta(hours=24)
    recent = [r for r in db.query(models.AgentRun).all() if _aware(r.created_at) >= day_ago]
    failed = sum(r.status == "failed" for r in recent)
    rate = round(100 * failed / max(1, len(recent)), 1)
    return {"status": "degraded" if len(recent) >= 3 and rate > 50 else "ok", "runs_24h": len(recent),
            "failure_rate_24h": rate, "awaiting_approval": sum(r.status == "awaiting_approval" for r in recent),
            "scheduler": SCHEDULER_ENABLED, "schedules": db.query(models.AgentSchedule).count(),
            "tools": {t["name"]: t["available"] for t in agent_tools.catalog()}}


@router.get("/{agent_id:int}/scorecard")
def scorecard(agent_id: int, db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Agent performance scorecard: reliability, speed, cost, quality (benchmarks and reflection)."""
    agent = find_agent(db, agent_id)
    runs = db.query(models.AgentRun).filter(models.AgentRun.agent_id == agent_id).all()
    finished = [r for r in runs if r.status in {"completed", "failed"}]
    success = 100 * sum(r.status == "completed" for r in finished) / max(1, len(finished))
    steps = [s for r in runs for s in json.loads(r.steps_json) if isinstance(s, dict) and "reflection" in s]
    revised = sum(1 for s in steps if (s.get("reflection") or {}).get("revised"))
    benches = sorted((r for r in runs if r.kind == "benchmark" and r.status == "completed"),
                     key=lambda r: _aware(r.created_at))
    pass_rate = json.loads(benches[-1].output)["pass_rate"] if benches else None
    avg_ms = int(sum(r.duration_ms for r in finished) / max(1, len(finished)))
    speed = 100 if avg_ms <= 5000 else max(0, 100 - (avg_ms - 5000) // 500)
    quality = pass_rate if pass_rate is not None else 100 - 100 * revised / max(1, len(steps))
    score = round(0.4 * success + 0.4 * quality + 0.2 * speed, 1) if finished else None
    return {"agent_id": agent.id, "name": agent.name, "version": agent.version, "runs": len(runs),
            "success_rate": round(success, 1), "avg_duration_ms": avg_ms,
            "avg_tokens": int(sum(r.tokens_in + r.tokens_out for r in runs) / max(1, len(runs))),
            "estimated_cost": engine.cost(sum(r.tokens_in for r in runs), sum(r.tokens_out for r in runs)),
            "self_corrections": revised, "benchmark_pass_rate": pass_rate, "score": score,
            "grade": None if score is None else "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 50 else "D"}


@router.get("/knowledge-graph")
def graph(db: Session = Depends(get_db), who: str = Depends(require("viewer"))):
    """Documents, the people/organizations/amounts they mention, and how those entities connect."""
    return knowledge_graph.build(db)


# --- API keys (team access with roles) -----------------------------------------------------

@router.get("/api-keys")
def list_keys(db: Session = Depends(get_db), who: str = Depends(require("admin"))):
    return [{"id": k.id, "name": k.name, "role": k.role, "prefix": k.prefix, "revoked": k.revoked,
             "created_at": k.created_at, "last_used_at": k.last_used_at}
            for k in db.query(models.ApiKey).order_by(models.ApiKey.id).all()]


@router.post("/api-keys", status_code=201)
def create_key(request: ApiKeyIn, db: Session = Depends(get_db), who: str = Depends(require("admin"))):
    """The key is shown once; only its SHA-256 hash is stored."""
    raw = "lal_" + secrets.token_urlsafe(32)
    key = models.ApiKey(name=request.name.strip(), role=request.role, prefix=raw[:10], key_hash=_hash(raw))
    db.add(key)
    db.commit()
    return {"id": key.id, "name": key.name, "role": key.role, "key": raw,
            "note": "Copy this key now; it will not be shown again."}


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: int, db: Session = Depends(get_db), who: str = Depends(require("admin"))):
    key = db.get(models.ApiKey, key_id)
    if key is None:
        raise HTTPException(status_code=404, detail="API key not found.")
    key.revoked = True
    db.commit()
    return Response(status_code=204)

