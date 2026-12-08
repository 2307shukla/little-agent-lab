"""Storage and shared services for the enterprise platform.

Every platform resource is a PlatformItem row (kind + name + JSON data), so new resource types need
no migration. This module also holds the live event bus (realtime collaboration and streaming),
notifications, the audit log, feature flags, secrets references and event-driven automation.
"""

import hashlib
import hmac
import json
import os
import queue
import threading
import time
from datetime import datetime, timezone

import requests
from sqlalchemy.orm import Session

from . import models
from .database import SessionLocal

MAX_AUDIT = 5000
MAX_NOTIFICATIONS = 500

DEFAULT_FLAGS = {
    "semantic_cache": (True, "Reuse answers to near-identical prompts (saves tokens)."),
    "llm_routing": (True, "Route model calls by the routing rules, with provider fallback."),
    "long_term_memory": (True, "Agents recall their saved memories and save new ones."),
    "audit_logging": (True, "Record every change (POST/PUT/PATCH/DELETE) in the audit log."),
    "notifications": (True, "Create notifications for finished, failed and waiting runs."),
    "event_automation": (True, "Run event rules (on run finished, failed, ...)."),
    "outgoing_webhooks": (True, "Deliver events to registered webhooks."),
    "auto_doc_sync": (True, "Re-crawl knowledge bases on their sync interval."),
}


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# --- items -----------------------------------------------------------------------------------

def data_of(item: models.PlatformItem) -> dict:
    try:
        value = json.loads(item.data_json or "{}")
    except ValueError:
        value = {}
    return value if isinstance(value, dict) else {}


def view(item: models.PlatformItem) -> dict:
    return {"id": item.id, "kind": item.kind, "name": item.name, "workspace": item.workspace,
            "data": data_of(item), "created_by": item.created_by, "created_at": iso(item.created_at),
            "updated_at": iso(item.updated_at)}


def items(db: Session, kind: str, workspace: str | None = None, name: str | None = None,
          limit: int = 500, newest_first: bool = False) -> list[models.PlatformItem]:
    query = db.query(models.PlatformItem).filter(models.PlatformItem.kind == kind)
    if workspace:
        query = query.filter(models.PlatformItem.workspace == workspace)
    if name is not None:
        query = query.filter(models.PlatformItem.name == name)
    order = models.PlatformItem.id.desc() if newest_first else models.PlatformItem.id
    return query.order_by(order).limit(limit).all()


def one(db: Session, kind: str, name: str) -> models.PlatformItem | None:
    return db.query(models.PlatformItem).filter(models.PlatformItem.kind == kind,
                                                models.PlatformItem.name == name).first()


def get(db: Session, kind: str, item_id: int) -> models.PlatformItem | None:
    item = db.get(models.PlatformItem, item_id)
    return item if item is not None and item.kind == kind else None


def create(db: Session, kind: str, name: str, data: dict, by: str = "owner",
           workspace: str = "default", commit: bool = True) -> models.PlatformItem:
    item = models.PlatformItem(kind=kind, name=name[:200], workspace=workspace or "default",
                               data_json=json.dumps(data, default=str), created_by=by[:80],
                               created_at=now(), updated_at=now())
    db.add(item)
    if commit:
        db.commit()
        db.refresh(item)
    return item


def update(db: Session, item: models.PlatformItem, data: dict, name: str | None = None,
           commit: bool = True) -> models.PlatformItem:
    item.data_json = json.dumps(data, default=str)
    if name is not None:
        item.name = name[:200]
    item.updated_at = now()
    if commit:
        db.commit()
    return item


def upsert(db: Session, kind: str, name: str, data: dict, by: str = "owner") -> models.PlatformItem:
    item = one(db, kind, name)
    if item is None:
        return create(db, kind, name, data, by)
    return update(db, item, data)


def prune(db: Session, kind: str, keep: int) -> None:
    ids = [i for (i,) in db.query(models.PlatformItem.id).filter(models.PlatformItem.kind == kind)
           .order_by(models.PlatformItem.id.desc()).offset(keep).limit(1000).all()]
    if ids:
        db.query(models.PlatformItem).filter(models.PlatformItem.id.in_(ids)).delete(synchronize_session=False)
        db.commit()


# --- feature flags ---------------------------------------------------------------------------

_flag_cache: dict = {"at": 0.0, "values": {}}


def flags(db: Session | None = None) -> dict[str, dict]:
    own = db is None
    db = db or SessionLocal()
    try:
        stored = {i.name: data_of(i) for i in items(db, "flag")}
    finally:
        if own:
            db.close()
    out = {}
    for key, (default, description) in DEFAULT_FLAGS.items():
        out[key] = {"enabled": bool(stored.get(key, {}).get("enabled", default)), "description": description,
                    "builtin": True}
    for key, value in stored.items():
        if key not in out:
            out[key] = {"enabled": bool(value.get("enabled")), "description": value.get("description", ""),
                        "builtin": False}
    return out


def enabled(key: str) -> bool:
    """Cached for 5 s so hot paths (every model call) do not query the database each time."""
    if time.monotonic() - _flag_cache["at"] > 5:
        try:
            _flag_cache["values"] = {k: v["enabled"] for k, v in flags().items()}
        except Exception:
            _flag_cache["values"] = {k: d for k, (d, _) in DEFAULT_FLAGS.items()}
        _flag_cache["at"] = time.monotonic()
    return _flag_cache["values"].get(key, DEFAULT_FLAGS.get(key, (False, ""))[0])


def reset_flag_cache() -> None:
    _flag_cache["at"] = 0.0


# --- live event bus (realtime collaboration, notification center, streaming) -------------------

_subscribers: list[queue.Queue] = []
_presence: dict[str, dict] = {}
_lock = threading.Lock()


def subscribe() -> queue.Queue:
    q: queue.Queue = queue.Queue(maxsize=200)
    with _lock:
        _subscribers.append(q)
    return q


def unsubscribe(q: queue.Queue) -> None:
    with _lock:
        if q in _subscribers:
            _subscribers.remove(q)


def publish(event: str, data: dict) -> None:
    message = {"event": event, "data": data, "at": now().isoformat()}
    with _lock:
        targets = list(_subscribers)
    for q in targets:
        try:
            q.put_nowait(message)
        except queue.Full:
            pass


def touch_presence(client: str, user: str, page: str) -> list[dict]:
    with _lock:
        _presence[client] = {"user": user[:60], "page": page[:80], "seen": time.time()}
        for key in [k for k, v in _presence.items() if time.time() - v["seen"] > 60]:
            _presence.pop(key, None)
        return [{"client": k[:8], **v} for k, v in _presence.items()]


# --- notifications, audit ----------------------------------------------------------------------

def notify(db: Session, title: str, body: str = "", level: str = "info", link: str = "") -> None:
    if not enabled("notifications"):
        return
    create(db, "notification", title[:200], {"body": body[:1000], "level": level, "link": link, "read": False})
    prune(db, "notification", MAX_NOTIFICATIONS)
    publish("notification", {"title": title, "level": level})


def audit(actor: str, action: str, target: str, status: int, detail: str = "") -> None:
    if not enabled("audit_logging"):
        return
    db = SessionLocal()
    try:
        create(db, "audit", action[:200], {"actor": actor, "target": target[:300], "status": status,
                                           "detail": detail[:500]})
        if db.query(models.PlatformItem.id).filter(models.PlatformItem.kind == "audit").count() > MAX_AUDIT + 200:
            prune(db, "audit", MAX_AUDIT)
    except Exception as exc:  # auditing runs in the background; never break the request
        print(f"Audit write failed: {type(exc).__name__}")
    finally:
        db.close()


# --- secrets: references to environment variables, never stored values -------------------------

def secret(env_name: str | None) -> str:
    """Connectors name the environment variable that holds a secret; the value is read at use time."""
    if not env_name:
        return ""
    if not all(c.isalnum() or c == "_" for c in env_name):
        return ""
    return os.getenv(env_name, "")


def mask(value: str) -> str:
    return "" if not value else (value[:3] + "…" + value[-2:] if len(value) > 8 else "•" * len(value))


# --- events: automation rules and outgoing webhooks ---------------------------------------------

def emit_event(event: str, payload: dict) -> None:
    """Fan an event out to the live bus, matching automation rules and outgoing webhooks (background)."""
    publish(event, payload)
    threading.Thread(target=_dispatch, args=(event, payload), daemon=True).start()


def _dispatch(event: str, payload: dict) -> None:
    db = SessionLocal()
    try:
        if enabled("outgoing_webhooks"):
            for hook in items(db, "webhook"):
                data = data_of(hook)
                if data.get("enabled", True) and (event in data.get("events", []) or "*" in data.get("events", [])):
                    deliver(db, hook, event, payload)
        if enabled("event_automation"):
            for rule in items(db, "event_rule"):
                data = data_of(rule)
                if data.get("enabled", True) and data.get("event") == event and _matches(data, payload):
                    _run_rule(db, rule, data, event, payload)
    except Exception as exc:  # background: record and carry on
        print(f"Event dispatch failed for {event}: {type(exc).__name__}: {exc}")
    finally:
        db.close()


def _matches(rule: dict, payload: dict) -> bool:
    want = rule.get("filter") or {}
    return all(str(payload.get(k)) == str(v) for k, v in want.items())


def _run_rule(db: Session, rule, data: dict, event: str, payload: dict) -> None:
    action = data.get("action")
    result = ""
    if action == "notify":
        notify(db, data.get("title") or f"{event}", json.dumps(payload)[:500], "info")
        result = "notified"
    elif action == "run_workflow" and data.get("workflow_id"):
        from . import agents as agents_api
        workflow = db.get(models.Workflow, int(data["workflow_id"]))
        if workflow is not None:
            text = (data.get("input") or "{payload}").replace("{payload}", json.dumps(payload)[:2000])
            run = agents_api.start_workflow(db, workflow, text, f"rule:{rule.name}"[:80])
            result = f"run {run.id} {run.status}"
    elif action == "run_agent" and data.get("agent_id"):
        from . import agent_engine as engine
        agent = db.get(models.Agent, int(data["agent_id"]))
        if agent is not None:
            text = (data.get("input") or "{payload}").replace("{payload}", json.dumps(payload)[:2000])
            step = engine.run_agent(engine.spec_of(agent), text, db)
            result = step["output"][:300]
    data["last_fired"] = now().isoformat()
    data["fired"] = int(data.get("fired", 0)) + 1
    data["last_result"] = result
    update(db, rule, data)


def sign(secret_value: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret_value.encode(), body, hashlib.sha256).hexdigest()


def deliver(db: Session, hook, event: str, payload: dict) -> dict:
    data = data_of(hook)
    body = json.dumps({"event": event, "data": payload, "sent_at": now().isoformat()}, default=str).encode()
    headers = {"Content-Type": "application/json", "X-LAL-Event": event}
    key = secret(data.get("secret_env"))
    if key:
        headers["X-LAL-Signature"] = sign(key, body)
    from .webpage import PageError, check_url
    try:
        check_url(data.get("url", ""))
        response = requests.post(data["url"], data=body, headers=headers, timeout=(5, 10))
        outcome = {"event": event, "status": response.status_code, "at": now().isoformat()}
    except (PageError, requests.RequestException, KeyError) as exc:
        outcome = {"event": event, "status": 0, "error": str(exc)[:200], "at": now().isoformat()}
    log = (data.get("deliveries") or [])[-19:] + [outcome]
    data["deliveries"] = log
    update(db, hook, data)
    return outcome
