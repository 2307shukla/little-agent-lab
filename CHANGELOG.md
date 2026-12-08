# Changelog

All notable changes to Little Agent Lab. Versions follow [Semantic Versioning](https://semver.org).
The version is shown in the app's footer and returned by `GET /health` and `GET /status`.

## [1.13.0] - 2026-12-08

Enterprise agent platform: everything under `/platform`, an OpenAI-compatible `/v1` API, SSO, and a Platform page.

### Added
- Dashboards: enterprise overview, compliance, production readiness, agent health, observability (performance, cost, tokens), tracing, error tracking, API usage, usage forecasting, workflow analytics, conversation insights, scheduled jobs.
- Governance: blocked tools, human approval for risky tools, PII redaction, prompt-injection guard, security scanning, secrets view (environment variable names only), audit log, role-based keys (also as `Authorization: Bearer`).
- Agents: workspaces, lifecycle (draft to retired), ratings, cloning, share links, certification, background runs, streaming (SSE), inbox, cross-agent hub (`message_agent`), long-term memory with visualization, fine-tuning (few-shot, JSONL export, provider job), multi-agent negotiation.
- Tools: custom tool builder (HTTP, template, Python), tool marketplace, connectors (REST, database, GitHub, Slack, Teams, Gmail, MCP client), plugin directory (`PLUGINS_DIR`).
- Knowledge: knowledge bases with a website crawler and auto sync, hybrid search, Graph RAG, knowledge graph explorer, vector DB (Qdrant) management.
- Models: custom OpenAI-compatible providers, routing engine with fallback, semantic cache, prompt versions and A/B tests, evaluation sets, experiments and leaderboard.
- Multi-modal: image understanding, image generation, audio analysis; autonomous code review, debugging and data analysis.
- Integration: OpenAI-compatible `/v1/chat/completions` (agents as `agent:<id>`), MCP server at `/platform/mcp`, OIDC single sign-on, LangGraph and CrewAI export, CrewAI import, TypeScript SDK, CLI, Kubernetes manifests.
- Operations: feature flags, event rules, signed outgoing webhooks, realtime events and presence, notification center, workflow versions with restore, backup and restore, disaster recovery runbook, white-label branding.

## [1.12.1] - 2026-12-07

Hosted demo on Render (chat and the Agents platform), without changing the local setup.

### Added
- `render.yaml` blueprint: an API service and a website that forwards `/api`, `/login` and `/logout` to it.
- `AUTH_REQUIRED=true` makes the API itself require a signed-in session or an API key (no gateway in front).
- Neon/Render Postgres URLs (`postgresql://...?sslmode=require`) work as given.
- `QDRANT_REQUIRED=false` lets the API start without Qdrant; document vector search is then off.

## [1.12.0] - 2026-12-07

Agents platform: build custom agents and run them alone, in teams, in swarms or in workflows, with
tool calling, self-correction, human approval, analytics and role-based API keys. New 🤖 Agents page.

### Added
- **Agent builder and registry:** custom agents with a role, instructions, model, tools and temperature;
  every edit is versioned and can be restored; export/import to share; one-click deploy to an invoke endpoint.
- **Agent marketplace:** 8 templates (Researcher, Data Analyst, Writer, Reviewer, Code Generator, Document
  Intelligence, Planner, Support) installed with one click.
- **Plugin system and tool calling:** search documents, list documents, knowledge graph, web search,
  calculator and a sandboxed Python code interpreter; each agent may use only the tools it is given, and the
  catalog reports which tools are available right now.
- **Reflection and self-correction:** a reviewer pass checks each answer and the agent revises it once.
- **Multi-agent orchestration:** a planner decomposes the goal and assigns steps to agents, which build on
  each other's results; **swarm** runs agents in parallel and merges their answers.
- **Human in the loop:** a team plan or any workflow step can wait for approval; approve or reject.
- **Workflows:** visual builder, `{input}` / `{previous}` placeholders, execution history, webhook triggers
  (HMAC token, `AGENT_WEBHOOK_SECRET`) and **scheduled agents** (every N minutes).
- **Autonomous research mode:** sub-questions, sources from documents and the web, a cited report, self-review.
- **Playground and debugger:** try an agent with unsaved overrides and inspect every model and tool step.
- **A/B prompt testing** with an LLM judge, and **benchmarks** (pass rate, latency, tokens) per agent.
- **Monitoring and analytics:** runs, success rate, tokens, estimated cost (`AGENT_COST_PER_1K_TOKENS`),
  runs per day, top agents, recent failures, health, and a 0-100 **scorecard** with a grade per agent.
- **Knowledge graph** from document insights: documents, people, organizations and amounts, and links
  between entities that appear in the same documents.
- **Team access with roles:** API keys (viewer, editor, admin), stored as hashes; the gateway accepts them.
- **Agent SDK:** `sdk/little_agent_lab.py`, a small Python client for the agent API.

## [1.11.0] - 2026-11-25

Screens for collections, tags, usage stats and follow-up ideas (until now they were API-only).

### Added
- **Tags & collections** in Documents: ⋮ → 🏷 Tags & collections to create, attach and delete them;
  filter buttons above the list; each document shows its tags. In "All documents" chat, "Search only…"
  limits a new chat to one collection or tag.
- **📊 Usage stats** (top bar): questions, chats, documents, memories, questions per day for the last
  14 days, chats by kind, most-asked documents, 👍/👎 counts, and ⤓ Export workspace (JSON).
- **💡 Follow-up ideas** under the latest answer: three suggested questions; click one to ask it.
- `GET /documents` returns each document's `tag_ids` and `collection_ids`.

### Fixed
- Analytics counted documents with status "processed", which never happens ("completed" is used), so
  it always showed 0%; its most-asked query also failed on PostgreSQL. Rewritten and tested.
- Follow-up suggestions always fell back to generic text (a missing import was hidden by a broad
  `except`) and looked at the oldest answer instead of the latest. They now return [] when there is
  nothing to suggest, instead of filler.

## [1.10.0] - 2026-11-25

Faster answers, and an optional free cloud or other backend.

### Changed
- **Faster defaults**: answers come from `llama3.2:3b` (2-3x faster than `llama3.1:8b` on CPU; set
  `OLLAMA_MODEL=llama3.1:8b` for the slower, better model). Code mode uses `qwen2.5-coder:3b`.
- **Context window** fixed at 4096 tokens (`OLLAMA_NUM_CTX`): less memory, faster prompt reading.
- **No visible thinking step** in document answers by default (`SHOW_REASONING=false`): fewer tokens.
- `start.ps1` starts Ollama with flash attention and an 8-bit context cache.

### Added
- **Other inference backends** (`LLM_PROVIDER=openai`): any OpenAI-compatible server answers the chat,
  for example **Groq** (free key, no card, very fast; your messages leave this PC) or **LM Studio /
  llama.cpp server** on this PC. Photos go to a vision model, Code mode to `CLOUD_CODE_MODEL`.
  Document indexing still uses local Ollama embeddings.

## [1.9.0] - 2026-11-25

Read links, Code mode, memory across chats, Google Sheets and a Telegram bot.

### Added
- **Read links (reader mode)**: paste a link in Just chat and the assistant reads the page (headings,
  text, lists and tables, without scripts, menus and banners) and cites it as [Web N]. Links to this
  computer, the home network or the Docker network are refused, also after redirects; 2 MB and 15 s
  per page. `READ_LINKS=false` turns it off.
- **Code mode**: a 💬 Chat / </> Code switch in Just chat. Code mode uses a coding model when one is
  installed (`CODE_MODEL`, default `qwen2.5-coder:7b`) and a coding prompt; each chat remembers it.
- **Memory across chats**: relevant question-and-answer pairs from earlier Just chats are added as
  context (keyword search over your chat history; deleted chats are forgotten at once). A checkbox in
  ⚙ Instructions turns it off.
- **Google Sheets**: `/sheet add milk, 40, food` adds a row; `/sheet how much on food?` answers from the
  rows; `/sheet Expenses: ...` uses another tab. Through a small Apps Script web app in your own sheet
  (`integrations/google-sheets/Code.gs`).
- **Telegram bot**: chat with the assistant from your phone (text, photos, voice notes, links, /code,
  /web, /new). `docker compose --profile telegram up -d`; or a webhook on a server with a public address.
- Database migration 0009 (`chat_sessions.code_mode`); `GET/PUT /chat/settings`, `GET /integrations/status`.

## [1.8.0] - 2026-11-18

Advanced analytics, smart suggestions, and powerful batch operations.

### Added
- **Analytics Dashboard** (`GET /analytics/overview`): Track usage statistics, document counts, chat activity, and identify most-asked documents.
- **Smart Suggestions** (`GET /suggestions/follow-up`): AI-generated contextual follow-up questions based on current chat, using fast model for instant suggestions.
- **Batch Tag Operations** (`POST /batch/tags`): Add or remove tags from multiple documents at once with full validation.
- **Batch Collection Operations** (`POST /batch/collections`): Bulk add or remove documents from collections.
- **Workspace Export** (`GET /export/workspace`): Export entire workspace metadata as JSON for backup and data preservation.
- **10 new tests** covering all batch operations and analytics features.

### Benefits
- Significantly improve workflow efficiency with bulk operations
- Gain insights into document usage patterns
- Reduce tedious manual tagging with batch operations
- Backup workspace structure for disaster recovery

## [1.7.0] - 2026-11-18

Organize documents with collections and tags.

### Added
- **Document Collections**: Create named groups of documents with optional descriptions; organize related documents together.
- **Document Tags**: Add reusable labels to documents for quick filtering and categorization.
- **Collection Management**: REST API endpoints for creating, updating, deleting collections and managing document membership.
- **Tag Management**: REST API endpoints for creating, deleting tags and attaching them to documents.
- **Comprehensive tests**: 18 new tests covering all CRUD operations for collections and tags.

## [1.6.0] - 2026-11-18

A better message box for code, and richer answers.

### Added
- **Multi-line message box**: grows as you type; Enter sends, Shift+Enter is a new line (Enter is a new line on phones), so pasted code keeps its formatting.
- **💬 Ask** on code blocks: puts the code in the message box under "Explain this code:".
- **Richer answers**: safe links (http, https and mailto only, opened in a new tab), quotes, dividers and ~~strikethrough~~.
- **↓ Latest**: scrolling up no longer gets pulled down by a streaming answer; one click goes back to the end.
- **Message times**: each answer shows when it was written; hover a question for its date and time.
- **?** opens the list of keyboard shortcuts.
- Spreadsheet chats in Just chat get an automatic title too.

## [1.5.0] - 2026-11-18

Pin chats, reuse prompts, print conversations.

### Added
- **Pinned chats**: 📌 keeps a chat at the top of its list (any chat mode).
- **Saved prompts**: type **/** in the message box to pick one (filter, ↑↓, Enter); save, edit and delete them from the same list (migration 0007).
- **Print or save as PDF**: ⤓ Export now offers a printout with only the conversation, the chat title and the date, readable in dark mode too.
- New README screenshots (light, dark and phone) showing a spreadsheet answer with its chart.

### Changed
- An unpinned 📌 is greyed out, so pinned chats stand out.
- Backups also count and verify saved prompts.

## [1.4.0] - 2026-11-18

Projects, runnable code, charts, and spreadsheets right in the chat.

### Added
- **Projects**: group Just chats under a name with their own instructions; filter the chat list by project, start new chats in it, move chats with 📁. Deleting a project keeps its chats.
- **▶ Run** on Python code blocks: runs in the locked-down sandbox with a few safe imports and shows what it printed. **⤓** saves any code block as a file.
- **Welcome screen** for new chats with suggestion cards (spreadsheet questions when one is pinned), and shortcuts: Ctrl+Shift+O new chat, Ctrl+K search chats, / to type, Esc to stop or close.
- **Automatic chat titles**: a short title from the first question and answer, written in the background; renamed chats keep their name (`AUTO_TITLES=false` turns it off).
- **Charts** for spreadsheet answers: horizontal bars for categories, a line for dates and months (in calendar order); hover or arrow keys for values, the table under "Show table".
- **Spreadsheets in Just chat**: attach one with 📎 (or 💬 on the Data tab) to pin it; questions are answered by code run on it, with chart and code in the chat. Reopened chats pin their spreadsheet again.
- Uploading the same spreadsheet again reuses the existing one and its chats.

### Fixed
- Saving ⚙ Instructions from the PC (localhost:3000) was blocked by the browser: the API didn't allow PUT across origins. It only worked through the phone gateway.
- Spreadsheet follow-ups such as "which of those months was highest?" now see the earlier code, so they reuse its grouping instead of answering a different question.
- Backups now count and verify the memories and projects tables.

## [1.3.0] - 2026-11-17

Just chat remembers you and can search the web; spreadsheet questions become chats you can come back to.

### Added
- **Memory**: "Remember that …" saves a fact used in every Just chat; answers show **🧠 Remembered: …**. **🧠 Memory** lists, adds and deletes facts, or forgets everything (up to 100).
- **Web search in Just chat**: tick **🌐 Search the web for answers** (needs `--profile web`); answers cite `[Web N]` and say when the search failed.
- **Spreadsheet chats**: questions on the Data tab are saved as chats with follow-ups that understand "that" and "it"; reopen, start new or delete them. Deleting a spreadsheet deletes its chats.

### Fixed
- The WSL watchdog read an empty exit code from `docker info` and restarted Docker Desktop every 10 minutes even when it was healthy.
- "Remember how to …" and other questions were saved as memories (a stray control character in the pattern).

## [1.2.0] - 2026-11-17

Better chatting: regenerate and edit, highlighted code, custom instructions, faster answers and a proper phone login.

### Added
- **Regenerate and edit** in Just chat: ↻ answers the last question again; ✎ on your last question edits it and gets a new answer. **👍 / 👎** on every answer.
- **Code blocks** in answers: syntax highlighting (Python, Java, JavaScript/TypeScript, SQL, shell, PowerShell and more), a language label and a **Copy** button. Answers are formatted while they stream.
- **Custom instructions** (⚙ Instructions): tell the assistant about you and how to answer; used in every Just chat.
- **Faster first answer**: the answer model is loaded when the app starts and when you open it, and stays in memory for 30 minutes after each question (`OLLAMA_KEEP_ALIVE`); the vision model is still released after 2 minutes. Each answer shows its speed (tokens per second, time, and model load time when there was one).

### Changed
- **Phone login page** instead of the browser's password pop-up: a mobile sign-in screen that password managers can fill, **Stay signed in for 30 days**, and **Sign out of this phone** in the status panel. Sessions are signed HttpOnly cookies checked by the API for every gateway request; failed sign-ins are rate limited; changing the password signs every phone out. An expired session goes back to the login page.

### Fixed
- Deleting a document while its insights were still being generated could crash the background job (it tried to save insights for the deleted document); it now stops quietly.
- Backups now report the settings table too; chat photos and settings were already included.
- Phones: the chat buttons (model, ⚙, ⤓, +) fit on one row.
- README: new screenshots (light, dark and phone) and a working `scripts\screenshots.ps1` to retake them.

## [1.1.0] - 2026-11-17

Chat-first: talk to your local model like a messaging app, on your PC or your phone.

### Added
- **Install on your phone** as an app (a PWA): own icon, full screen, a clear "can't reach your PC" screen when it is off. Nothing private is cached on the phone.
- **Photos in Just chat**: attach from the gallery (📎) or take one with the camera (📷). Photos go to the local vision model (qwen2.5vl) when the chosen model can't see, are shrunk and stripped of metadata (such as location), and follow-up questions can refer to them.
- **Pick the model per chat**: a menu of the installed Ollama models (📷 marks ones that can see photos); each chat remembers its model.
- **Just chat**: talk to the local model directly, without uploading or choosing a document. It is the default tab, keeps the conversation, accepts long questions (code) and has its own searchable chat list.
- Chat is the home screen, laid out like a messaging app: bubbles, a typing indicator, answers streaming word by word and the message box pinned to the bottom. Uploads and insights moved to the **📄 Documents** tab and spreadsheets to **▦ Data**.
- **📎 Attach** in the message box: PDFs are uploaded and read, then the chat switches to them; spreadsheets are added for analysis.
- Phones: past chats behind a ☰ button, a compact top bar and no zoom-in when typing.
- Compact layout: three tabs (💬 Chat, 📄 Documents, ▦ Data) so one section shows at a time; no banner; a slim one-line upload bar; insights in sections that start closed; one line per document with Open, Chat, Rename and Delete in a ⋮ menu.
- Phones: smaller type (14px body, 16px headings), tighter padding, 36px buttons and no monospace step labels.

### Fixed
- Phone gateway: the certificate is served when the phone opens the PC's IP address (browsers send no server name then).

## [1.0.0] - 2026-11-17

The first release: a private, local AI assistant for documents and spreadsheets.

### Documents and chat
- Upload PDFs (text, scanned pages through OCR, and charts through a local vision model), several at once.
- Background insights per document: a three-sentence summary, key facts, people, amounts and a timeline.
- Chat with one document or across all or selected documents. Answers stream word by word, remember the conversation and cite the file and page; source badges open the PDF at that page.
- Hybrid retrieval: multi-query BM25 and vector search fused with reciprocal rank fusion, cross-encoder reranking and sentence-level compression.
- Manage chats: a searchable chat list beside the conversation (names and message text), with rename and delete.
- Rename and delete documents and spreadsheets; deleting removes vectors, chunks, insights, chats, cached answers and the file.
- Copy answers, export a chat as Markdown, dark mode, and a status bar with the health of every service.

### Spreadsheets
- Ask questions about CSV and Excel files: the model writes pandas code that runs in a locked-down sandbox (no network, read-only, no capabilities, non-root, resource limits), with one automatic repair attempt.

### Optional extras
- Voice: local speech-to-text (faster-whisper) and text-to-speech (Kokoro), off by default.
- Web search fallback through a local SearXNG, used only when the documents clearly don't answer.
- Phone access: an HTTPS gateway (Caddy) with a login for using the app on your home Wi-Fi, off by default.

### Reliability and safety
- Rate limiting, a prompt-injection guardrail and a semantic answer cache.
- Encrypted (AES-256-GCM), incremental backups with an automated restore test, a nightly scheduled task, failure logging and optional webhook alerts.
- Database schema managed with Alembic migrations.
- A watchdog that repairs a frozen WSL/Docker after Windows standby; a worker heartbeat so long jobs show as "busy", not "down".
- Tracing with Phoenix (OpenTelemetry), an evaluation set, and tests on GitHub Actions (API, sandbox, backup tool and frontend type check).

[1.8.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.8.0
[1.7.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.7.0
[1.6.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.6.0
[1.5.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.5.0
[1.4.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.4.0
[1.3.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.3.0
[1.2.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.2.0
[1.1.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.1.0
[1.0.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.0.0
