# Changelog

All notable changes to Little Agent Lab. Versions follow [Semantic Versioning](https://semver.org).
The version is shown in the app's footer and returned by `GET /health` and `GET /status`.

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

[1.2.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.2.0
[1.1.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.1.0
[1.0.0]: https://github.com/2307shukla/little-agent-lab/releases/tag/v1.0.0
