"""Telegram bot: use Little Agent Lab from your phone.

Two ways to receive messages, same handling:
- Polling (this PC):  docker compose --profile telegram up -d   runs `python -m app.telegram`,
  which asks Telegram for new messages and talks to the API at LAB_API_URL. Works while the PC is on.
- Webhook (a server with a public https address): set TELEGRAM_WEBHOOK_SECRET and PUBLIC_URL,
  then POST /integrations/telegram/register; Telegram then calls /integrations/telegram/webhook.

Only chat ids in TELEGRAM_ALLOWED_CHAT_IDS may use it; anyone else is told their own id and
nothing more. Text, photos and voice notes (transcribed by the local Whisper service when voice
is on) go to Just chat; each Telegram chat keeps one Lab chat until /new.

Commands: /new (fresh chat), /code (Code mode on/off), /web (web search on/off), /help.
"""

import base64
import json
import os
import threading
import time

import requests

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED = {x.strip() for x in os.getenv("TELEGRAM_ALLOWED_CHAT_IDS", "").split(",") if x.strip()}
WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")
LAB_API_URL = os.getenv("LAB_API_URL", "http://localhost:8000").rstrip("/")
STATE_FILE = os.getenv("TELEGRAM_STATE_FILE", os.path.join(os.getenv("STORAGE_DIR", "data"), "telegram-state.json"))
MAX_REPLY = 4000             # Telegram's limit is 4096 characters per message
MAX_FILE_BYTES = 8 * 1024 * 1024

HELP = ("Little Agent Lab 🤖 — ask me anything. I run on your own computer.\n\n"
        "• Send text, a photo, or a voice note\n"
        "• Paste a link and ask about the page\n"
        "• /sheet add a, b, c — add a row to your Google Sheet; /sheet <question> — ask about it\n"
        "• /code — Code mode on/off\n"
        "• /web — web search on/off\n"
        "• /new — start a fresh chat\n"
        "• remember that … — saves a fact for every chat")

_lock = threading.Lock()


def enabled() -> bool:
    return bool(TOKEN)


def status() -> dict:
    return {"enabled": enabled(), "allowed_chats": len(ALLOWED), "webhook": bool(WEBHOOK_SECRET and PUBLIC_URL)}


# --- State: which Lab chat each Telegram chat continues, and its switches ----------------

def load_state() -> dict:
    try:
        with open(STATE_FILE, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_FILE) or ".", exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(tmp, STATE_FILE)


def chat_state(state: dict, chat_id: str) -> dict:
    return state.setdefault("chats", {}).setdefault(chat_id, {"session_id": None, "code": False, "web": False})


# --- Telegram API -----------------------------------------------------------------------

def api(method: str, http_timeout: float = 30, **params):
    response = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", json=params, timeout=http_timeout)
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram {method}: {data.get('description', response.status_code)}")
    return data.get("result")


def split_reply(text: str) -> list[str]:
    text = text.strip() or "(empty answer)"
    parts = []
    while len(text) > MAX_REPLY:
        cut = text.rfind("\n", 0, MAX_REPLY)
        cut = cut if cut > MAX_REPLY // 2 else MAX_REPLY
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    parts.append(text)
    return parts


def send(chat_id, text: str) -> None:
    for part in split_reply(text):
        api("sendMessage", chat_id=chat_id, text=part, disable_web_page_preview=True)


def download_file(file_id: str) -> bytes:
    info = api("getFile", file_id=file_id)
    if (info.get("file_size") or 0) > MAX_FILE_BYTES:
        raise ValueError("That file is larger than 8 MB.")
    response = requests.get(f"https://api.telegram.org/file/bot{TOKEN}/{info['file_path']}", timeout=60)
    response.raise_for_status()
    return response.content


# --- Talking to Little Agent Lab -----------------------------------------------------------

def lab_error(response) -> str:
    try:
        return str(response.json().get("detail") or response.status_code)
    except ValueError:
        return str(response.status_code)


def transcribe(audio: bytes) -> str:
    response = requests.post(f"{LAB_API_URL}/voice/transcribe", timeout=300,
                             files={"audio": ("voice.ogg", audio, "audio/ogg")})
    if response.status_code != 200:
        raise ValueError(f"Voice notes need voice turned on (start.ps1 -Voice). {lab_error(response)}")
    return response.json().get("text", "").strip()


def ask(chat: dict, question: str, images: list[str] | None = None) -> str:
    body = {"question": question, "session_id": chat.get("session_id"), "images": images or [],
            "code": bool(chat.get("code")), "web": bool(chat.get("web"))}
    response = requests.post(f"{LAB_API_URL}/chat", json=body, timeout=600)
    if response.status_code == 404 and chat.get("session_id"):
        chat["session_id"] = None            # the chat was deleted in the app: start a new one
        return ask(chat, question, images)
    if response.status_code != 200:
        return f"⚠️ {lab_error(response)}"
    data = response.json()
    chat["session_id"] = data.get("session_id")
    answer = data.get("answer", "")
    links = [s for s in data.get("sources") or [] if s.get("url")]
    if links:
        answer += "\n\n" + "\n".join(f"[Web {s.get('web_index')}] {s['url']}" for s in links)
    if data.get("memory_saved"):
        answer += f"\n\n🧠 Remembered: {data['memory_saved']}"
    return answer


def handle_update(update: dict) -> None:
    """Answer one Telegram update. Never raises: problems are replied or logged."""
    message = update.get("message") or update.get("edited_message")
    if not message or "chat" not in message:
        return
    chat_id = str(message["chat"]["id"])
    try:
        if chat_id not in ALLOWED:
            print(f"Message from chat id {chat_id}, which is not in TELEGRAM_ALLOWED_CHAT_IDS")
            send(chat_id, f"Your chat id is {chat_id}. Add it to TELEGRAM_ALLOWED_CHAT_IDS in Little Agent Lab's "
                          ".env to use this bot.")
            return
        with _lock:
            state = load_state()
            chat = dict(chat_state(state, chat_id))
        text = (message.get("text") or message.get("caption") or "").strip()
        command = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""
        reply = None
        if command in ("/start", "/help"):
            reply = HELP
        elif command == "/new":
            chat["session_id"] = None
            reply = "🆕 New chat started."
        elif command == "/code":
            chat["code"] = not chat.get("code")
            reply = "💻 Code mode on." if chat["code"] else "💬 Code mode off."
        elif command == "/web":
            chat["web"] = not chat.get("web")
            reply = "🌐 Web search on." if chat["web"] else "Web search off."
        else:
            images = []
            if message.get("photo"):
                images = [base64.b64encode(download_file(message["photo"][-1]["file_id"])).decode()]
            voice_note = message.get("voice") or message.get("audio")
            if voice_note:
                api("sendChatAction", chat_id=chat_id, action="typing")
                heard = transcribe(download_file(voice_note["file_id"]))
                if not heard:
                    reply = "I couldn't hear anything in that voice note."
                else:
                    send(chat_id, f"🎙️ “{heard}”")
                    text = heard
            if reply is None:
                if not text and not images:
                    reply = "Send text, a photo or a voice note. /help shows what I can do."
                else:
                    api("sendChatAction", chat_id=chat_id, action="typing")
                    reply = ask(chat, text, images)
        with _lock:
            state = load_state()
            chat_state(state, chat_id).update(chat)
            save_state(state)
        send(chat_id, reply)
    except Exception as exc:  # noqa: BLE001 - keep the bot alive; tell the user something went wrong
        print(f"Telegram update failed: {type(exc).__name__}: {exc}")
        try:
            send(chat_id, f"⚠️ {exc}" if isinstance(exc, ValueError) else "⚠️ Something went wrong; try again.")
        except Exception:  # noqa: BLE001
            pass


def poll_forever() -> None:
    if not enabled():
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env first.")
    if not ALLOWED:
        print("TELEGRAM_ALLOWED_CHAT_IDS is empty: the bot only tells people their chat id.")
    api("deleteWebhook")      # polling and a webhook can't both be on
    state = load_state()
    offset = state.get("offset", 0)
    print("Telegram bot is polling for messages.")
    while True:
        try:
            updates = api("getUpdates", http_timeout=60, offset=offset, allowed_updates=["message"], timeout=50)
        except Exception as exc:  # noqa: BLE001 - network blips: wait and retry
            print(f"getUpdates failed: {exc}")
            time.sleep(5)
            continue
        for update in updates or []:
            offset = update["update_id"] + 1
            with _lock:
                state = load_state()
                state["offset"] = offset
                save_state(state)
            handle_update(update)


def register_webhook() -> dict:
    if not (enabled() and WEBHOOK_SECRET and PUBLIC_URL.startswith("https://")):
        raise ValueError("Set TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET and an https PUBLIC_URL first.")
    url = f"{PUBLIC_URL}/integrations/telegram/webhook"
    api("setWebhook", url=url, secret_token=WEBHOOK_SECRET, allowed_updates=["message"])
    return {"webhook": url}


if __name__ == "__main__":
    poll_forever()
