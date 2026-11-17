"""Just chat with web search, spreadsheet chats, and long-term memory."""

import json

import pytest

from tests.test_api import SessionLocal, client, fresh_db, main, models  # noqa: F401
from tests.test_chat import FakeOllama, parse_sse, use_ollama
from app import datasets, general, websearch

RESULTS = [{"title": "Rupee news", "url": "https://example.org/rupee", "snippet": "The rupee closed at 84.1 per dollar."}]


# --- web search ----------------------------------------------------------------------

def test_web_results_are_given_to_the_model_and_cited(client, monkeypatch):
    searched = []
    monkeypatch.setattr(websearch, "search", lambda q: searched.append(q) or RESULTS)
    fake = use_ollama(monkeypatch, FakeOllama(["It closed at 84.1 [Web 1]."]))
    with client.stream("POST", "/chat/stream", json={"question": "What did the rupee close at today?", "web": True}) as r:
        events = parse_sse(r.read().decode())
    meta = events[0][1]
    assert meta["web"] is True and meta["sources"][0]["url"] == "https://example.org/rupee"
    sent = fake.calls[-1]["messages"]
    assert "<web_results>" in sent[-1]["content"] and sent[-1]["content"].endswith("What did the rupee close at today?")
    assert "cite [Web N]" in sent[0]["content"]
    assert searched == ["What did the rupee close at today?"]
    saved = client.get(f"/sessions/{events[-1][1]['session_id']}/messages").json()
    assert saved[1]["sources"][0]["kind"] == "web" and saved[0]["content"] == "What did the rupee close at today?"


def test_without_web_nothing_is_searched(client, monkeypatch):
    monkeypatch.setattr(websearch, "search", lambda q: pytest.fail("searched without permission"))
    fake = use_ollama(monkeypatch, FakeOllama(["ok"]))
    body = client.post("/chat", json={"question": "Hello there"}).json()
    assert body["web"] is False and "<web_results>" not in fake.calls[-1]["messages"][-1]["content"]


def test_web_failure_still_answers_and_says_so(client, monkeypatch):
    def down(q):
        raise websearch.WebSearchError("Web search is unavailable.")
    monkeypatch.setattr(websearch, "search", down)
    use_ollama(monkeypatch, FakeOllama(["I can't check the web right now."]))
    body = client.post("/chat", json={"question": "Latest Python version please", "web": True}).json()
    assert body["web"] is False and body["web_error"] == "Web search is unavailable."


def test_short_follow_ups_search_with_the_previous_question(client, monkeypatch):
    searched = []
    monkeypatch.setattr(websearch, "search", lambda q: searched.append(q) or RESULTS)
    use_ollama(monkeypatch, FakeOllama(["ok"]))
    sid = client.post("/chat", json={"question": "Who won the 2026 cricket world cup final?"}).json()["session_id"]
    client.post("/chat", json={"question": "And the score?", "session_id": sid, "web": True})
    assert searched == ["Who won the 2026 cricket world cup final? And the score?"]


# --- memory ------------------------------------------------------------------------

@pytest.mark.parametrize("message, fact", [
    ("Remember that I work as a Java developer.", "I work as a Java developer"),
    ("please remember: my sister's birthday is 3 May", "my sister's birthday is 3 May"),
    ("Keep in mind I prefer short answers", "I prefer short answers"),
    ("Remember when we talked about Docker?", None),
    ("remember how to reverse a list", None),
    ("Can you remember things?", None),
    ("What is 2 + 2?", None),
])
def test_what_counts_as_a_memory(message, fact):
    assert general.memory_from(message) == fact


def test_remembered_facts_are_used_in_every_chat(client, monkeypatch):
    fake = use_ollama(monkeypatch, FakeOllama(["Got it."]))
    with client.stream("POST", "/chat/stream", json={"question": "Remember that I live in Pune"}) as r:
        events = parse_sse(r.read().decode())
    assert events[0][1]["memory_saved"] == "I live in Pune"
    client.post("/chat", json={"question": "Suggest a weekend trip"})  # a new chat
    assert "- I live in Pune" in fake.calls[-1]["messages"][0]["content"]
    assert [m["text"] for m in client.get("/memories").json()] == ["I live in Pune"]


def test_memories_can_be_added_listed_and_forgotten(client):
    first = client.post("/memories", json={"text": "  I like  Python "}).json()
    assert first["text"] == "I like Python"
    assert client.post("/memories", json={"text": "i like python"}).json()["id"] == first["id"]  # no duplicates
    second = client.post("/memories", json={"text": "My team uses Postgres"}).json()
    assert [m["text"] for m in client.get("/memories").json()] == ["My team uses Postgres", "I like Python"]
    assert client.delete(f"/memories/{first['id']}").status_code == 204
    assert client.delete(f"/memories/{first['id']}").status_code == 404
    assert client.delete("/memories").status_code == 204 and client.get("/memories").json() == []
    assert client.post("/memories", json={"text": "x"}).status_code == 422
    assert second["id"]


def test_memory_is_capped(client, monkeypatch):
    monkeypatch.setattr(general, "MAX_MEMORIES", 3)
    for i in range(5):
        client.post("/memories", json={"text": f"fact number {i}"})
    assert [m["text"] for m in client.get("/memories").json()] == ["fact number 4", "fact number 3", "fact number 2"]


def test_regenerate_does_not_save_the_memory_twice(client, monkeypatch):
    use_ollama(monkeypatch, FakeOllama(["Noted."]))
    sid = client.post("/chat", json={"question": "Remember that my cat is called Biscuit"}).json()["session_id"]
    body = client.post("/chat", json={"session_id": sid, "regenerate": True}).json()
    assert body["memory_saved"] is None and len(client.get("/memories").json()) == 1


# --- spreadsheet chats ---------------------------------------------------------------

@pytest.fixture
def dataset(monkeypatch):
    with SessionLocal() as db:
        row = models.Dataset(filename="sales.csv", object_key="sales.csv", rows=3,
                             schema_json=json.dumps({"columns": [{"name": "region"}, {"name": "revenue"}]}))
        db.add(row)
        db.commit()
        dataset_id = row.id
    analysis = {"answer": "North had the most revenue.", "code": "result = df.groupby('region').revenue.sum()",
                "result": {"kind": "value", "text": "North"}, "attempts": 1}
    asked, histories = [], []
    monkeypatch.setattr(datasets, "analyse_question",
                        lambda ds, q, req, history=None: asked.append(q) or histories.append(history) or {**analysis, "question": q})
    return {"id": dataset_id, "asked": asked, "histories": histories}


def test_spreadsheet_questions_become_a_saved_chat(client, dataset):
    body = client.post("/chat/data", json={"dataset_id": dataset["id"], "question": "Which region earned most?"}).json()
    assert body["answer"] == "North had the most revenue." and body["analysis"]["result"]["text"] == "North"
    saved = client.get(f"/sessions/{body['session_id']}/messages").json()
    assert [m["role"] for m in saved] == ["user", "assistant"]
    assert saved[1]["analysis"]["code"].startswith("result =") and saved[1]["sources"] == []
    client.post("/chat/data", json={"dataset_id": dataset["id"], "question": "And the least?", "session_id": body["session_id"]})
    rows = client.get("/chat/data/sessions", params={"dataset_id": dataset["id"]}).json()
    assert len(rows) == 1 and rows[0]["message_count"] == 4 and rows[0]["dataset_id"] == dataset["id"]
    # spreadsheet chats don't show up among Just chats or workspace chats
    assert client.get("/chat/sessions").json() == [] and client.get("/workspace/sessions").json() == []


def test_spreadsheet_follow_ups_get_the_earlier_turns(client, dataset):
    sid = client.post("/chat/data", json={"dataset_id": dataset["id"], "question": "Which region earned most?"}).json()["session_id"]
    client.post("/chat/data", json={"dataset_id": dataset["id"], "question": "What was its total?", "session_id": sid})
    assert dataset["histories"][0] == []
    assert dataset["histories"][1] == [{"question": "Which region earned most?", "answer": "North had the most revenue.",
                                        "code": "result = df.groupby('region').revenue.sum()", "result": "North"}]


def test_history_goes_into_the_prompt():
    block = datasets.history_block([{"question": f"Q{i}", "answer": "A", "code": f"result = {i}", "result": "R"} for i in range(5)])
    assert "Q: Q4" in block and "Q: Q2" in block and "Q: Q1" not in block and "Code: result = 4" in block
    assert datasets.history_block([]) == "" and datasets.history_block(None) == ""


def test_just_chat_answers_from_a_pinned_spreadsheet(client, dataset):
    body = client.post("/chat", json={"question": "Which region earned most?", "dataset_id": dataset["id"]}).json()
    assert body["answer"] == "North had the most revenue."
    assert body["analysis"]["filename"] == "sales.csv" and body["analysis"]["result"]["text"] == "North"
    sid = body["session_id"]
    assert [r["title"] for r in client.get("/chat/sessions").json()] == ["Which region earned most?"]
    saved = client.get(f"/sessions/{sid}/messages").json()
    assert saved[1]["analysis"]["code"].startswith("result =")
    # an ordinary question in between is not given to the code model
    with SessionLocal() as db:
        db.add(models.ChatMessage(session_id=sid, role="user", content="Tell me a joke"))
        db.add(models.ChatMessage(session_id=sid, role="assistant", content="Why did the CSV cross the road?"))
        db.commit()
    client.post("/chat", json={"question": "And the least?", "dataset_id": dataset["id"], "session_id": sid})
    assert [t["question"] for t in dataset["histories"][1]] == ["Which region earned most?"]


def test_pinned_spreadsheet_streams_and_checks(client, dataset):
    response = client.post("/chat/stream", json={"question": "Which region earned most?", "dataset_id": dataset["id"]})
    events = [line.split(":", 1)[1].strip() for line in response.text.splitlines() if line.startswith("event:")]
    assert response.status_code == 200 and events == ["meta", "token", "done"]
    assert '"filename": "sales.csv"' in response.text
    assert client.post("/chat", json={"question": "Total?", "dataset_id": 999}).status_code == 404
    assert client.post("/chat/stream", json={"question": "Total?", "dataset_id": 999}).status_code == 404
    assert client.post("/chat", json={"question": "Total?", "dataset_id": dataset["id"], "regenerate": True}).status_code == 422


def test_spreadsheet_chat_checks(client, dataset):
    assert client.post("/chat/data", json={"dataset_id": 999, "question": "Total?"}).status_code == 404
    sid = client.post("/chat/data", json={"dataset_id": dataset["id"], "question": "Total revenue?"}).json()["session_id"]
    with SessionLocal() as db:
        other = models.Dataset(filename="b.csv", object_key="b.csv", rows=1, schema_json="{}")
        db.add(other)
        db.commit()
        other_id = other.id
    assert client.post("/chat/data", json={"dataset_id": other_id, "question": "Total?", "session_id": sid}).status_code == 404


def test_deleting_a_spreadsheet_deletes_its_chats(client, dataset, monkeypatch, tmp_path):
    monkeypatch.setattr(datasets, "DATASET_DIR", str(tmp_path))
    sid = client.post("/chat/data", json={"dataset_id": dataset["id"], "question": "Total revenue?"}).json()["session_id"]
    assert client.delete(f"/datasets/{dataset['id']}").status_code == 204
    assert client.get(f"/sessions/{sid}/messages").status_code == 404
