# Security policy

Little Agent Lab is a local-first application: the API, worker, database, vector store
and models are meant to run on your own machine or a machine you control. Most of its
security depends on how you deploy it, so this policy covers both the code and how to run
it safely.

## Supported versions

Fixes land on the latest release only (currently the `1.x` line). Run the most recent
version from `main`; see [CHANGELOG.md](CHANGELOG.md) for what changed.

## Reporting a vulnerability

Please report suspected vulnerabilities privately rather than opening a public issue:

- Use GitHub's **Report a vulnerability** button under the repository's *Security* tab
  (Privately report a vulnerability), or
- email the maintainer at the address listed on the GitHub profile.

Include the version or commit, steps to reproduce, and the impact you observed. You can
expect an acknowledgement within a few days. As this is a personal open-source project
there is no bounty, but fixes are prioritised by severity and credited in the changelog.

## What is in scope

- The FastAPI backend (`app/`) and the Celery worker.
- The pandas sandbox (`sandbox/`) and the backup tool (`tools/backup/`).
- The phone-access login and HTTPS gateway (`app/auth.py`, `gateway/`).
- The Next.js frontend (`frontend/`).

## Built-in protections

- **Phone access login.** Stateless, HMAC-signed, HttpOnly session cookies; the password
  is verified with bcrypt and never leaves the server. Failed logins are rate limited, and
  everything fails closed — no hash or secret means no login (`app/auth.py`).
- **Open-redirect protection.** The login `next` parameter only accepts same-site paths.
- **SSRF protection for link reading.** URLs are resolved and refused if they point at
  private, loopback or link-local addresses, and redirects are re-checked (`app/webpage.py`).
- **Prompt-injection guardrail.** Questions matching common injection phrasing are rejected
  before reaching the model; excerpts are always framed as untrusted data (`app/safety.py`).
- **Rate limiting** on question endpoints (`app/safety.py`).
- **Sandboxed code execution.** CSV/Excel questions run generated pandas code in a
  locked-down, read-only, network-less container (`sandbox/`).
- **Authenticated integrations.** The Telegram bot only answers allow-listed chat ids, the
  webhook requires a secret token, and the Google Sheets web app requires a shared key.
- **Encrypted backups** with a passphrase you hold (`tools/backup/`).

## Deploying safely

- **Keep secrets out of git.** Configuration lives in `.env`, which is git-ignored; start
  from `.env.example`. Never commit `.env`, private keys, or TLS material (`.gitignore`
  already excludes `*.pem`, `*.key`, `certs/`, and backups).
- **Do not expose development ports to an untrusted network.** The API (8000), frontend
  (3000), Postgres, Redis and Qdrant have no authentication of their own; reach the app
  from other devices only through the authenticated HTTPS gateway.
- **Web search and link reading are off unless you enable them.** With them off, nothing
  leaves your machine.

Local data privacy ultimately depends on your machine, network, Docker configuration and
model endpoint settings.
