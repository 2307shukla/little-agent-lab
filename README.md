# 🧪 Little Agent Lab

An open-source playground for local AI document workflows.

Little Agent Lab uploads PDFs, creates a local summary, indexes page-level text chunks for semantic search, and answers questions with page citations. The Next.js frontend, API, PostgreSQL, and Qdrant run in Docker. PDFs are stored in the project’s local `data/uploads` folder. Ollama runs on the host machine.

## Requirements

- Docker Desktop with Compose
- Ollama installed locally and enough memory for the selected model

This uses local tools without paid API subscriptions. Compute, disk, and electricity are still required. Local data privacy depends on your machine, network, Docker configuration, and model endpoint settings. Do not expose the development ports to an untrusted network.

## One-flow local setup

From PowerShell, in this project folder, run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\start.ps1
```

The script starts Ollama if needed, pulls the two required local models if missing, builds and starts the full Docker stack, then opens the app at <http://localhost:3000>. The model downloads require an internet connection the first time. Processing and inference afterward run locally.

In the app, choose a PDF and upload it. Wait for its summary and indexing to finish, then ask a question in the document panel and inspect the cited page excerpts. For API access, open <http://localhost:8000/docs>.

To stop the local services, run `docker compose down` from the project folder. Your saved PDF files and database volume remain on disk.

## Check answer quality locally

Copy `evaluation/questions.example.json` to `evaluation/questions.json`, then edit the expected pages and phrases to match one of your PDFs. With the app running, use the document ID shown in the dashboard:

```powershell
Copy-Item evaluation\questions.example.json evaluation\questions.json
python scripts\evaluate_qa.py --document-id 1
```

The script calls only your local API and writes a report to `evaluation/report.json`. It reports whether expected pages were cited and which expected phrases appeared in answers. These are simple regression checks, not a substitute for reviewing whether answers are correct. The question set and generated report are ignored by Git so document-specific evaluation data stays local.

The API and worker run inside Docker, which avoids host Python package restrictions. Tesseract OCR runs locally inside those containers. Redis carries background jobs; PostgreSQL stores document state; Qdrant stores vectors. Both API and worker connect to Ollama at `host.docker.internal:11434`. If processing cannot reach Ollama, the Ollama server must be configured to listen on an address reachable from Docker Desktop.

## How a question is answered

1. **Plan:** for follow-ups, a fast Ollama call rewrites the question into a standalone search query using the chat history (rewrites that add new facts or numbers are rejected). Questions about the workspace itself ("how many documents have I uploaded?") call the `get_document_list` tool instead.
2. **Retrieve (hybrid, multi-query):** the original question and the rewrite each run through Qdrant vector search and BM25 keyword search over page chunks stored in Postgres. All rankings are merged with reciprocal rank fusion, so exact identifiers (invoice numbers, dates) and paraphrases both match.
3. **Answer (streamed):** Ollama gets a strict system prompt, the last 6 chat messages and the top excerpts. It writes its reasoning in `<thought>` and the reply in `<answer>`. The API streams both as Server-Sent Events from `POST /documents/{id}/ask/stream`, and the UI shows reasoning in a collapsible section.
4. **Cite:** every answer lists its sources as page badges. Clicking one opens the PDF at that page (`GET /documents/{id}/file#page=N`).

Chats are saved per document (`GET /documents/{id}/sessions`, `GET /sessions/{id}/messages`). `POST /documents/{id}/ask` returns the same answer as one JSON response (used by `scripts/evaluate_qa.py`).

Settings (environment variables): `OLLAMA_FAST_MODEL` (planner model, defaults to `OLLAMA_MODEL`), `QUERY_REWRITE`, `ENABLE_TOOLS`, `SHOW_REASONING` (all default `true`), `HISTORY_MESSAGES` (6) and `RETRIEVAL_TOP_K` (5). Answer quality is limited by the model: `llama3.2:3b` is fast but can misread documents; a larger local model such as `llama3.1:8b` reads them more reliably.

## Run the tests

The unit tests use SQLite and stub out Ollama and Qdrant, so the stack does not need to be running. Run them inside the API image, which already has every dependency:

```powershell
docker compose build api
docker run --rm -v "${PWD}:/src" -w /src --entrypoint sh little-agent-lab-api -c "pip install -q pytest httpx && python -m pytest -q tests"
```

## Notes

- All published ports (3000, 8000, 5432, 6333, 6379) are bound to `127.0.0.1`, so they are not reachable from other machines on your network.
- If the worker stops mid-job, the document stays in `processing`. After `STALE_PROCESSING_MINUTES` (default 15) the dashboard's retry is allowed again.
- `NEXT_PUBLIC_API_BASE_URL` is baked into the frontend at build time. Change it under `frontend.build.args` in `docker-compose.yml` and rebuild.

## Current scope

- [x] Local PostgreSQL Compose configuration and filesystem PDF storage
- [x] PDF upload API with size and basic type checks
- [x] Text extraction and Ollama summarization endpoint
- [x] Retrieve saved document status and summary
- [x] List recent documents and reopen saved summaries
- [x] Redis-backed background worker for PDF processing
- [x] Retry failed document processing from the dashboard
- [x] Local Tesseract OCR for scanned and mixed-content PDFs
- [x] Next.js upload and summary interface
- [x] Qdrant retrieval and page-level citations
- [x] Local Q&A evaluation script for citation coverage and expected phrases

The API creates its Qdrant collection and PostgreSQL tables on startup for this starter. Add Alembic migrations before evolving the schema. Older completed documents are indexed automatically the first time you ask a question about them.

PDF uploads are kept in `data/uploads/`, which is ignored by Git. Back up that folder along with your database if you need to preserve uploaded documents.
