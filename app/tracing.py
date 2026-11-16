"""LLM observability: OpenTelemetry spans with OpenInference attributes, sent to Arize Phoenix.

Each question becomes one trace:
    ask (CHAIN)
    |- plan     (LLM)        planner prompt, rewritten query or tool call
    |- tool     (TOOL)       get_document_list result, when used
    |- retrieve (RETRIEVER)  hybrid-search candidates with scores
    |- rerank   (RERANKER)   cross-encoder scores, passages kept
    `- answer   (LLM)        full prompt, reasoning + answer, token counts

Set PHOENIX_COLLECTOR_ENDPOINT (e.g. http://phoenix:6006) to enable. Without it every
call here is a cheap no-op. Spans are created with explicit parents rather than the
ambient context, because streamed answers run across several threadpool threads.
"""

import json
import os

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

PHOENIX_ENDPOINT = os.getenv("PHOENIX_COLLECTOR_ENDPOINT", "").rstrip("/")
PROJECT_NAME = os.getenv("PHOENIX_PROJECT_NAME", "little-agent-lab")
MAX_TEXT = 20000

_tracer = trace.get_tracer("little-agent-lab")


def setup() -> bool:
    global _tracer
    if not PHOENIX_ENDPOINT:
        return False
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({
        "service.name": "little-agent-lab-api",
        "openinference.project.name": PROJECT_NAME,
    }))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{PHOENIX_ENDPOINT}/v1/traces")))
    _tracer = provider.get_tracer("little-agent-lab")
    print(f"Tracing to Phoenix at {PHOENIX_ENDPOINT} (project {PROJECT_NAME})")
    return True


def _clip(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, default=str)
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "…[truncated]"


def start(name: str, kind: str, parent: Span | None = None, input_value=None,
          start_time: int | None = None, **attributes) -> Span:
    """start_time (ns since epoch) lets a span be recorded after the fact with its real start."""
    context = trace.set_span_in_context(parent) if parent is not None else None
    span = _tracer.start_span(name, context=context, start_time=start_time)
    span.set_attribute("openinference.span.kind", kind)
    if input_value is not None:
        span.set_attribute("input.value", _clip(input_value))
    for key, value in attributes.items():
        if value is not None:
            span.set_attribute(key, value if isinstance(value, (str, int, float, bool)) else _clip(value))
    return span


def finish(span: Span, output=None, error: BaseException | str | None = None) -> None:
    if output is not None:
        span.set_attribute("output.value", _clip(output))
    if error is not None:
        span.set_status(Status(StatusCode.ERROR, str(error)[:500]))
        if isinstance(error, BaseException):
            span.record_exception(error)
    span.end()


def set_llm(span: Span, model: str, messages: list[dict], output: str | None = None,
            stats: dict | None = None) -> None:
    span.set_attribute("llm.model_name", model)
    span.set_attribute("llm.provider", "ollama")
    for i, message in enumerate(messages):
        span.set_attribute(f"llm.input_messages.{i}.message.role", message.get("role", ""))
        span.set_attribute(f"llm.input_messages.{i}.message.content", _clip(message.get("content", "")))
    if output is not None:
        span.set_attribute("llm.output_messages.0.message.role", "assistant")
        span.set_attribute("llm.output_messages.0.message.content", _clip(output))
    if stats:
        prompt, completion = stats.get("prompt_eval_count"), stats.get("eval_count")
        if prompt is not None:
            span.set_attribute("llm.token_count.prompt", int(prompt))
        if completion is not None:
            span.set_attribute("llm.token_count.completion", int(completion))
        if prompt is not None and completion is not None:
            span.set_attribute("llm.token_count.total", int(prompt) + int(completion))


def set_documents(span: Span, prefix: str, passages) -> None:
    """prefix: "retrieval.documents" or "reranker.output_documents"."""
    for i, p in enumerate(passages):
        score = p.rerank_score if prefix.startswith("reranker") and p.rerank_score is not None else p.score
        span.set_attribute(f"{prefix}.{i}.document.id", f"doc-{p.document_id}-page-{p.page}-chunk-{p.chunk_index}")
        span.set_attribute(f"{prefix}.{i}.document.content", _clip(p.text))
        span.set_attribute(f"{prefix}.{i}.document.score", float(score))
        span.set_attribute(f"{prefix}.{i}.document.metadata",
                           json.dumps({"document_id": p.document_id, "page": p.page,
                                       "matched_by": sorted(set(p.matched_by))}))
