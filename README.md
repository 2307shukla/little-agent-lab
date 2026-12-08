# 🧪 Little Agent Lab

[![tests](https://github.com/2307shukla/little-agent-lab/actions/workflows/tests.yml/badge.svg)](https://github.com/2307shukla/little-agent-lab/actions/workflows/tests.yml)

An open-source playground for local AI document workflows.

Little Agent Lab is a private, local AI assistant for your documents and spreadsheets.

- **Upload PDFs** and get a summary and insights (key facts, people, amounts, a timeline). Text, scans (OCR) and charts (a vision model) are all read.
- **Just chat** with a local AI model, no document needed.
- **Chat with one PDF or across all of them.** Answers stream in word by word, remember the conversation, and cite the file and page.
- **Ask questions about CSV/Excel files.** The answers are computed by pandas code running in a locked-down sandbox.
- **Optional extras:** voice (speak questions, hear answers), a web search fallback, and phone access over HTTPS with a login.

- **🤖 Agents platform (new in 1.12):** build custom agents and run them alone, as a team, as a parallel swarm or in a workflow.
  - **Multi-agent orchestration:** a planner breaks the goal into steps, assigns agents, and each agent builds on the others' work.
  - **Tool calling and plugins:** document search, knowledge graph, web search, calculator and a sandboxed Python interpreter, with per-agent tool permissions.
  - **Reflection and self-correction:** every answer is reviewed and revised once if the reviewer finds problems.
  - **Human in the loop:** a plan or any workflow step can wait for approval.
  - **Workflow builder:** visual step editor, execution history, webhook triggers and scheduled agents.
  - **Autonomous research mode:** sub-questions, sources from documents and the web, a cited report.
  - **Playground and debugger, A/B prompt tests, benchmarks and a scorecard per agent.**
  - **Monitoring and analytics:** runs, success rate, tokens, estimated cost, health.
  - **Marketplace** of 8 agent templates, **versioning**, export/import, one-click deploy, a **knowledge graph** of your documents.
  - **Role-based API keys** (viewer, editor, admin) and a Python **SDK** (`sdk/little_agent_lab.py`).

See [CHANGELOG.md](CHANGELOG.md) for what's in each version (current: 1.12.0).

Everything runs on your machine: Ollama on Windows, and the rest in Docker. Nothing leaves your machine unless you turn on web search.

## Hosted demo (Render)

**Live demo:** https://little-agent-lab-web.onrender.com (no sign-in; the first visit after a quiet spell can take about a minute)

The full app runs on your machine. A smaller **hosted demo** (chat and the Agents platform) can run on
Render's free plan with a hosted model (Google Gemini) and Neon Postgres; document upload, voice and the Python
sandbox stay local-only.

1. Create a free Neon database and a free Google AI Studio API key (aistudio.google.com/apikey).
2. Make a bcrypt hash of the demo password (with the local stack running):
   `docker compose exec api python -c "import bcrypt,getpass;print(bcrypt.hashpw(getpass.getpass().encode(),bcrypt.gensalt()).decode())"`
3. In Render, **New → Blueprint**, pick this repository (it reads `render.yaml`), and fill in `DATABASE_URL`,
   `LLM_API_KEY` and `LAN_PASSWORD_HASH`. It is **one Python service** (`Dockerfile.render`): the website is built to
   static files and FastAPI serves it, with the API under `/api`.

## Enterprise platform (Platform page)

Open **🏢 Platform** in the top bar (or `/platform`). Everything is also an API under `/platform` (see `/docs`).

- **Dashboards**: enterprise overview, compliance, production readiness, agent health, observability (latency, tokens, cost per day and per agent), run tracing, error tracking, API usage, 30-day usage forecast, workflow analytics, conversation insights, scheduled jobs.
- **Agents**: workspaces, lifecycle (draft → testing → staging → production → retired; production needs a certification), ratings, cloning, read-only share links, certification test suites, background runs, live streaming, agent inbox, cross-agent messages (`message_agent` tool), long-term memory and its graph, fine-tuning (few-shot, JSONL export or a provider job), multi-agent negotiation.
- **Visual workflow builder**: drag-and-drop steps, human-approval steps, versions with restore, export to LangGraph or CrewAI; import CrewAI `agents.yaml`.
- **Tools**: custom tool builder (HTTP, template, sandboxed Python), tool marketplace, Python plugins (`PLUGINS_DIR`), connectors for REST APIs, databases (read-only), GitHub, Slack, Teams, Gmail and any MCP server. Secrets are only ever environment-variable names.
- **Knowledge**: knowledge bases built by a website crawler with auto sync, hybrid search (BM25 + fuzzy, fused), Graph RAG, knowledge graph explorer, Qdrant collection management.
- **Models**: any OpenAI-compatible provider, a routing engine with fallbacks, semantic cache, prompt versions and A/B tests, evaluation sets, experiments, leaderboard.
- **Multi-modal and autonomous modes**: image understanding, image generation, audio analysis; research, code review (diff or GitHub PR), debugging, data analysis.
- **Governance**: blocked tools, human approval for risky tools, PII redaction, prompt-injection guard, security scan, secrets view, audit log, feature flags, event rules, signed outgoing webhooks, notifications, live presence.
- **Admin**: backup and restore, disaster-recovery runbook, white-label branding, OIDC single sign-on (`SSO_ISSUER`, `SSO_CLIENT_ID`, `SSO_CLIENT_SECRET`, `SSO_ALLOWED_DOMAINS`).

Developer access:

```bash
# OpenAI-compatible: any OpenAI SDK works; model "agent:<id>" runs an agent
curl -X POST $LAL_URL/v1/chat/completions -H "Authorization: Bearer $LAL_API_KEY"   -H "Content-Type: application/json" -d '{"model":"agent:1","messages":[{"role":"user","content":"hi"}]}'
python sdk/lal_cli.py agents          # CLI (LAL_URL, LAL_API_KEY)
```

TypeScript SDK: `sdk/little-agent-lab.ts`. MCP server: `POST /platform/mcp` (your agents become MCP tools).
Kubernetes: `kubectl apply -k k8s/` (Deployment, Service, Ingress with SSE settings, autoscaler).

## Requirements

- Docker Desktop with Compose
- Ollama installed locally and enough memory for the selected model

This uses local tools without paid API subscriptions. Compute, disk, and electricity are still required. Local data privacy depends on your machine, network, Docker configuration, and model endpoint settings. Do not expose the development ports to an untrusted network.

## One-flow local setup

**Configuration (`.env`):** `start.ps1` and `backup.ps1` run `scripts\ensure-env.ps1` first. If `.env` is missing, it is created from `.env.example`. Settings that are new in `.env.example` are added to an existing `.env` without overwriting your values, and secrets (`SEARXNG_SECRET`, `BACKUP_PASSPHRASE`) are filled with strong random values. **Copy `BACKUP_PASSPHRASE` from `.env` into a password manager**, because backups cannot be decrypted without it. To do this by hand:

```powershell
Copy-Item .env.example .env        # only if .env does not exist yet
.\scripts\ensure-env.ps1           # fill secrets and add any new settings
```

`.env` is ignored by git and is never pushed.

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

## Screenshots

| Light | Dark (follows Windows, or use the ◐ button) | Phone |
|---|---|---|
| ![Little Agent Lab chat in light mode](docs/screenshots/light.png) | ![Little Agent Lab chat in dark mode](docs/screenshots/dark.png) | ![Little Agent Lab on a phone](docs/screenshots/phone.png) |

To retake them with the app running (they show the chat that opens first):

```powershell
.\scripts\screenshots.ps1
```

## How a question is answered

1. **Plan:** for follow-ups, a fast Ollama call rewrites the question into a standalone search query using the chat history (rewrites that add new facts or numbers are rejected). Questions about the workspace itself ("how many documents have I uploaded?") call the `get_document_list` tool instead.
2. **Retrieve (hybrid, multi-query):** the original question and the rewrite each run through Qdrant vector search and BM25 keyword search over page chunks stored in Postgres. All rankings are merged with reciprocal rank fusion, so exact identifiers (invoice numbers, dates) and paraphrases both match.
3. **Rerank:** the ~10 hybrid-search candidates are scored against the question by a local cross-encoder (`BAAI/bge-reranker-base` via FastEmbed/ONNX, no PyTorch), and only the top 3 reach the model. The model (about 1 GB) downloads once into the `model_cache` volume; until it is available, the hybrid-search order is used.
4. **Answer (streamed):** Ollama gets a strict system prompt, the last 6 chat messages and the top excerpts. It writes its reasoning in `<thought>` and the reply in `<answer>`. The API streams both as Server-Sent Events from `POST /documents/{id}/ask/stream`, and the UI shows reasoning in a collapsible section.
5. **Cite:** every answer lists its sources as page badges. Clicking one opens the PDF at that page (`GET /documents/{id}/file#page=N`).

Chats are saved per document (`GET /documents/{id}/sessions`, `GET /sessions/{id}/messages`). `POST /documents/{id}/ask` returns the same answer as one JSON response (used by `scripts/evaluate_qa.py`).

Settings (environment variables): `OLLAMA_MODEL` (answers, `llama3.1:8b`), `OLLAMA_FAST_MODEL` (query planner, `llama3.2:3b`), `QUERY_REWRITE`, `ENABLE_TOOLS`, `SHOW_REASONING`, `RERANKER_ENABLED` (all default `true`), `RERANKER_MODEL`, `RERANK_CANDIDATES` (10), `RERANK_TOP_K` (3), `CONTEXT_SENTENCES` (3 per passage), `HISTORY_MESSAGES` (4) and `HISTORY_CHARS` (300).

**Why the prompt is kept small:** Ollama runs on the CPU here and reads prompts at roughly 15–100 tokens per second, so prompt length sets how long you wait for the first word. After reranking, each passage is trimmed to its most relevant sentences (scored by the same cross-encoder), the system prompt is short, and long earlier answers are shortened in the chat history. This cut the answer prompt from about 680 to about 370 tokens and the average answer time on the evaluation set from 33 s to 22 s, with the same accuracy (13/14 handbook, 3/3 charts). Phoenix shows the prompt size and Ollama's reading and writing time for every answer.

## Choosing the model

Measured on this project's evaluation set (14 questions, Snapdragon X, 16 GB RAM):

| Answer model | Fully correct | Top source correct | Time to first words | Full answer (warm) |
|---|---|---|---|---|
| `llama3.2:3b` | 13/14 | 14/14 | ~2 s | ~9 s |
| `llama3.1:8b` (default) | 14/14 | 14/14 | ~4-5 s | ~11 s |

`llama3.1:8b` is the default: it reads documents more carefully (for example, it identifies an invoice's issuer from an unlabeled header) and supports tool calling, which `llama3:8b` does not. 70B models need roughly 40 GB of RAM. To switch, change `OLLAMA_MODEL` in `docker-compose.yml`, run `ollama pull <model>`, then `docker compose up -d api worker`.

## Just chat (no documents)

The app opens on **💬 Chat**, laid out like a messaging app: bubbles, answers streaming in word by word, and the message box pinned to the bottom. Press **📎** in the message box to attach PDFs (they are read, and the chat switches to them when ready) or CSV/Excel files (added for spreadsheet analysis). Uploads, insights and recent documents are on the **📄 Documents** tab (each document's ⋮ menu opens, chats about, renames or deletes it), and spreadsheets on **▦ Data**. On a phone, past chats are behind **☰ Chats**.

The chat opens on **Just chat**: ask the local model anything (explanations, writing, ideas, code) without uploading or choosing a document, like a regular chat assistant. It remembers the conversation (the last 12 messages), answers in Markdown, and accepts questions up to 4,000 characters, so you can paste code. It runs on the same model as the document chat (`OLLAMA_MODEL`) and, in this mode, can't see your documents (switch to **This document** or **All documents** for answers that cite your files) or the internet unless you tick **🌐 Search the web** (see [Web search](#web-search-fallback-optional)). These chats are saved and listed separately. API: `POST /chat` and `POST /chat/stream` with `{"question": ..., "session_id": ...}`, and `GET /chat/sessions?q=`. Settings: `GENERAL_HISTORY_MESSAGES`, `GENERAL_HISTORY_CHARS`, `GENERAL_TEMPERATURE` (default 0.5).

### Choosing the model and sending photos

The menu next to **Export** picks which installed Ollama model answers this chat (📷 marks models that can see photos); a chat remembers its model, and new chats start with the one you used last. To install another free model, run `ollama pull <name>` and reload the page. Press **📎** to attach up to 3 photos, or **📷** on a phone to take one; they are sent with your next message (you can send a photo with no text). If the chosen model can't see, the photo goes to the vision model (`VISION_MODEL`, default `qwen2.5vl:3b`) and the answer says so. Photos are shrunk to 1600 px and their metadata (such as GPS location) is removed before they are stored; deleting the chat deletes them. API: `GET /chat/models`; `POST /chat` and `/chat/stream` take `model` and `images` (base64).

### Regenerate, edit, feedback and custom instructions

- **↻ Regenerate** under the last answer asks the same question again (the old answer is replaced). **✎** next to your last question edits it; sending replaces it and everything after it.
- **👍 / 👎** under any answer is saved with the message (`PATCH /messages/{id}/feedback`).
- **⚙ Instructions** (Just chat): tell the assistant about you and how to answer, e.g. "Reply in Hindi" or "I'm a Java developer, keep it short". They are added to every Just chat (`GET/PUT /settings/instructions`, up to 1,500 characters).
- **Code** in answers is highlighted, labelled with its language and has a **Copy** button.

### Projects

A project groups related Just chats, such as "Java interview prep", and has its own instructions, which are added to every chat in it on top of your ⚙ Instructions. Pick one in the menu above the chat list (**＋** creates one, **⚙** edits or deletes it): the list then shows only its chats, and new chats start in it. **📁** on a chat moves it into or out of a project. Deleting a project keeps its chats. API: `GET/POST /projects`, `PATCH/DELETE /projects/{id}`, `PUT /sessions/{id}/project`, and `GET /chat/sessions?project_id=`.

### Running code from answers

Python code blocks in Just chat answers have **▶ Run**: the code runs in the same locked-down `sandbox` container as spreadsheet analysis (no network, no files, CPU, memory and time limits, the same code check), and what it prints appears under the block. It can import `math`, `statistics`, `json`, `re`, `datetime`, `itertools`, `collections`, `functools`, `random`, `string`, `decimal`, `fractions`, `heapq`, `bisect`, `numpy` and `pandas`, and may define classes. Every code block also has **⤓** to save it as a file (a Java class is saved under its class name). API: `POST /code/run` with `{"code": ...}`.

### Saved prompts

Type **/** at the start of the message box to list your saved prompts; keep typing to filter, use ↑↓ and Enter (or click) to insert one, Esc to cancel. **＋ Save a new prompt** in that list stores text you type often, such as "Review this code for bugs:" (end it with ":" to add your own text after it); ✎ and × edit or delete a prompt. Up to 100. API: `GET/POST /prompts`, `PATCH/DELETE /prompts/{id}`.

### Welcome screen and shortcuts

A new chat opens on suggestions (explain, write and run code, improve writing, plan; or spreadsheet questions when one is pinned). The message box grows with what you type: **Enter** sends and **Shift+Enter** starts a new line (on a phone, Enter is a new line and ➤ sends), so pasted code keeps its lines. Other shortcuts: **Ctrl+Shift+O** new chat, **Ctrl+K** search chats, **/** jump to the message box, **Esc** stop an answer or close a dialog, **?** the full list.

While you scroll back through a long chat, new text no longer pulls you down; **↓ Latest** takes you back. Each answer shows when it was written, and hovering a question shows its date and time. Answers can contain links (only `http`, `https` and `mailto` are clickable; they open in a new tab), quotes, dividers and ~~strikethrough~~. **💬 Ask** on a code block puts the code in the message box under "Explain this code:" for a follow-up.

### Spreadsheets in Just chat

Attach a CSV or Excel file with **📎** in Just chat (or press **💬** next to a spreadsheet on the **▦ Data** tab) and it is pinned above the message box. While it is pinned, every question is answered the same way as on the Data tab, by pandas code run in the sandbox, and the answer shows the chart or table and the code. Follow-ups such as "which of those months was highest?" build on the earlier code. Press **×** on the pin to go back to normal chat; ordinary questions and spreadsheet answers can be mixed in one chat. API: `POST /chat` and `/chat/stream` with `dataset_id`.

### Memory

Say **"Remember that I work as a Java developer"** (or "please remember: …", "keep in mind …") and the fact is saved; the answer shows **🧠 Remembered: …**. Saved facts are given to the model in every Just chat. Questions such as "remember when we…?" or "remember how to…" are not saved. **🧠 Memory** next to Instructions lists them, adds one, deletes one or forgets everything. Up to 100 are kept (the oldest goes first) and the newest 40 go into each chat. API: `GET/POST/DELETE /memories`, `DELETE /memories/{id}`.

### Speed

The answer model is loaded when the API starts and whenever the app is opened, and Ollama keeps it in memory for 30 minutes after each question, so answers start without the 20–70 s loading wait. That uses about 5.6 GB of RAM while loaded; change `OLLAMA_KEEP_ALIVE` in `.env` (e.g. `10m`, or `0` to free memory at once) and run `docker compose up -d api`. Each answer shows its speed, e.g. `llama3.1:8b · 6.7 tok/s · 28 s`, plus `model load N s` when it had to load first.

## Managing chats

Past chats are listed beside the conversation, newest first, with their date and message count. A new Just chat gets a short title from its first question and answer a few seconds after the answer (written by the answer model in the background; a chat you renamed keeps your name; turn it off with `AUTO_TITLES=false`). **Search chats** matches chat names and the text of every message. Hover a chat to pin it to the top (📌), rename it (✎) or delete it (×; asks first, cannot be undone). **⤓ Export** saves the open chat as a Markdown file or prints it (choose "Save as PDF" in the print dialog): the printout has the chat title and date and only the conversation. The list follows the current scope: this document's chats, or the workspace chats. API: `GET /documents/{id}/sessions?q=` and `GET /workspace/sessions?q=`, `PATCH /sessions/{id}` with `{"title": ...}`, `PUT /sessions/{id}/pin` with `{"pinned": true}` and `DELETE /sessions/{id}`.

## Chat across documents

Switch the chat panel to **All documents** (or click **Ask across all** in Recent documents) to search every processed PDF at once. You can untick files to narrow the search. A chat keeps the set of documents it started with, and workspace chats are saved separately from single-document chats. Answers cite `[file name, Page N]`, and the badges open the right PDF. Identical passages from duplicate uploads are shown once. API: `POST /ask` and `POST /ask/stream` with an optional `document_ids` list, and `GET /workspace/sessions`.

## Document insights

After a PDF is processed, the worker runs a background "deep dive" with the answer model and Ollama's structured JSON output: an executive summary, key entities (people, organizations, places, amounts, identifiers) and a timeline of dated events with page links. Every entity and date is checked against the document text and dropped if it does not appear there. Long documents are analysed section by section. Documents processed earlier get insights the first time they are opened. `GET /documents/{id}/insights` returns them; `POST` regenerates them.

## Charts and images

During processing, each page is checked for embedded images and for charts drawn with vector shapes. Each figure is rendered and described by a local vision model (`VISION_MODEL`, default `qwen2.5vl:3b`, about 3 GB): title, axes, readable values and the trend. The description is added to that page as `[Figure N on page P] …`, so chart values can be searched, reranked and cited. Small images (logos, icons) and repeated images are skipped, at most 12 figures per document are described, and a failed description never fails processing. `llama3.2-vision` does not run on Ollama for Windows ARM (unsupported `mllama` architecture), and at 11B it would not fit beside the chat model in 16 GB anyway. Set `VISION_ENABLED=false` to turn this off.

## Spreadsheet analysis (CSV / Excel)

Upload a `.csv` or `.xlsx` file in the **Ask a spreadsheet** panel and ask questions in plain language. The model never computes numbers itself:

1. It writes short pandas code for the question, given the column names, types and example values.
2. The code runs in the `sandbox` container against your file, and the computed result comes back as a value or table.
3. A second short call explains the result in one to three sentences. The code is shown with every answer.

If the code fails (for example a misspelt column), the error goes back to the model once so it can fix it. Uploading the same file again (same content, any name) reuses the existing spreadsheet and its chats instead of adding a copy.

**Charts:** when the result is a label and one number for 2–30 rows (say revenue by region or by month), it is drawn as a chart from the computed numbers: horizontal bars for categories, a line for dates, months and quarters (put in calendar order). Hover or use the arrow keys for exact values; the table is under **Show table**.

**Spreadsheet chats:** every question starts or continues a saved chat about that spreadsheet, shown as chips under the column list (**+ New chat** starts another, × deletes one). Follow-ups like "and what was that region's total?" work because the code model sees the chat's last 3 questions and results; every number is still computed again from the file. Deleting a spreadsheet deletes its chats. API: `POST /chat/data` with `{"dataset_id", "question", "session_id"}` and `GET /chat/data/sessions?dataset_id=`.

**How the sandbox is isolated** (model-written code is treated as untrusted):
- **Network:** it is only on an internal Docker network, so it cannot reach the internet, Postgres, Redis or Ollama.
- **Container lockdown:** read-only filesystem, all Linux capabilities dropped, `no-new-privileges`, non-root user, 1 GB memory, 1 CPU and 128 processes. Spreadsheets are mounted read-only, and only plain file names can be requested.
- **Per-run limits:** each run is a fresh process with 15 s of CPU, 20 s of wall time, a 768 MB memory cap and no file writes.
- **Code check before running:** no imports, no file, network, process or reflection functions (`open`, `eval`, `exec`, `getattr`…), no `_` attributes, no `.format()`, no pandas or numpy file I/O, and only pandas (`pd`), numpy (`np`) and a few safe built-ins. **▶ Run** on a chat code block uses the same check, plus a short list of standard-library imports, each given without its submodules (so `json.codecs.open` can't be reached), and classes without metaclasses or decorators.
- **File parsing:** uploaded spreadsheets are parsed only inside the sandbox, never by the API.

Sandbox tests (escape attempts, path tricks, an infinite loop and a memory bomb) run inside the sandbox image:

```powershell
docker build -t little-agent-lab-sandbox sandbox
docker run --rm -v "${PWD}/sandbox:/t" -w /t --read-only --tmpfs /tmp --entrypoint sh little-agent-lab-sandbox -c "PYTHONUSERBASE=/tmp/u pip install -q --user pytest && PYTHONUSERBASE=/tmp/u python -m pytest -q"
```

`evaluation/fixtures/sales_2026.csv` is a synthetic 72-row sales table for trying it out.

## Speed

On this kind of laptop (CPU only), answer speed depends mostly on the model size:

| Setting (`.env`) | Default | Effect |
|---|---|---|
| `OLLAMA_MODEL` | `llama3.2:3b` | 3B answers 2-3x faster than `llama3.1:8b`; 8B gives better answers |
| `OLLAMA_NUM_CTX` | `4096` | smaller context = less memory, faster prompt reading |
| `SHOW_REASONING` | `false` | `true` shows the document answer's thinking step (slower) |
| `OLLAMA_KEEP_ALIVE` | `30m` | keeps the model loaded, so answers don't wait 20-70 s to load it |
| 🌐 web search | off | each search adds a few seconds; turn it on only when you need it |

`start.ps1` also starts Ollama with flash attention and an 8-bit context cache. Run `docker compose up -d api worker` after changing `.env`.

**Much faster, still free: Groq.** Groq's free plan (no card) runs Llama models in the cloud at
hundreds of words per second. Your Just chat messages then go to Groq, so it is off by default.
1. Sign up at <https://console.groq.com> and create an API key.
2. In `.env`: `LLM_PROVIDER=openai` and `LLM_API_KEY=<your key>` (the Groq URL and models are the defaults).
3. `docker compose up -d api`. To go back to fully local: `LLM_PROVIDER=ollama`.

**Other local backends.** Any OpenAI-compatible server works the same way, e.g. LM Studio or a
llama.cpp server on this PC: `LLM_PROVIDER=openai`, `LLM_BASE_URL=http://host.docker.internal:1234/v1`,
`CLOUD_MODEL=<the model name it shows>`.

## Phone bot, Google Sheets, links and Code mode (optional)

**Read links.** Paste a link into Just chat ("summarise https://…", "what does this table say?") and
the assistant reads that page and cites it. It opens only public web pages, never addresses on this PC
or your network. Turn it off with `READ_LINKS=false` in `.env`.

**Code mode.** Click **</> Code** next to the model picker. Answers come from a coding model with a
coding prompt; Python answers have ▶ Run. For better code, install one: `ollama pull qwen2.5-coder:3b`
(about 1.9 GB). Without it, Code mode uses your chat model.

**Memory across chats.** The assistant recalls relevant answers from your earlier Just chats. Turn it
off in ⚙ Instructions.

**Google Sheets.**
1. Open your sheet → **Extensions → Apps Script**, paste `integrations/google-sheets/Code.gs`, save.
2. **Project Settings → Script properties**: add `LAB_KEY` = a random string of 16+ characters.
3. **Deploy → New deployment → Web app**, Execute as **Me**, access **Anyone**; copy the `/exec` URL.
4. In `.env`: `SHEETS_WEBAPP_URL=<that URL>` and `SHEETS_KEY=<the same LAB_KEY>`, then
   `docker compose up -d api`.
5. In Just chat: `/sheet add tea, 10, food` or `/sheet how much did I spend on food?`

**Telegram bot.**
1. In Telegram, message **@BotFather** → `/newbot`, copy the token into `.env` as `TELEGRAM_BOT_TOKEN`.
2. `docker compose --profile telegram up -d telegram`, then send your bot any message: it replies with
   your chat id. Put it in `.env` as `TELEGRAM_ALLOWED_CHAT_IDS` and run the same command again.
3. Send text, photos, links or voice notes (voice notes need `.\start.ps1 -Voice`). `/code`, `/web`,
   `/new` and `/help` work too. The bot runs while this PC is on.

## Web search fallback (optional)

When your documents don't contain the answer, the app can search the web through a local [SearXNG](https://github.com/searxng/searxng) container and answer from the results, with 🌐 badges linking to each source.

**This is the one feature that sends data outside your machine:** your question goes to public search engines. So it's opt-in twice:
1. Start the service with `docker compose --profile web up -d` (stop it with `docker compose stop searxng`).
2. Tick **🌐 Allow web search** under the question box. It only appears while the service runs, and it's off by default.

In **Just chat** the box reads **🌐 Search the web for answers**: when ticked, every question is searched and the results are given to the model with `[Web N]` citations; if the search fails, the answer says so and comes from the model alone. Short follow-ups ("and in 2025?") are searched together with the previous question.

In document chats the web is used only when the documents clearly don't answer. The signal is the reranker's best score: below `WEB_FALLBACK_MAX_SCORE` (default −6.0). On the handbook, answerable questions scored between 4.8 and −4.7 (a reworded one), and unanswerable ones between −7.0 and −8.7. Web results are treated as untrusted text, are never cached, and if the search fails the app falls back to the documents. Set `SEARXNG_SECRET` in `.env` to any long random string.

## Use it from your phone (optional)

The app normally listens only on this PC. To use it from a phone on the same Wi-Fi, an HTTPS gateway ([Caddy](https://caddyserver.com), the `gateway` service in the `phone` profile) puts a login page in front of the app and the API:

```powershell
.\scripts\enable-phone.ps1
```

The script finds the PC's Wi-Fi address, creates a password (`LAN_PASSWORD` in `.env`; only a bcrypt hash is given to the gateway), starts the gateway at `https://<PC address>:8443` and saves its root certificate to `certs\little-agent-lab-root.crt`. It never prints the password. Then:

1. Allow the port on **private** networks only, in an administrator PowerShell (the script prints this when the rule is missing):
   `New-NetFirewallRule -DisplayName "Little Agent Lab (phone)" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow -Profile Private`
2. Make sure your Wi-Fi is set to a **Private** network in Windows settings.
3. On the phone, open the address and sign in on the login page as `lab` with the password from `.env`. Keep **Stay signed in for 30 days** ticked so you aren't asked every time; your phone's password manager can save it. **Sign out of this phone** is at the bottom of the status panel (the dot in the top bar). To avoid the certificate warning, install `little-agent-lab-root.crt` on the phone (iOS: AirDrop or email it, install the profile, then enable it under Settings > General > About > Certificate Trust Settings; Android: Settings > Security > Encryption & credentials > Install a certificate > CA certificate).

**Install it as an app:** once the certificate is installed on the phone (step 3), open the address in Chrome and choose **⋮ > Add to Home screen > Install** (iPhone: Safari **Share > Add to Home Screen**). It then opens full screen with its own icon. If your PC is off or out of reach, it shows a clear message instead of a browser error. Nothing private is stored on the phone: chats and documents always come from your PC.

How the login works: the gateway asks the API (`/auth/check`) before every request; a signed, HttpOnly, Secure cookie proves you signed in. The API only stores a bcrypt hash of the password (`LAN_PASSWORD_HASH`), failed sign-ins are limited to 10 a minute, and pages without a session are sent to `/login` while API calls get 401. On this PC (`http://localhost:3000`) no login is needed.

To change the password, edit `LAN_PASSWORD` in `.env` and run the script again (this signs out every phone). Turn phone access off with `.\scripts\enable-phone.ps1 -Disable`. `-LocalOnly` starts the gateway on this PC only, for testing. Through the gateway the page calls the API at `/api` on the same address, so answers still stream and voice works (browsers allow the microphone only over HTTPS). Don't forward port 8443 on your router: the gateway is meant for your home network, not the internet.

## Voice

Voice is **optional** because the speech service holds about 1.6 GB of RAM. Start it with `.\start.ps1 -Voice` or `docker compose --profile voice up -d`, and stop it with `docker compose stop speech`. The 🎙 and 🔊 buttons appear within 30 seconds of voice becoming ready and disappear when it stops.

The 🎙 button records a question in the browser; the API forwards the audio to a local [Speaches](https://github.com/speaches-ai/speaches) container (`speech` service), where faster-whisper (`Systran/faster-whisper-small`) transcribes it. The question is sent automatically and its answer is read aloud. Any answer can be played with 🔊 Listen (Kokoro, voice `af_heart`). Citation markers are read as "(page N)". Models download once into the `speech_models` volume. Audio never leaves your machine.

## Reliability and safety

- **Rate limit:** 5 questions per minute per client (`RATE_LIMIT_PER_MINUTE`, `0` turns it off), counted in Redis. Over the limit returns HTTP 429 with `Retry-After`; `scripts/evaluate_qa.py` waits and retries.
- **Prompt-injection guardrail:** questions with common injection phrasing ("ignore previous instructions", "reveal your system prompt", "developer mode") or the app's own prompt tags are rejected with HTTP 400 before anything is stored or sent to the model. This is a heuristic first line; the real protections are the server-side system prompt and treating document text as data.
- **Semantic cache:** a first question in a chat is embedded and compared with earlier questions about the same document. A cached answer is reused only if the cosine similarity is at least 0.95 **and** both questions have the same content words, so near-identical questions with different meanings ("domestic" vs "international" travel) never share an answer. Follow-ups and tool questions are never cached; re-indexing a document clears its cache. Cached answers are labelled in the UI.

All three fail open: if Redis is unavailable the limiter allows requests and the cache is skipped.

## Backups

```powershell
.\scripts\backup.ps1            # encrypted, incremental backup (prunes snapshots older than 30 days, keeps at least 3)
.\scripts\backup.ps1 -Verify    # also restore it into throwaway containers and check rows, vectors and files
.\scripts\backup.ps1 -List
.\scripts\backup.ps1 -Restore 20261117-020000   # asks you to type RESTORE first
.\scripts\schedule-backup.ps1   # Windows scheduled task: backup + verify every night at 02:00
```

- **What it covers:** a Postgres dump, a Qdrant snapshot, and every uploaded PDF and spreadsheet, written to `.\backups` (ignored by git).
- **Encryption:** AES-256-GCM. Set `BACKUP_PASSPHRASE` in `.env`, and keep a copy somewhere safe: without it the backups cannot be read.
- **Incremental files:** files are stored once under a keyed hash, so later backups only add new files. The database dump is small and is taken in full each time.
- **Restore test:** `-Verify` restores into a throwaway Postgres and Qdrant that keep data only in memory, then compares row counts, vector counts and every file's checksum with what was backed up.
- **Status and alerts:** every run is logged to `backups/log.jsonl` and shown in the app's status bar. If Docker isn't responding when a backup is due, that is logged as a failure too (never a silent skip), and each run's full output is kept in `backups/last-run.log`. Set `ALERT_WEBHOOK_URL` (a Slack or Teams incoming webhook) to be alerted when a backup fails.
- **Optional cloud copy:** set `S3_ENDPOINT`, `S3_BUCKET` and keys for any S3-compatible storage (Cloudflare R2 and Backblaze B2 have free tiers). Only new files are uploaded, everything is already encrypted, and pruned snapshots are deleted remotely too.

## Database migrations

The schema is managed by Alembic (`migrations/`). The API applies pending migrations on startup. A database created before migrations existed is adopted at the baseline without touching its data. After changing `app/models.py`:

```powershell
docker compose exec api alembic revision --autogenerate -m "describe the change"
```

A test fails if the migrations and the models ever disagree.

## Observability (Phoenix)

Every question is traced to Arize Phoenix at <http://localhost:6006> (project `little-agent-lab`): the planner prompt and rewrite, tool calls, retrieved candidates with scores, reranker scores, the full answer prompt, reasoning, token counts and latency for each step. Use it to see *why* an answer was wrong: bad retrieval, bad reranking, or the model misreading the right passage. Phoenix runs without login because, like the other services, it only listens on `127.0.0.1`.

## Evaluation

`evaluation/handbook_questions.json` holds 14 cases against `evaluation/fixtures/northstar_handbook.pdf` (a fictional six-page handbook built by `scripts/make_eval_fixture.py`), including one question the handbook does not answer. Upload the handbook, then run:

```powershell
python scripts\evaluate_qa.py --document-id <handbook id> --cases evaluation\handbook_questions.json --out evaluation\report.json
```

It reports full correctness, top-source accuracy, term recall and latency per question.

`evaluation/chart_questions.json` checks figure descriptions against `evaluation/fixtures/revenue_charts.pdf`, whose revenue values exist only inside a chart image.

## Frontend development without Node.js

Node.js is not needed on Windows. To edit the frontend with live reload, run Next.js inside Docker:

```powershell
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
```

Save a file in `frontend/app` and the page at <http://localhost:3000> reloads. Return to the production build with `docker compose up -d --build frontend`.

## Operations cheat sheet

Run these in PowerShell from the project folder (`cd C:\Users\abhij\Project\little-agent-lab`).

**Health and status**

```powershell
curl.exe http://localhost:8000/status          # every service in one call (the status bar uses this)
curl.exe http://localhost:8000/health
curl.exe http://localhost:6333/healthz          # Qdrant (note: /healthz, not /health)
curl.exe http://localhost:6333/collections/little_agent_lab_chunks
```

API docs: <http://localhost:8000/docs> (Swagger) and <http://localhost:8000/redoc>. Traces: <http://localhost:6006> (Phoenix).

**Database (Postgres)**

```powershell
docker compose exec db psql -U lab -d little_agent_lab     # user "lab", database "little_agent_lab"
```

For backups use `.\scripts\backup.ps1` (see Backups), not a manual `pg_dump`. It also covers the vectors and uploaded files, and it encrypts and verifies everything.

**Logs and resources**

```powershell
docker compose ps
docker compose logs -f api worker               # follow the API and background worker
docker compose logs --tail 100 sandbox
docker stats --no-stream
```

**When something breaks**, in this order:

1. Open the status bar in the app, or run `curl.exe http://localhost:8000/status`, to see which part is down.
2. `docker compose logs --tail 100 <service>` to read the error.
3. `docker compose restart <service>`.
4. `docker compose up -d --build` after code changes.
5. If Docker itself hangs (commands never return), WSL is usually frozen. On this laptop that happens after Windows Modern Standby (sleep with the screen off). The **watchdog** repairs it automatically: install it once in an *administrator* PowerShell with `.\scripts\install-watchdog.ps1`. It checks on every wake from standby, at logon and every 10 minutes. When WSL is frozen it kills `wslservice`, runs `wsl --shutdown`, restarts Docker Desktop and starts the app again; repairs are logged in `logs\watchdog.log`. Run `.\scripts\wsl-watchdog.ps1 -CheckOnly` to see the current health. To fix it by hand, run `taskkill /F /IM wslservice.exe` and then `wsl --shutdown` in an admin PowerShell, then start Docker Desktop.
6. Check `.env`.

> ⚠️ **Never run `docker compose down -v`.** The `-v` deletes the volumes, which means **your database, chats, search index and cached models are gone**. Uploaded files in `data/` survive, but nothing else does. `docker compose down` (without `-v`) is safe. If you ever need a clean start, run `.\scripts\backup.ps1` first.

**Git**

```powershell
git status
git add -A
git commit -m "what changed"
git push                      # GitHub runs all tests automatically; see the badge at the top
git switch -c feature/name    # a branch for bigger changes
```

**Security checklist**

- `.env` is in `.gitignore` and was never pushed (checked when the repo was created).
- No secrets in code: the backup passphrase, SearXNG secret and optional S3 and webhook keys come from `.env`.
- Every port listens on `127.0.0.1` only, so other devices on your network cannot reach the app.
- Model-written code runs only in the locked-down sandbox.

## Run the tests

The unit tests use SQLite and stub out Ollama and Qdrant, so the stack does not need to be running. Run them inside the API image, which already has every dependency:

```powershell
docker compose build api
docker run --rm -v "${PWD}:/src" -w /src --entrypoint sh little-agent-lab-api -c "pip install -q pytest httpx && python -m pytest -q tests"
```

## Notes

- All published ports (3000, 6006, 8000, 5432, 6333, 6379) are bound to `127.0.0.1`; the sandbox publishes none, so they are not reachable from other machines on your network.
- If the worker stops mid-job, the document stays in `processing`. After `STALE_PROCESSING_MINUTES` (default 15) the dashboard's retry is allowed again.
- `NEXT_PUBLIC_API_BASE_URL` is baked into the frontend at build time. Change it under `frontend.build.args` in `docker-compose.yml` and rebuild.

## Current scope

- [x] PDF upload, text extraction, OCR for scans, and vision descriptions of charts and images
- [x] Background processing (Celery + Redis): summary, page chunks, and insights (summary, entities, timeline)
- [x] Hybrid search (Qdrant vectors + BM25), multi-query, cross-encoder reranking, sentence-level compression
- [x] Streaming chat with memory, query rewriting, a tool call and reasoning; page citations that open the PDF
- [x] Chat with one document or across all or selected documents
- [x] Spreadsheet analysis (CSV/XLSX) with model-written pandas code in an isolated sandbox, charts, and spreadsheet chats in Just chat
- [x] Just chat: memory, projects with their own instructions, auto-titled and pinned chats, saved prompts, ▶ Run for Python code blocks, and print or PDF export
- [x] Optional voice (Whisper + Kokoro) and optional web search (SearXNG), both off by default
- [x] Rate limiting, a prompt-injection guardrail and a semantic answer cache (Redis)
- [x] Observability with Arize Phoenix; evaluation sets for documents and charts
- [x] Unit tests for the API (pytest) and the sandbox (escape attempts and resource limits)

The API creates its Qdrant collection and PostgreSQL tables on startup for this starter. Add Alembic migrations before evolving the schema. Older completed documents are indexed automatically the first time you ask a question about them.

PDF uploads are kept in `data/uploads/`, which is ignored by Git. Back up that folder along with your database if you need to preserve uploaded documents.

## License & Intellectual Property

**Copyright © 2026 Abhijeet Shukla. All Rights Reserved.**

This software is **PROPRIETARY** with comprehensive copyright and intellectual property protection.

### What You CAN Do
✓ View and study the source code for educational purposes  
✓ Run the software on your personal machines  
✓ Report security issues  
✓ Submit bug fixes with proper attribution  
✓ Use for learning and reference  

### What You CANNOT Do
✗ Copy, modify, or create derivative works  
✗ Distribute, sell, or use commercially without permission  
✗ Claim ownership or remove copyright notices  
✗ Create competing products  
✗ Redistribute or republish the code  

### Legal Notice
- **Code Signature Verification**: Build-time signatures protect against tampering
- **Version Tracking**: All versions are tracked to prevent unauthorized distribution
- **Anti-Piracy Measures**: Violations may result in legal action
- **Trademark Protection**: "Little Agent Lab" is a registered trademark

### Commercial Licensing
For commercial use or deployment, contact: **abhijeet2807@gmail.com**

**See [LICENSE](LICENSE) file for full terms.**
