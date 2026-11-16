import argparse
import json
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request_answer(api: str, document_id: int, question: str) -> dict:
    payload = json.dumps({"question": question}).encode("utf-8")
    request = Request(
        f"{api.rstrip('/')}/documents/{document_id}/ask",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    for attempt in range(5):
        try:
            with urlopen(request, timeout=300) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code != 429 or attempt == 4:
                raise
            wait = int(exc.headers.get("Retry-After", "10"))
            print(f"   rate limited, waiting {wait}s")
            time.sleep(wait)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run simple local Q&A checks against a document.")
    parser.add_argument("--document-id", required=True, type=int)
    parser.add_argument("--cases", default="evaluation/questions.json")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--out", default="evaluation/report.json")
    args = parser.parse_args()

    cases_path = Path(args.cases)
    if not cases_path.exists():
        print(f"Cases file not found: {cases_path}. Copy evaluation/questions.example.json to evaluation/questions.json and edit it.")
        return 2
    cases = json.loads(cases_path.read_text(encoding="utf-8")).get("cases", [])
    if not cases:
        print("No evaluation cases found.")
        return 2

    results = []
    for number, case in enumerate(cases, start=1):
        question = case["question"]
        document_id = case.get("document_id", args.document_id)
        started = time.monotonic()
        try:
            answer = request_answer(args.api, document_id, question)
        except HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            print(f"Case {number} failed: API returned HTTP {exc.code}: {details}")
            return 1
        except (URLError, TimeoutError) as exc:
            print(f"Case {number} failed to reach the API: {exc}")
            return 1

        latency = time.monotonic() - started
        response_text = answer.get("answer", "")
        cited_pages = sorted({citation.get("page") for citation in answer.get("citations", []) if citation.get("page")})
        # Sources are ordered best-first (reranker order), so the first one is the top passage.
        ordered = [source.get("page") for source in answer.get("sources", answer.get("citations", []))]
        top_page = ordered[0] if ordered else None
        expected_pages = case.get("expected_pages", [])
        expected_terms = case.get("expected_terms", [])
        normalized = re.sub(r"[^a-z0-9]+", " ", response_text.lower())
        matched_terms = [term for term in expected_terms if re.sub(r"[^a-z0-9]+", " ", term.lower()).strip() in normalized]
        result = {
            "question": question,
            "answer": response_text,
            "cited_pages": cited_pages,
            "top_page": top_page,
            "expected_pages": expected_pages,
            "page_check": (not expected_pages) or set(expected_pages).issubset(cited_pages),
            "top_page_check": None if not expected_pages else top_page in expected_pages,
            "matched_terms": matched_terms,
            "expected_terms": expected_terms,
            "term_recall": len(matched_terms) / len(expected_terms) if expected_terms else None,
            "latency_seconds": round(latency, 2),
            "cached": bool(answer.get("cached")),
        }
        results.append(result)
        print(f"{number}. {'PASS' if result['page_check'] and result['term_recall'] in (None, 1.0) else 'CHECK'} — {question}")
        print(f"   top page: {top_page}; cited pages: {cited_pages}; matched terms: {matched_terms}; {latency:.1f}s")

    term_scores = [row["term_recall"] for row in results if row["term_recall"] is not None]
    top_checks = [row["top_page_check"] for row in results if row["top_page_check"] is not None]
    report = {
        "document_id": args.document_id,
        "case_count": len(results),
        "page_citation_pass_rate": sum(row["page_check"] for row in results) / len(results),
        "top_source_accuracy": sum(top_checks) / len(top_checks) if top_checks else None,
        "average_term_recall": sum(term_scores) / len(term_scores) if term_scores else None,
        "fully_correct": sum(1 for row in results if row["page_check"] and row["term_recall"] in (None, 1.0)),
        "average_latency_seconds": round(sum(row["latency_seconds"] for row in results) / len(results), 2),
        "cached_answers": sum(row["cached"] for row in results),
        "results": results,
    }
    print(f"Summary: {report['fully_correct']}/{len(results)} fully correct, top-source accuracy "
          f"{report['top_source_accuracy']}, term recall {report['average_term_recall']:.2f}, "
          f"avg {report['average_latency_seconds']}s per question, {report['cached_answers']} from cache")
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Report saved to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
