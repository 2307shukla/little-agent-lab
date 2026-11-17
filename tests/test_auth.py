"""Phone login: the page, sessions, the gateway's auth check and their failure modes."""

import time

import bcrypt
import pytest

from tests.test_api import client, fresh_db  # noqa: F401
from app import auth, safety

PASSWORD = "correct-horse-battery"


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    monkeypatch.setenv("LAN_USER", "lab")
    # Caddy writes $2a$ hashes; low cost keeps the tests fast.
    monkeypatch.setenv("LAN_PASSWORD_HASH", bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4, prefix=b"2a")).decode())
    monkeypatch.setenv("AUTH_SECRET", "s" * 64)
    safety.reset_store_for_tests()


def sign_in(client, password=PASSWORD, remember="1", next_url="/"):
    return client.post("/auth/login", data={"user": "lab", "password": password, "remember": remember, "next": next_url},
                       follow_redirects=False)


def check(client, token=None, uri="/", accept="text/html", method="GET"):
    cookies = {auth.COOKIE: token} if token else {}
    client.cookies.clear()
    return client.get("/auth/check", cookies=cookies, follow_redirects=False,
                      headers={"X-Forwarded-Uri": uri, "X-Forwarded-Method": method, "Accept": accept})


def test_login_page_is_mobile_friendly(client):
    page = client.get("/auth/login").text
    assert 'name="viewport"' in page and 'autocomplete="current-password"' in page and "Stay signed in" in page
    assert client.get("/auth/login").headers["cache-control"] == "no-store"


def test_sign_in_sets_a_secure_cookie_that_passes_the_check(client):
    r = sign_in(client)
    assert r.status_code == 303 and r.headers["location"] == "/"
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie and "Max-Age=2592000" in cookie
    token = r.cookies.get(auth.COOKIE)
    assert check(client, token).status_code == 200


def test_without_stay_signed_in_the_cookie_ends_with_the_browser(client):
    r = sign_in(client, remember="")
    assert "Max-Age" not in r.headers["set-cookie"]


def test_wrong_password_is_refused(client):
    r = sign_in(client, password="nope")
    assert r.status_code == 401 and "Wrong user name or password" in r.text and auth.COOKIE not in r.headers.get("set-cookie", "")
    assert client.post("/auth/login", data={"user": "someone", "password": PASSWORD}).status_code == 401


def test_pages_go_to_login_and_api_calls_get_401(client):
    page = check(client, uri="/documents?x=1")
    assert page.status_code == 302 and page.headers["location"] == "/login?next=%2Fdocuments%3Fx%3D1"
    assert check(client, uri="/").headers["location"] == "/login"
    api = check(client, uri="/api/documents", accept="application/json")
    assert api.status_code == 401
    assert check(client, uri="/api/chat/stream", method="POST", accept="text/event-stream").status_code == 401


def test_tampered_expired_or_old_password_tokens_fail(client, monkeypatch):
    token = sign_in(client).cookies.get(auth.COOKIE)
    assert check(client, token[:-2] + ("00" if not token.endswith("00") else "11")).status_code == 302
    assert not auth.valid_token(token, now=time.time() + auth.REMEMBER_SECONDS + 10)
    monkeypatch.setenv("LAN_PASSWORD_HASH", bcrypt.hashpw(b"a-new-password-123", bcrypt.gensalt(rounds=4)).decode())
    assert check(client, token).status_code == 302          # changing the password signs everyone out
    assert not auth.valid_token("garbage") and not auth.valid_token("a.b")


def test_nothing_works_until_configured(client, monkeypatch):
    monkeypatch.setenv("LAN_PASSWORD_HASH", "")
    assert sign_in(client).status_code == 401
    assert "not set up yet" in client.get("/auth/login").text
    monkeypatch.setenv("LAN_PASSWORD_HASH", bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode())
    monkeypatch.setenv("AUTH_SECRET", "short")
    assert sign_in(client).status_code == 401


@pytest.mark.parametrize("target", ["https://evil.example/", "//evil.example/x", "/\\evil", "javascript:alert(1)", "/login", ""])
def test_next_never_leaves_the_site(client, target):
    assert sign_in(client, next_url=target).headers["location"] == "/"


def test_next_keeps_a_page_on_this_site(client):
    assert sign_in(client, next_url="/?tab=docs").headers["location"] == "/?tab=docs"


def test_failed_logins_are_rate_limited(client):
    for _ in range(auth.MAX_FAILURES_PER_MINUTE):
        sign_in(client, password="wrong")
    r = sign_in(client)  # even the right password waits once the limit is hit
    assert r.status_code == 429 and r.headers["retry-after"] == "60"


def test_logout_clears_the_cookie(client):
    r = client.get("/auth/logout", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert f'{auth.COOKIE}=""' in r.headers["set-cookie"] and "Max-Age=0" in r.headers["set-cookie"]


def test_login_page_escapes_what_it_echoes(client):
    r = client.post("/auth/login", data={"user": '"><script>alert(1)</script>', "password": "x", "next": "/"})
    assert "<script>alert(1)</script>" not in r.text and "&lt;script&gt;" in r.text
