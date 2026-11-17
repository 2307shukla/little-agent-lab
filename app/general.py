"""General chat: talk to the local model directly, without documents.

Like a regular chat assistant (explanations, writing, code), still running only on this
machine. It keeps more conversation than document chat, because here the conversation is
the only context.
"""

import os
from datetime import date

from .assistant import OLLAMA_MODEL

GENERAL_HISTORY_MESSAGES = int(os.getenv("GENERAL_HISTORY_MESSAGES", "12"))
GENERAL_HISTORY_CHARS = int(os.getenv("GENERAL_HISTORY_CHARS", "2000"))
GENERAL_TEMPERATURE = float(os.getenv("GENERAL_TEMPERATURE", "0.5"))
GENERAL_MAX_QUESTION = 4000


def system_prompt(today: date | None = None) -> str:
    today = today or date.today()
    return (
        "You are Little Agent Lab's assistant, a helpful AI model running privately on the user's own computer "
        f"({OLLAMA_MODEL}). Answer clearly and directly. Use Markdown when it helps: short lists, tables, and "
        "fenced code blocks with a language for code. Keep answers as short as the question allows. "
        "If you are not sure or the answer may be out of date, say so instead of guessing. "
        "In this mode you cannot see the user's documents and have no internet access; for questions about "
        "their files, suggest the document chat. "
        f"Today's date is {today.isoformat()}."
    )


def clip(text: str) -> str:
    if len(text) <= GENERAL_HISTORY_CHARS:
        return text
    return text[:GENERAL_HISTORY_CHARS].rsplit(" ", 1)[0] + " …"


def build_messages(question: str, history: list[tuple[str, str]]) -> list[dict]:
    recent = history[-GENERAL_HISTORY_MESSAGES:]
    return [{"role": "system", "content": system_prompt()},
            *({"role": role, "content": clip(content)} for role, content in recent),
            {"role": "user", "content": question}]
