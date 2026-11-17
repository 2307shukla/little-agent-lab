"""The version shown in the app matches the CHANGELOG and the frontend package."""

import json
import re
from pathlib import Path

from tests.test_api import client, fresh_db  # noqa: F401
from app.version import VERSION

ROOT = Path(__file__).resolve().parent.parent


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)


def test_changelog_top_entry_is_the_current_version():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    first = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)
    assert first and first.group(1) == VERSION


def test_frontend_package_version_matches():
    assert json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))["version"] == VERSION


def test_health_reports_version(client):
    assert client.get("/health").json()["version"] == VERSION
