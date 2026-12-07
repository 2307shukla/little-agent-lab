"""Agents platform: builder, versions, marketplace, plugins, tools, reflection, teams, approval,
swarm, workflows, webhooks, schedules, research, A/B tests, benchmarks, analytics and API keys."""

import json
from datetime import datetime, timedelta, timezone

import pytest

# test_api configures the database (SQLite) and environment, so it must be imported before the app.
from tests.test_api import SessionLocal, client, fresh_db, main, models  # noqa: F401, I001
from app import agent_engine, agent_tools, agents, knowledge_graph  # noqa: E402


class FakeLLM:
    """Scripted model: picks a reply from the system prompt, and records every call."""

    def __init__(self, critic="OK", tool_first=True, judge="A\nA is clearer."):
        self.calls = []
        self.critic = critic
        self.tool_first = tool_first
        self.judge = judge

    def __call__(self, messages, model=None, temperature=0.3):
        self.calls.append(messages)
        system = messages[0]["content"]
        last = messages[-1]["content"]
        if system.startswith("You review an AI agent"):
            return self.critic, 10, 2
        if system.startswith("You are the orchestrator"):
            return "Researcher | Find the facts\nWriter | Write the summary\nNobody | ignored", 20, 10
        if system.startswith("Several AI agents"):
            return "Combined answer", 15, 5
        if system.startswith("You compare two answers"):
            return self.judge, 12, 3
        if system.startswith("Break the research question"):
            return "1. What is the policy?\n2. Who approves it?", 8, 6
        if system.startswith("Write a research report"):
            return "Report with [S1].", 30, 20
        if "A reviewer found these problems" in last:
            return "FINAL: Corrected answer", 9, 4
        if "TOOL:" in system and self.tool_first and "Result of" not in last:
            return "TOOL: calculator | 2+3", 11, 4
        if "Result of calculator" in last:
            return "FINAL: The result is 5", 13, 5
        return "FINAL: Done: " + last[-40:], 7, 3


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(agent_engine, "llm", fake)
    return fake


def make_agent(client, name="Researcher", tools=("calculator",), reflect=True, role="Finds facts"):
    response = client.post("/agents", json={"name": name, "role": role, "system_prompt": f"You are {name}.",
                                            "tools": list(tools), "reflect": reflect})
    assert response.status_code == 201, response.text
    return response.json()


# --- builder, registry, versions, sharing ---------------------------------------------------

def test_builder_registry_versions_and_restore(client):
    agent = make_agent(client)
    assert agent["version"] == 1 and agent["tools"] == ["calculator"]
    assert client.post("/agents", json={"name": "x", "system_prompt": "y", "tools": ["rm_rf"]}).status_code == 422
    edited = client.patch(f"/agents/{agent['id']}", json={"system_prompt": "New prompt", "tools": []}).json()
    assert edited["version"] == 2 and edited["tools"] == []
    history = client.get(f"/agents/{agent['id']}/versions").json()
    assert [v["version"] for v in history] == [1] and history[0]["system_prompt"] == "You are Researcher."
    restored = client.post(f"/agents/{agent['id']}/versions/1/restore").json()
    assert restored["system_prompt"] == "You are Researcher." and restored["version"] == 3
    assert client.post(f"/agents/{agent['id']}/versions/9/restore").status_code == 404
    assert [a["name"] for a in client.get("/agents").json()] == ["Researcher"]
    assert client.get("/agents/999").status_code == 404


def test_sharing_and_one_click_deploy(client):
    agent = make_agent(client)
    exported = client.get(f"/agents/{agent['id']}/export").json()
    assert exported["format"] == "little-agent-lab/agent@1" and "id" not in exported
    exported.pop("format")
    copy = client.post("/agents/import", json=exported)
    assert copy.status_code == 201 and copy.json()["id"] != agent["id"]
    deployed = client.post(f"/agents/{agent['id']}/deploy").json()
    assert deployed["endpoint"].endswith(f"/agents/{agent['id']}/invoke") and "X-API-Key" in deployed["curl"]


def test_marketplace_install_and_plugins(client):
    templates = client.get("/agents/marketplace").json()
    keys = {t["key"] for t in templates}
    assert {"researcher", "analyst", "writer", "reviewer", "coder", "doc_intel"} <= keys
    assert "system_prompt" not in templates[0]
    installed = client.post("/agents/marketplace/researcher/install")
    assert installed.status_code == 201 and installed.json()["template_key"] == "researcher"
    assert client.post("/agents/marketplace/nope/install").status_code == 404
    plugins = {p["name"]: p for p in client.get("/agents/plugins").json()}
    assert {"search_documents", "web_search", "calculator", "run_python", "knowledge_graph"} <= set(plugins)
    assert plugins["calculator"]["available"] is True


# --- tools and the engine -------------------------------------------------------------------

def test_tool_permissions_and_safe_calculator():
    db = SessionLocal()
    try:
        assert agent_tools.run("calculator", "2*(3+4)", ["calculator"], db) == "14"
        assert "not allowed" in agent_tools.run("calculator", "1+1", [], db)
        assert "error" in agent_tools.run("calculator", "__import__('os')", ["calculator"], db).lower()
        assert "error" in agent_tools.run("calculator", "2**1000", ["calculator"], db).lower()
        assert "Unknown" in agent_tools.run("nope", "", ["nope"], db)
        assert "turned off" in agent_tools.run("web_search", "x", ["web_search"], db)
        assert "No documents" in agent_tools.run("search_documents", "x", ["search_documents"], db)
    finally:
        db.close()


def test_invoke_uses_tools_reflects_and_tracks_tokens(client, llm):
    agent = make_agent(client)
    run = client.post(f"/agents/{agent['id']}/invoke", json={"task": "What is 2+3?"}).json()
    assert run["status"] == "completed" and run["output"] == "The result is 5"
    step = run["steps"][0]
    assert step["tool_calls"] == [{"tool": "calculator", "input": "2+3", "output": "5"}]
    assert step["reflection"] == {"critique": "OK", "revised": False}
    assert run["tokens_in"] > 0 and run["tokens_out"] > 0 and step["agent_version"] == 1
    # The tool result reached the model as untrusted data.
    assert any("<tool_result>" in m["content"] for call in llm.calls for m in call)


def test_reflection_revises_a_flawed_answer(client, monkeypatch):
    fake = FakeLLM(critic="- The number is wrong.", tool_first=False)
    monkeypatch.setattr(agent_engine, "llm", fake)
    agent = make_agent(client, tools=())
    step = client.post(f"/agents/{agent['id']}/invoke", json={"task": "Explain"}).json()["steps"][0]
    assert step["output"] == "Corrected answer"
    assert step["reflection"]["revised"] is True and "wrong" in step["reflection"]["critique"]


def test_playground_overrides_without_saving(client, llm):
    agent = make_agent(client)
    run = client.post("/agents/playground", json={"agent_id": agent["id"], "message": "Hi", "tools": [],
                                                  "reflect": False}).json()
    assert run["kind"] == "playground" and run["steps"][0]["reflection"] is None
    assert client.get(f"/agents/{agent['id']}").json()["tools"] == ["calculator"]
    assert client.post("/agents/playground", json={"message": "Hi", "tools": ["bad"]}).status_code == 422


# --- orchestration, collaboration, human in the loop, swarm ---------------------------------

def test_team_plans_collaborates_and_waits_for_approval(client, llm):
    researcher = make_agent(client, "Researcher", tools=())
    writer = make_agent(client, "Writer", tools=(), role="Writes")
    run = client.post("/agents/team", json={"goal": "Brief on the policy", "agent_ids": [researcher["id"], writer["id"]],
                                            "require_approval": True}).json()
    assert run["status"] == "awaiting_approval" and [p["agent"] for p in run["plan"]] == ["Researcher", "Writer"]
    assert run["steps"] == []
    approved = client.post(f"/agents/runs/{run['id']}/approve", json={"approved": True}).json()
    assert approved["status"] == "completed" and len(approved["steps"]) == 2
    assert approved["plan"][0]["approved_by"] == "owner"
    # The writer saw the researcher's output (agent collaboration).
    writer_call = next(c for c in llm.calls if c[0]["content"].startswith("You are Writer") )
    assert "[Researcher]" in writer_call[1]["content"]
    assert client.post(f"/agents/runs/{run['id']}/approve", json={"approved": True}).status_code == 409


def test_rejecting_a_plan_stops_the_run(client, llm):
    agent = make_agent(client, tools=())
    run = client.post("/agents/team", json={"goal": "x", "agent_ids": [agent["id"]], "require_approval": True}).json()
    rejected = client.post(f"/agents/runs/{run['id']}/approve", json={"approved": False, "note": "not now"}).json()
    assert rejected["status"] == "rejected" and "not now" in rejected["error"]


def test_swarm_runs_agents_and_synthesises(client, llm):
    a = make_agent(client, "A", tools=())
    b = make_agent(client, "B", tools=())
    run = client.post("/agents/swarm", json={"task": "Ideas?", "agent_ids": [a["id"], b["id"]]}).json()
    assert run["status"] == "completed" and run["output"] == "Combined answer"
    assert [s["agent"] for s in run["steps"]] == ["A", "B", "Synthesis"]
    assert client.post("/agents/swarm", json={"task": "x", "agent_ids": [a["id"], 999]}).status_code == 404


# --- workflows, webhooks, schedules ---------------------------------------------------------

def test_workflow_with_approval_step_and_history(client, llm):
    a = make_agent(client, "Drafter", tools=())
    b = make_agent(client, "Editor", tools=())
    flow = client.post("/agents/workflows", json={"name": "Draft and edit", "steps": [
        {"agent_id": a["id"], "instruction": "Draft about {input}"},
        {"agent_id": b["id"], "instruction": "Edit this: {previous}", "require_approval": True}]})
    assert flow.status_code == 201
    run = client.post(f"/agents/workflows/{flow.json()['id']}/run", json={"input": "solar"}).json()
    assert run["status"] == "awaiting_approval" and len(run["steps"]) == 1 and run["next_step"] == 1
    assert "Draft about solar" in run["steps"][0]["task"]
    done = client.post(f"/agents/runs/{run['id']}/approve", json={"approved": True}).json()
    assert done["status"] == "completed" and done["steps"][1]["task"].startswith("Edit this: Done")
    history = client.get("/agents/runs", params={"kind": "workflow"}).json()
    assert [r["id"] for r in history] == [run["id"]] and "steps" not in history[0]
    assert client.post("/agents/workflows", json={"name": "x", "steps": [{"agent_id": 999, "instruction": "y"}]}).status_code == 404


def test_webhook_needs_a_valid_token(client, llm, monkeypatch):
    agent = make_agent(client, tools=())
    flow = client.post("/agents/workflows", json={"name": "Hook", "steps": [
        {"agent_id": agent["id"], "instruction": "Handle {input}"}]}).json()
    assert client.get(f"/agents/workflows/{flow['id']}/webhook").status_code == 503
    monkeypatch.setattr(agents, "WEBHOOK_SECRET", "s" * 40)
    url = client.get(f"/agents/workflows/{flow['id']}/webhook").json()["url"]
    path = url.split("://", 1)[1].split("/", 1)[1]
    ok = client.post("/" + path, json={"input": "new order"})
    assert ok.status_code == 200 and ok.json()["status"] == "completed"
    assert client.post(f"/agents/hooks/workflows/{flow['id']}?token=bad", json={"input": "x"}).status_code == 403


def test_scheduled_agents_run_when_due(client, llm):
    agent = make_agent(client, tools=())
    schedule = client.post("/agents/schedules", json={"agent_id": agent["id"], "task": "Daily digest",
                                                      "interval_minutes": 60}).json()
    db = SessionLocal()
    try:
        assert agents.run_due_schedules(db) == []
        later = datetime.now(timezone.utc) + timedelta(minutes=61)
        ran = agents.run_due_schedules(db, now=later)
        assert len(ran) == 1
        assert db.get(models.AgentRun, ran[0]).status == "completed"
    finally:
        db.close()
    listed = client.get("/agents/schedules").json()[0]
    assert listed["id"] == schedule["id"] and listed["last_run_id"] == ran[0]
    assert client.post("/agents/schedules", json={"agent_id": agent["id"], "task": "x",
                                                  "interval_minutes": 1}).status_code == 422


# --- research, A/B, benchmark, analytics, scorecard -----------------------------------------

def test_autonomous_research_cites_sources(client, llm):
    db = SessionLocal()
    doc = models.Document(filename="policy.pdf", object_key="k1", status="completed")
    db.add(doc)
    db.commit()
    db.add(models.DocumentChunk(document_id=doc.id, page=2, chunk_index=0, text="The leave policy is approved by HR."))
    db.commit()
    db.close()
    run = client.post("/agents/research", json={"question": "Who approves the leave policy?", "use_web": False}).json()
    assert run["status"] == "completed" and run["output"] == "Report with [S1]."
    assert run["sources"] and run["sources"][0]["tool"] == "search_documents" and "policy.pdf p.2" in run["sources"][0]["text"]
    assert [p["task"] for p in run["plan"]] == ["What is the policy?", "Who approves it?"]


def test_ab_test_picks_a_winner(client, llm):
    run = client.post("/agents/ab-test", json={"prompt_a": "Be brief.", "prompt_b": "Be verbose.",
                                               "inputs": ["Explain RAG", "Explain agents"]}).json()
    assert run["ab"] == {"winner": "A", "tally": {"A": 2, "B": 0, "TIE": 0}}
    assert run["steps"][0]["winner"] == "A"


def test_benchmark_and_scorecard(client, llm):
    agent = make_agent(client)
    bench = client.post(f"/agents/{agent['id']}/benchmark", json={"cases": [
        {"input": "2+3?", "expect": ["5"]}, {"input": "2+3?", "expect": ["seven"]}]}).json()
    assert bench["benchmark"]["passed"] == 1 and bench["benchmark"]["pass_rate"] == 50.0
    card = client.get(f"/agents/{agent['id']}/scorecard").json()
    assert card["benchmark_pass_rate"] == 50.0 and card["runs"] == 1 and card["grade"] in {"A", "B", "C", "D"}


def test_analytics_health_and_failures(client, llm, monkeypatch):
    agent = make_agent(client)
    client.post(f"/agents/{agent['id']}/invoke", json={"task": "2+3"})

    def broken(*args, **kwargs):
        raise agents.AssistantError("Could not reach local Ollama.")
    monkeypatch.setattr(agent_engine, "llm", broken)
    failed = client.post(f"/agents/{agent['id']}/invoke", json={"task": "x"})
    assert failed.status_code == 502
    stats = client.get("/agents/analytics").json()
    assert stats["runs"] == 2 and stats["by_status"] == {"completed": 1, "failed": 1}
    assert stats["success_rate"] == 50.0 and stats["tokens_in"] > 0 and stats["top_agents"][0]["runs"] == 2
    assert len(stats["recent_failures"]) == 1
    health = client.get("/agents/health").json()
    assert health["runs_24h"] == 2 and "calculator" in health["tools"]


def test_knowledge_graph_links_documents_and_entities(client):
    db = SessionLocal()
    for i, name in enumerate(["a.pdf", "b.pdf"], start=1):
        db.add(models.Document(id=i, filename=name, object_key=f"k{i}", status="completed"))
    db.commit()
    entities = [{"name": "Acme Corp", "type": "organization"}, {"name": "Jane Doe", "type": "person"},
                {"name": "2026", "type": "date"}]
    for i in (1, 2):
        db.add(models.DocumentInsight(document_id=i, status="completed", entities_json=json.dumps(entities)))
    db.commit()
    db.close()
    graph = client.get("/agents/knowledge-graph").json()
    assert graph["stats"] == {"documents": 2, "entities": 2, "edges": 5}
    assert {"source": "organization:acme corp", "target": "person:jane doe", "relation": "co_occurs", "weight": 2} in graph["edges"]
    db = SessionLocal()
    try:
        assert "mentioned in a.pdf, b.pdf" in knowledge_graph.lookup("acme", db)
    finally:
        db.close()


# --- role-based access with API keys --------------------------------------------------------

def test_api_keys_enforce_roles(client, llm):
    admin_key = client.post("/agents/api-keys", json={"name": "Ops", "role": "admin"}).json()["key"]
    viewer = client.post("/agents/api-keys", json={"name": "Guest", "role": "viewer"}, headers={"X-API-Key": admin_key})
    assert viewer.status_code == 201
    viewer_key = viewer.json()["key"]
    assert client.get("/agents", headers={"X-API-Key": viewer_key}).status_code == 200
    blocked = client.post("/agents", headers={"X-API-Key": viewer_key},
                          json={"name": "x", "system_prompt": "y"})
    assert blocked.status_code == 403 and "viewer" in blocked.json()["detail"]
    assert client.get("/agents/api-keys", headers={"X-API-Key": viewer_key}).status_code == 403
    assert client.get("/agents", headers={"X-API-Key": "lal_wrong"}).status_code == 401
    keys = client.get("/agents/api-keys").json()
    assert all("key_hash" not in k and "key" not in k for k in keys)
    assert agents.valid_api_key(viewer_key) and not agents.valid_api_key("lal_wrong")
    client.delete(f"/agents/api-keys/{viewer.json()['id']}")
    assert client.get("/agents", headers={"X-API-Key": viewer_key}).status_code == 401
    assert client.post("/agents/api-keys", json={"name": "x", "role": "root"}).status_code == 422
