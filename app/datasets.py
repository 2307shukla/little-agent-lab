"""Data analysis over CSV and Excel files.

The model never computes numbers itself. For each question it writes pandas code, the code
runs in the isolated sandbox service (no network, read-only filesystem, resource limits,
code checks), and the model then explains the computed result in plain language. If the
code fails, the error goes back to the model once so it can fix its own mistake.

Uploaded spreadsheets are parsed only inside the sandbox, never by the API process.
"""

import hashlib
import json
import os
import re
import uuid

import requests
from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import models, safety, tracing
from .assistant import OLLAMA_MODEL, AssistantError, ollama_chat
from .database import SessionLocal

router = APIRouter()

DATASET_DIR = os.path.abspath(os.getenv("DATASET_DIR", "data/datasets"))
SANDBOX_URL = os.getenv("SANDBOX_URL", "").rstrip("/")
MAX_DATASET_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
MAX_ATTEMPTS = 2
HISTORY_TURNS = 3  # earlier questions in a spreadsheet chat given to the model for follow-ups
MAX_CODE_CHARS = 4000
EXTENSIONS = {".csv": ".csv", ".tsv": ".csv", ".txt": ".csv", ".xlsx": ".xlsx", ".xlsm": ".xlsx"}

CODE_SYSTEM = """You write Python pandas code that answers a question about a table.
A pandas DataFrame named df is already loaded. pd (pandas) and np (numpy) are available.
Rules:
- Assign the final answer to a variable named result (a number, string, list, Series or DataFrame).
- result must answer the Question itself: if it asks for a total, result is that number, not a name.
- Earlier turns only explain words like "that" or "it"; compute every value again from df.
- No import statements, no file or network access, no eval/query/format, no attributes starting with _.
- Use the exact column names given. Keep it short.
Reply with only the code in one ```python block."""

EXPLAIN_SYSTEM = """You explain the result of a data analysis to a busy reader in one to three sentences.
Use only the computed result shown; never invent or recompute numbers. Mention units or
column names when helpful. If the result is a table, summarise its key rows.
If the result does not contain what the question asks for, say what it shows and that the
question could not be answered from it."""


class DatasetQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class SandboxError(Exception):
    """The sandbox service could not be reached or failed; the message is user-safe."""


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def enabled() -> bool:
    return bool(SANDBOX_URL)


def sandbox_call(action: str, payload: dict, timeout: int = 60) -> dict:
    if not enabled():
        raise SandboxError("Data analysis is not configured (SANDBOX_URL is not set).")
    try:
        response = requests.post(f"{SANDBOX_URL}/{action}", json=payload, timeout=(5, timeout))
        if response.status_code == 404:
            raise SandboxError("The data file is missing from the sandbox.")
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError) as exc:
        print(f"Sandbox call failed: {type(exc).__name__}: {exc}")
        raise SandboxError("Could not reach the analysis sandbox. Is the sandbox container running?") from exc


def dataset_json(dataset: models.Dataset) -> dict:
    schema = json.loads(dataset.schema_json)
    return {"dataset_id": dataset.id, "filename": dataset.filename, "rows": dataset.rows,
            "columns": schema.get("columns", []), "sheets": schema.get("sheets"),
            "preview": schema.get("preview"), "created_at": dataset.created_at}


def describe_columns(schema: dict) -> str:
    lines = []
    for column in schema.get("columns", []):
        examples = ", ".join(repr(v) for v in column.get("examples", []))
        lines.append(f"- {column['name']!r} ({column['dtype']}), e.g. {examples}")
    return "\n".join(lines)


def extract_code(text: str) -> str:
    match = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    code = (match.group(1) if match else text).strip()
    return code[:MAX_CODE_CHARS]


@router.get("/datasets")
def list_datasets(db: Session = Depends(get_db)):
    rows = db.query(models.Dataset).order_by(models.Dataset.created_at.desc()).limit(50).all()
    return [{"dataset_id": d.id, "filename": d.filename, "rows": d.rows, "created_at": d.created_at} for d in rows]


@router.get("/datasets/{dataset_id}")
def get_dataset(dataset_id: int, db: Session = Depends(get_db)):
    dataset = db.get(models.Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return dataset_json(dataset)


class DatasetRename(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


@router.patch("/datasets/{dataset_id}")
def rename_dataset(dataset_id: int, request: DatasetRename, db: Session = Depends(get_db)):
    dataset = db.get(models.Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    name = " ".join(request.filename.replace("\\", "/").split("/")[-1].split()).strip()
    if not name:
        raise HTTPException(status_code=422, detail="The name cannot be blank")
    dataset.filename = name[:255]
    db.commit()
    return dataset_json(dataset)


@router.delete("/datasets/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)):
    dataset = db.get(models.Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    object_key = dataset.object_key
    # Spreadsheet chats about this file go with it.
    chats = [c.id for c in db.query(models.ChatSession).filter(models.ChatSession.mode == "data").all()
             if json.loads(c.document_ids or "{}").get("dataset_id") == dataset_id]
    if chats:
        db.query(models.ChatMessage).filter(models.ChatMessage.session_id.in_(chats)).delete(synchronize_session=False)
        db.query(models.ChatSession).filter(models.ChatSession.id.in_(chats)).delete(synchronize_session=False)
    db.delete(dataset)
    db.commit()
    try:
        os.remove(os.path.join(DATASET_DIR, object_key))
    except OSError:
        pass
    return Response(status_code=204)


@router.post("/datasets", status_code=201)
async def upload_dataset(response: Response, file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = (file.filename or "data.csv").replace("\\", "/").split("/")[-1]
    extension = os.path.splitext(filename.lower())[1]
    if extension not in EXTENSIONS:
        raise HTTPException(status_code=400, detail="Upload a CSV or Excel (.xlsx) file")
    data = await file.read(MAX_DATASET_BYTES + 1)
    if len(data) > MAX_DATASET_BYTES:
        raise HTTPException(status_code=413, detail=f"File exceeds {MAX_DATASET_BYTES // (1024 * 1024)} MB limit")
    if not data:
        raise HTTPException(status_code=400, detail="The file is empty")
    if EXTENSIONS[extension] == ".xlsx" and not data.startswith(b"PK"):
        raise HTTPException(status_code=400, detail="File does not look like an Excel workbook")
    digest = hashlib.sha256(data).hexdigest()
    for same in db.query(models.Dataset).filter(models.Dataset.sha256 == digest).all():
        if os.path.isfile(os.path.join(DATASET_DIR, same.object_key)):
            # The same file again: reuse it (and its chats) instead of keeping a second copy.
            response.status_code = 200
            return {**dataset_json(same), "reused": True}
    os.makedirs(DATASET_DIR, exist_ok=True)
    object_key = f"{uuid.uuid4().hex}{EXTENSIONS[extension]}"
    path = os.path.join(DATASET_DIR, object_key)
    with open(path, "wb") as stored:
        stored.write(data)
    try:
        info = sandbox_call("inspect", {"file": object_key})
    except SandboxError as exc:
        os.remove(path)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not info.get("ok"):
        os.remove(path)
        raise HTTPException(status_code=422, detail=f"Could not read this file as a table: {info.get('error', 'unknown error')}")
    schema = {"columns": info["columns"], "sheets": info.get("sheets"), "preview": info.get("preview")}
    dataset = models.Dataset(filename=filename, object_key=object_key, rows=info["rows"], schema_json=json.dumps(schema),
                             sha256=digest)
    db.add(dataset)
    db.commit()
    return dataset_json(dataset)


def history_block(history: list[dict] | None) -> str:
    """Earlier turns of a spreadsheet chat, so "that region" or "the same for 2025" can be resolved."""
    if not history:
        return ""
    turns = "\n".join(f"Q: {turn['question']}\nCode: {turn.get('code', '')[:400]}\nResult: {turn['result'][:300]}"
                      for turn in history[-HISTORY_TURNS:])
    return ("Earlier in this chat (use it only to understand references like \"that\", \"those\" or \"the same\"; "
            "when the question builds on an earlier result, start from that code):\n"
            f"{turns}\n\n")


def generate_code(question: str, dataset: models.Dataset, schema: dict, previous: list[dict], parent,
                  history: list[dict] | None = None) -> str:
    content = (f"Table {dataset.filename!r} has {dataset.rows} rows and these columns:\n"
               f"{describe_columns(schema)}\n\n{history_block(history)}Question: {question}")
    messages = [{"role": "system", "content": CODE_SYSTEM}, {"role": "user", "content": content}]
    for attempt in previous:  # self-repair: show the model its failed code and the error
        messages += [{"role": "assistant", "content": f"```python\n{attempt['code']}\n```"},
                     {"role": "user", "content": f"That failed with: {attempt['error']}\nFix the code. Reply with only the code."}]
    span = tracing.start("write-code", "LLM", parent, input_value=question, **{"analysis.attempt": len(previous) + 1})
    try:
        reply = ollama_chat(messages, model=OLLAMA_MODEL, stream=False, options={"temperature": 0}).json()
        code = extract_code(reply.get("message", {}).get("content", ""))
        tracing.set_llm(span, OLLAMA_MODEL, messages, code, reply)
        tracing.finish(span, output=code)
        return code
    except (AssistantError, ValueError) as exc:
        tracing.finish(span, error=exc)
        raise


def explain(question: str, code: str, result: dict, parent) -> str:
    shown = result.get("text", "")[:3000]
    if result.get("kind") == "table" and result.get("rows", 0) > 50:
        shown += f"\n(first 50 of {result['rows']} rows shown)"
    messages = [{"role": "system", "content": EXPLAIN_SYSTEM},
                {"role": "user", "content": f"Question: {question}\nCode:\n{code}\nComputed result:\n{shown}"}]
    span = tracing.start("explain", "LLM", parent, input_value=question)
    reply = ollama_chat(messages, model=OLLAMA_MODEL, stream=False, options={"temperature": 0.1}).json()
    answer = reply.get("message", {}).get("content", "").strip()
    tracing.set_llm(span, OLLAMA_MODEL, messages, answer, reply)
    tracing.finish(span, output=answer)
    return answer


class CodeRunRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20000)


@router.post("/code/run")
def run_code(request: CodeRunRequest, http_request: Request):
    """▶ Run on a Python code block in a chat answer: runs in the sandbox (no network, no files,
    CPU/memory limits, a few safe imports). Returns what it printed and `result` if it set one."""
    client_id = http_request.client.host if http_request.client else "unknown"
    wait = safety.check_rate_limit(client_id)
    if wait is not None:
        raise HTTPException(status_code=429, headers={"Retry-After": str(wait)},
                            detail=f"Too many runs. Please wait {wait} seconds and try again.")
    try:
        outcome = sandbox_call("exec", {"code": request.code})
    except SandboxError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"ok": bool(outcome.get("ok")), "stdout": outcome.get("stdout", ""),
            "result": (outcome.get("result") or {}).get("text"), "error": outcome.get("error"),
            "kind": outcome.get("kind")}


@router.post("/datasets/{dataset_id}/ask")
def ask_dataset(dataset_id: int, request: DatasetQuestion, http_request: Request, db: Session = Depends(get_db)):
    dataset = db.get(models.Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return analyse_question(dataset, request.question, http_request)


def analyse_question(dataset: models.Dataset, question: str, http_request: Request,
                     history: list[dict] | None = None) -> dict:
    """Write pandas code, run it in the sandbox (one repair attempt), explain the result.
    Used by the Data tab and by spreadsheet chats (history: earlier turns of that chat).
    Raises HTTPException on failure."""
    client_id = http_request.client.host if http_request.client else "unknown"
    wait = safety.check_rate_limit(client_id)
    if wait is not None:
        raise HTTPException(status_code=429, headers={"Retry-After": str(wait)},
                            detail=f"Too many questions. Please wait {wait} seconds and try again.")
    if safety.injection_reason(question):
        raise HTTPException(status_code=400, detail=safety.GUARDRAIL_MESSAGE)

    question = question.strip()
    schema = json.loads(dataset.schema_json)
    root = tracing.start("analyse", "CHAIN", input_value=question, **{"dataset.id": dataset.id,
                                                                      "dataset.filename": dataset.filename})
    attempts: list[dict] = []
    try:
        for _ in range(MAX_ATTEMPTS):
            code = generate_code(question, dataset, schema, attempts, root, history)
            span = tracing.start("sandbox-run", "TOOL", root, input_value=code, **{"tool.name": "pandas_sandbox"})
            outcome = sandbox_call("run", {"file": dataset.object_key, "code": code})
            tracing.finish(span, output=json.dumps(outcome)[:4000], error=None if outcome.get("ok") else outcome.get("error"))
            if outcome.get("ok"):
                answer = explain(question, code, outcome["result"], root)
                tracing.finish(root, output=answer)
                return {"dataset_id": dataset.id, "question": question, "answer": answer, "code": code,
                        "result": outcome["result"], "attempts": len(attempts) + 1,
                        "failed_attempts": attempts}
            attempts.append({"code": code, "error": outcome.get("error", "unknown error"),
                             "kind": outcome.get("kind")})
        tracing.finish(root, error=attempts[-1]["error"])
        raise HTTPException(status_code=422, detail={
            "message": "The generated analysis did not run. Try rephrasing the question with exact column names.",
            "attempts": attempts})
    except SandboxError as exc:
        tracing.finish(root, error=exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AssistantError as exc:
        tracing.finish(root, error=exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
