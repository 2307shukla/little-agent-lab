"""Memory across chats: recall relevant exchanges from the user's earlier Just chats.

Each new question is matched (BM25 keyword search, the same as document search) against the
question-and-answer pairs of other Just chats. Up to two strong matches are added to the prompt
as "from an earlier chat". It reads the chat history in the database, so a deleted chat is
forgotten at once, and nothing is copied anywhere else. Turn it off in Settings (setting
"past_chats" = "off").
"""

from sqlalchemy.orm import Session

from . import models
from .retrieval import STOPWORDS, bm25_rank, tokenize

SETTING_KEY = "past_chats"
SCAN_MESSAGES = 800          # the most recent messages from other chats that are searched
MIN_SCORE = 3.0              # BM25 score a match needs
MIN_SHARED_TERMS = 2         # and at least this many distinct question words in common
MAX_RECALLED = 2
PAIR_CHARS = 700


def enabled(db: Session) -> bool:
    row = db.get(models.AppSetting, SETTING_KEY)
    return (row.value if row else "on") != "off"


def pairs(db: Session, exclude_session_id: str | None) -> list[tuple[str, str]]:
    """(chat title, "Q: ... A: ...") for recent exchanges in other Just chats."""
    query = (db.query(models.ChatMessage, models.ChatSession.title)
             .join(models.ChatSession, models.ChatSession.id == models.ChatMessage.session_id)
             .filter(models.ChatSession.mode == "general"))
    if exclude_session_id:
        query = query.filter(models.ChatMessage.session_id != exclude_session_id)
    rows = query.order_by(models.ChatMessage.id.desc()).limit(SCAN_MESSAGES).all()
    rows.reverse()
    out, last_user = [], {}
    for message, title in rows:
        if message.role == "user":
            last_user[message.session_id] = message.content
        elif message.role == "assistant" and message.session_id in last_user:
            question = last_user.pop(message.session_id)
            text = f"Q: {question.strip()}\nA: {message.content.strip()}"
            if len(text) > PAIR_CHARS:
                text = text[:PAIR_CHARS].rsplit(" ", 1)[0] + " …"
            out.append((title, text))
    return out


def recall(db: Session, question: str, exclude_session_id: str | None) -> list[str]:
    if not enabled(db) or len(question.split()) < 2:
        return []
    candidates = pairs(db, exclude_session_id)
    if not candidates:
        return []
    terms = {t for t in tokenize(question) if t not in STOPWORDS and len(t) > 2}
    recalled = []
    for index, score in bm25_rank(question, [text for _, text in candidates]):
        if score < MIN_SCORE or len(recalled) >= MAX_RECALLED:
            break
        title, text = candidates[index]
        if len(terms & set(tokenize(text))) < MIN_SHARED_TERMS:
            continue
        recalled.append(f'(chat "{title}")\n{text}')
    return recalled
