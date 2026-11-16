"""Figure detection and description, using the generated chart fixture and a fake vision model."""

import base64
import sys
from pathlib import Path

import pymupdf
import pytest

from tests.test_api import SessionLocal, add_document, fresh_db, main, models  # noqa: F401
from app import figures

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import make_eval_fixture  # noqa: E402


@pytest.fixture(scope="module")
def chart_pdf(tmp_path_factory) -> bytes:
    path = tmp_path_factory.mktemp("fixtures") / "charts.pdf"
    make_eval_fixture.build_chart_report(path)
    return path.read_bytes()


class FakeVision:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append(json)
        reply = self.replies[len(self.calls) - 1] if len(self.calls) <= len(self.replies) else "DECORATIVE"

        class Response:
            def raise_for_status(self):
                pass

            def json(self):
                return {"message": {"content": reply}}

        return Response()


def test_finds_raster_and_vector_charts_and_skips_small_logo(chart_pdf):
    with pymupdf.open(stream=chart_pdf, filetype="pdf") as pdf:
        found = figures.find_figures(pdf)
    pages = [page for page, _ in found]
    assert pages == [1, 2]  # the bar-chart image on page 1, the vector chart on page 2; logos skipped
    assert all(png.startswith(b"\x89PNG") for _, png in found)


def test_max_figures_is_respected(chart_pdf):
    with pymupdf.open(stream=chart_pdf, filetype="pdf") as pdf:
        assert len(figures.find_figures(pdf, max_figures=1)) == 1


def test_descriptions_are_appended_to_the_right_page(chart_pdf, monkeypatch):
    fake = FakeVision(["Bar chart: quarterly revenue 2026. Q1 120, Q2 150, Q3 90, Q4 210.", "DECORATIVE"])
    monkeypatch.setattr(figures.requests, "post", fake.post)
    extra = figures.figure_texts(chart_pdf, 2, "http://ollama")
    assert extra[0].startswith("\n[Figure 1 on page 1] Bar chart") and "Q4 210" in extra[0]
    assert extra[1] == ""  # decorative reply is dropped
    first = fake.calls[0]
    assert first["model"] == figures.VISION_MODEL and first["keep_alive"] == figures.VISION_KEEP_ALIVE
    assert base64.b64decode(first["messages"][0]["images"][0]).startswith(b"\x89PNG")


def test_vision_failure_does_not_break_processing(chart_pdf, monkeypatch):
    def down(*a, **k):
        raise figures.requests.ConnectionError("ollama down")
    monkeypatch.setattr(figures.requests, "post", down)
    assert figures.figure_texts(chart_pdf, 2, "http://ollama") == ["", ""]


def test_disabled_vision_skips_everything(chart_pdf, monkeypatch):
    monkeypatch.setattr(figures, "VISION_ENABLED", False)
    monkeypatch.setattr(figures.requests, "post", lambda *a, **k: pytest.fail("vision must not be called"))
    assert figures.figure_texts(chart_pdf, 2, "http://ollama") == ["", ""]


def test_processing_indexes_figure_text(chart_pdf, monkeypatch):
    doc_id = add_document(status="processing")
    with SessionLocal() as db:
        key = db.get(models.Document, doc_id).object_key
    Path(main.storage_path, key).write_bytes(chart_pdf)
    vision = FakeVision(["Bar chart of quarterly revenue: Q4 was 210 thousand USD."])

    class Summary:
        def raise_for_status(self):
            pass

        def json(self):
            return {"response": "A revenue review."}

    # main and figures share the requests module, so one fake answers both endpoints.
    def post(url, json=None, timeout=None, **kwargs):
        return vision.post(url, json=json, timeout=timeout) if url.endswith("/api/chat") else Summary()

    monkeypatch.setattr(figures.requests, "post", post)
    monkeypatch.setattr(main, "embed_texts", lambda texts, prefix: [[0.0] * main.EMBEDDING_SIZE for _ in texts])
    monkeypatch.setattr(main, "qdrant_request", lambda *a, **k: {})

    with SessionLocal() as db:
        main.process_document_record(doc_id, db)
        chunks = db.query(models.DocumentChunk).filter_by(document_id=doc_id, page=1).all()
    assert any("[Figure 1 on page 1]" in c.text and "Q4 was 210" in c.text for c in chunks)
