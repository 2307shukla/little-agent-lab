"""Login for phone access through the HTTPS gateway.

The gateway (Caddy) asks GET /auth/check before every request from the network. A signed,
HttpOnly cookie proves the user signed in on the /login page. On this PC (localhost) the
app is used directly, without the gateway, so no login is needed there.

- The password is checked against LAN_PASSWORD_HASH (bcrypt, made by enable-phone.ps1);
  the plain password is never given to the API.
- Sessions are stateless: HMAC-SHA256 over user, expiry and a fingerprint of the password
  hash, keyed with AUTH_SECRET. Changing the password signs everyone out.
- Failed logins are rate limited. Everything fails closed: no hash or secret = no login.
"""

import base64
import hashlib
import hmac
import html
import os
import time
from urllib.parse import quote, urlsplit

import bcrypt

from . import safety

COOKIE = "lal_session"
REMEMBER_SECONDS = 30 * 24 * 3600
SESSION_SECONDS = 12 * 3600          # without "stay signed in"
MAX_FAILURES_PER_MINUTE = 10


def settings() -> dict:
    return {"user": os.getenv("LAN_USER", "lab") or "lab",
            "hash": (os.getenv("LAN_PASSWORD_HASH", "") or "").strip().strip("'\""),
            "secret": os.getenv("AUTH_SECRET", "") or ""}


def configured() -> bool:
    s = settings()
    return s["hash"].startswith("$2") and len(s["secret"]) >= 32


def _fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_token(remember: bool, now: float | None = None) -> tuple[str, int]:
    s = settings()
    lifetime = REMEMBER_SECONDS if remember else SESSION_SECONDS
    expires = int((now or time.time()) + lifetime)
    payload = f"{s['user']}|{expires}|{_fingerprint(s['hash'])}"
    token = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=") + "." + _sign(payload, s["secret"])
    return token, lifetime


def valid_token(token: str | None, now: float | None = None) -> bool:
    if not token or not configured() or "." not in token:
        return False
    encoded, signature = token.rsplit(".", 1)
    try:
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
    except (ValueError, UnicodeDecodeError):
        return False
    s = settings()
    if not hmac.compare_digest(signature, _sign(payload, s["secret"])):
        return False
    try:
        user, expires, fingerprint = payload.split("|")
    except ValueError:
        return False
    return (user == s["user"] and fingerprint == _fingerprint(s["hash"])
            and int(expires) > (now or time.time()))


def too_many_failures() -> bool:
    try:
        count = safety.store().get(f"login-fail:{int(time.time() // 60)}")
        return int(count or 0) >= MAX_FAILURES_PER_MINUTE
    except Exception:
        return False


def record_failure() -> None:
    try:
        key = f"login-fail:{int(time.time() // 60)}"
        s = safety.store()
        if s.incr(key) == 1:
            s.expire(key, 61)
    except Exception:
        pass


def check_password(user: str, password: str) -> bool:
    s = settings()
    if not configured() or not password or len(password) > 200:
        return False
    try:
        ok = bcrypt.checkpw(password.encode(), s["hash"].encode())
    except ValueError:
        return False
    return ok and hmac.compare_digest(user.strip().lower(), s["user"].lower())


def safe_next(target: str | None) -> str:
    """Only paths on this site: no //host or scheme, so the login can't redirect elsewhere."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return "/"
    parts = urlsplit(target)
    if parts.scheme or parts.netloc or target.startswith(("/login", "/logout")):
        return "/"
    return target


def wants_page(method: str, uri: str, accept: str) -> bool:
    """A browser opening a page (send it to the login page) rather than a script call (401)."""
    return method == "GET" and not uri.startswith("/api/") and "text/html" in accept


def login_redirect(uri: str) -> str:
    target = safe_next(uri)
    return "/login" if target == "/" else f"/login?next={quote(target, safe='')}"


def login_page(error: str = "", next_url: str = "/", user: str = "") -> str:
    """A small mobile-first page; works without JavaScript; password managers can fill it."""
    s = settings()
    error_html = f'<p class="error" role="alert">{html.escape(error)}</p>' if error else ""
    setup = "" if configured() else '<p class="error">Phone access is not set up yet. On the PC, run .\\scripts\\enable-phone.ps1</p>'
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#183e37"><meta name="robots" content="noindex">
<link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/favicon.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<title>Sign in · Little Agent Lab</title>
<style>
:root{{--ink:#152322;--muted:#6b7a73;--line:#dce4de;--paper:#f7f8f4;--card:#fff;--deep:#183e37;--lime:#c9f36a}}
@media(prefers-color-scheme:dark){{:root{{--ink:#e4ece6;--muted:#9aa8a0;--line:#2c3a34;--paper:#111815;--card:#18211d;--deep:#2f6b5c}}}}
*{{box-sizing:border-box}}
body{{margin:0;min-height:100dvh;display:grid;place-items:center;background:var(--paper);color:var(--ink);
font:15px/1.5 system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;padding:20px 16px env(safe-area-inset-bottom)}}
main{{width:100%;max-width:360px}}
.logo{{width:56px;height:56px;border-radius:14px;display:block;margin:0 auto 14px}}
h1{{font-size:22px;text-align:center;margin:0 0 4px}}
.sub{{text-align:center;color:var(--muted);font-size:13px;margin:0 0 22px}}
form{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px}}
label{{display:block;font-size:13px;font-weight:600;margin:0 0 6px}}
input[type=text],input[type=password]{{width:100%;height:46px;border:1px solid var(--line);border-radius:10px;padding:0 12px;
font-size:16px;background:transparent;color:var(--ink);margin-bottom:14px}}
input:focus{{outline:2px solid #8aaa6a;border-color:transparent}}
.pw{{position:relative}}.pw input{{padding-right:64px}}
.show{{position:absolute;right:6px;top:7px;height:32px;border:0;background:transparent;color:var(--muted);font-size:13px;cursor:pointer}}
.remember{{display:flex;align-items:center;gap:8px;font-size:14px;font-weight:400;margin:2px 0 16px}}
.remember input{{width:18px;height:18px;accent-color:var(--deep)}}
button[type=submit]{{width:100%;height:46px;border:0;border-radius:23px;background:var(--deep);color:#fff;font-size:16px;font-weight:600;cursor:pointer}}
.error{{background:#fff3ee;color:#a14e32;border:1px solid #f0d9cc;border-radius:10px;padding:10px 12px;font-size:13px;margin:0 0 14px}}
@media(prefers-color-scheme:dark){{.error{{background:#2a1b17;color:#f0b8a6;border-color:#5a3328}}}}
.note{{text-align:center;color:var(--muted);font-size:12px;margin:16px 0 0}}
</style></head>
<body><main>
<svg class="logo" viewBox="0 0 56 56" aria-hidden="true"><rect width="56" height="56" rx="13" fill="#183e37"/><rect x="18" y="14" width="6.5" height="28" rx="1.6" fill="#c9f36a"/><rect x="18" y="35.5" width="21" height="6.5" rx="1.6" fill="#c9f36a"/></svg>
<h1>Little Agent Lab</h1>
<p class="sub">Your private assistant, running on your PC</p>
<form method="post" action="/login" autocomplete="on">
{setup}{error_html}
<input type="hidden" name="next" value="{html.escape(safe_next(next_url))}">
<label for="user">User name</label>
<input id="user" name="user" type="text" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" value="{html.escape(user or s['user'])}" required>
<label for="password">Password</label>
<div class="pw"><input id="password" name="password" type="password" autocomplete="current-password" required autofocus maxlength="200">
<button class="show" type="button" onclick="var p=document.getElementById('password');p.type=p.type==='password'?'text':'password';this.textContent=p.type==='password'?'Show':'Hide'">Show</button></div>
<label class="remember"><input type="checkbox" name="remember" value="1" checked> Stay signed in for 30 days</label>
<button type="submit">Sign in</button>
</form>
<p class="note">The password is LAN_PASSWORD in the .env file on your PC.</p>
</main></body></html>"""
