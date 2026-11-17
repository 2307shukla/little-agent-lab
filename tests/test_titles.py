"""New Just chats get a short title from their first exchange."""

import pytest

from tests.test_api import client, fresh_db, main  # noqa: F401
from tests.test_chat import FakeOllama, use_ollama
from app import general


@pytest.fixture
def inline_titles(monkeypatch):
    class Inline:
        def __init__(self, target, args, daemon):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(main, "AUTO_TITLES", True)
    monkeypatch.setattr(main.threading, "Thread", Inline)


@pytest.mark.parametrize("raw, title", [
    ("Java Records Explained", "Java Records Explained"),
    ('Title: "Reversing a list in Python".', "Reversing a list in Python"),
    ("**Docker on WSL**\nextra line", "Docker on WSL"),
    ("", None),
    ("This is far too long to be a sensible title for any chat at all really", None),
])
def test_clean_title(raw, title):
    assert general.clean_title(raw) == title


def test_first_answer_gets_a_title_and_later_ones_dont(client, monkeypatch, inline_titles):
    # Answers stream; the title is a non-streaming call, which FakeOllama answers with planner_reply.
    fake = use_ollama(monkeypatch, FakeOllama(["Use a record."], planner_reply="Java Records Explained"))
    sid = client.post("/chat", json={"question": "how do i make an immutable class in java"}).json()["session_id"]
    assert fake.calls[1]["messages"][0]["content"] == general.TITLE_SYSTEM
    assert client.get("/chat/sessions").json()[0]["title"] == "Java Records Explained"
    client.post("/chat", json={"question": "Even with Lombok?", "session_id": sid})
    assert len(fake.calls) == 3  # no second title call
    assert client.get("/chat/sessions").json()[0]["title"] == "Java Records Explained"


def test_a_chat_renamed_meanwhile_keeps_its_name(client, monkeypatch, inline_titles):
    real_title_chat, queued = main.title_chat, []
    monkeypatch.setattr(main, "title_chat", lambda *args: queued.append(args))
    fake = use_ollama(monkeypatch, FakeOllama(["ok"], planner_reply="Some Generated Title"))
    with client.stream("POST", "/chat/stream", json={"question": "First question here"}) as r:
        r.read()
    assert len(queued) == 1  # the streaming endpoint schedules a title too
    sid = queued[0][0]
    client.patch(f"/sessions/{sid}", json={"title": "My own name"})
    real_title_chat(*queued[0])  # the background job finishes after the rename
    assert client.get("/chat/sessions").json()[0]["title"] == "My own name" and len(fake.calls) == 2


def test_title_failure_is_silent(client, monkeypatch, inline_titles):
    fake = use_ollama(monkeypatch, FakeOllama(["Answer"], planner_reply=""))
    client.post("/chat", json={"question": "Something to ask"})
    assert client.get("/chat/sessions").json()[0]["title"] == "Something to ask" and len(fake.calls) == 2
