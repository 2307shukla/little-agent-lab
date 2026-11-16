"use client";

import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";

const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
type DocumentResult = {
  document_id: number;
  filename: string;
  status: string;
  summary?: string | null;
  error?: string | null;
};
type DocumentRow = {
  document_id: number;
  filename: string;
  status: string;
  created_at: string;
  processed_at?: string | null;
};
type Source = { document_id: number; filename: string; page: number; excerpt: string; matched_by: string[] };
type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  reasoning?: string | null;
  sources?: Source[];
  searchQuery?: string | null;
  tool?: string | null;
  pending?: boolean;
  error?: string;
};
type SessionRow = { session_id: string; title: string; updated_at: string };

let localId = 0;
const nextId = () => `local-${++localId}`;

/** Parse a fetch() body as Server-Sent Events, calling onEvent for each complete event. */
async function readEventStream(response: Response, onEvent: (event: string, data: any) => void) {
  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let event = "message";
      const dataLines: string[] = [];
      for (const line of raw.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
      }
      if (dataLines.length) onEvent(event, JSON.parse(dataLines.join("\n")));
      boundary = buffer.indexOf("\n\n");
    }
  }
}

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<"idle" | "uploading" | "processing" | "done" | "error">("idle");
  const [result, setResult] = useState<DocumentResult | null>(null);
  const [documents, setDocuments] = useState<DocumentRow[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [askError, setAskError] = useState("");
  const [asking, setAsking] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const activeDocumentRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const threadEndRef = useRef<HTMLDivElement>(null);

  useEffect(() => { threadEndRef.current?.scrollIntoView({ block: "nearest" }); }, [messages]);

  const resetChat = useCallback(() => {
    abortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    setSessions([]);
    setAskError("");
  }, []);

  const loadSession = useCallback(async (id: string) => {
    const response = await fetch(`${API}/sessions/${id}/messages`);
    if (!response.ok) return;
    const rows = await response.json();
    setSessionId(id);
    setAskError("");
    setMessages(rows.map((row: any) => ({ id: String(row.id), role: row.role, content: row.content, reasoning: row.reasoning, sources: row.sources })));
  }, []);

  const loadSessions = useCallback(async (documentId: number, openLatest: boolean) => {
    try {
      const response = await fetch(`${API}/documents/${documentId}/sessions`);
      if (!response.ok) return;
      const rows: SessionRow[] = await response.json();
      if (activeDocumentRef.current !== documentId) return;
      setSessions(rows);
      if (openLatest && rows.length) await loadSession(rows[0].session_id);
    } catch {
      // Chat history is optional; asking still works without it.
    }
  }, [loadSession]);

  const refreshDocuments = useCallback(async () => {
    try {
      const response = await fetch(`${API}/documents`);
      if (response.ok) {
        const rows: DocumentRow[] = await response.json();
        setDocuments(rows);
        return rows;
      }
    } catch {
      // Keep the upload workflow available if the history request fails.
    }
    return [] as DocumentRow[];
  }, []);

  function selectFile(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files?.[0] ?? null;
    setFile(selected);
    activeDocumentRef.current = null;
    setSelectedId(null);
    setResult(null);
    setError("");
    setPhase("idle");
    resetChat();
  }

  const openDocument = useCallback(async (documentId: number) => {
    activeDocumentRef.current = documentId;
    try {
      const response = await fetch(`${API}/documents/${documentId}`);
      const document = await response.json();
      if (!response.ok) throw new Error(document.detail ?? "Could not load this document.");
      if (activeDocumentRef.current !== documentId) return;
      setSelectedId(documentId);
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
      setResult(document);
      setError(document.error ?? "");
      setPhase(document.status === "completed" ? "done" : document.status === "failed" ? "error" : document.status === "processing" ? "processing" : "idle");
      resetChat();
      if (document.status === "completed") void loadSessions(documentId, true);
      if (document.status === "processing") {
        for (let attempt = 0; attempt < 180; attempt++) {
          await new Promise((resolve) => window.setTimeout(resolve, 2000));
          if (activeDocumentRef.current !== documentId) return;
          const statusResponse = await fetch(`${API}/documents/${documentId}`);
          const status = await statusResponse.json();
          if (!statusResponse.ok) throw new Error(status.detail ?? "Could not check processing status.");
          if (activeDocumentRef.current !== documentId) return;
          setResult(status);
          if (status.status === "completed") {
            setPhase("done");
            await refreshDocuments();
            return;
          }
          if (status.status === "failed") {
            setError(status.error ?? "Document processing failed.");
            setPhase("error");
            await refreshDocuments();
            return;
          }
        }
        if (activeDocumentRef.current === documentId) {
          setError("Processing is taking longer than expected. You can check this document again in Recent documents.");
          setPhase("error");
        }
      }
    } catch (cause) {
      if (activeDocumentRef.current !== documentId) return;
      setError(cause instanceof Error ? cause.message : "Could not load this document.");
      setPhase("error");
    }
  }, [refreshDocuments, resetChat, loadSessions]);

  useEffect(() => {
    let active = true;
    void refreshDocuments().then((rows) => {
      const latest = rows.find((row) => row.status === "completed");
      if (active && latest) void openDocument(latest.document_id);
    });
    return () => { active = false; };
  }, [openDocument, refreshDocuments]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    setError("");
    setResult(null);
    setSelectedId(null);
    activeDocumentRef.current = null;
    resetChat();
    setPhase("uploading");
    try {
      const body = new FormData();
      body.append("file", file);
      const upload = await fetch(`${API}/upload/`, { method: "POST", body });
      const uploaded = await upload.json();
      if (!upload.ok) throw new Error(uploaded.detail ?? "Upload failed. Please try again.");
      setSelectedId(uploaded.document_id);
      activeDocumentRef.current = uploaded.document_id;
      setPhase("processing");
      const process = await fetch(`${API}/process/${uploaded.document_id}`, { method: "POST" });
      const queued = await process.json();
      if (!process.ok) throw new Error(queued.detail ?? "Could not start document processing.");
      let processed: DocumentResult | null = null;
      for (let attempt = 0; attempt < 180; attempt++) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        const statusResponse = await fetch(`${API}/documents/${uploaded.document_id}`);
        const status = await statusResponse.json();
        if (!statusResponse.ok) throw new Error(status.detail ?? "Could not check processing status.");
        if (status.status === "completed") {
          processed = status as DocumentResult;
          break;
        }
        if (status.status === "failed") throw new Error(status.error ?? "Document processing failed.");
      }
      if (!processed) throw new Error("Processing is taking longer than expected. Check this document again in Recent documents.");
      setResult(processed);
      setPhase("done");
      await refreshDocuments();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Something went wrong.");
      setPhase("error");
      await refreshDocuments();
    }
  }

  async function askQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = question.trim();
    if (!selectedId || !text || asking) return;
    const documentId = selectedId;
    const assistantId = nextId();
    const update = (patch: (message: ChatMessage) => ChatMessage) =>
      setMessages((all) => all.map((m) => (m.id === assistantId ? patch(m) : m)));

    setAsking(true);
    setAskError("");
    setQuestion("");
    setMessages((all) => [...all,
      { id: nextId(), role: "user", content: text },
      { id: assistantId, role: "assistant", content: "", reasoning: "", pending: true }]);

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await fetch(`${API}/documents/${documentId}/ask/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, session_id: sessionId }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.detail ?? "Could not answer this question.");
      }
      await readEventStream(response, (event, data) => {
        if (event === "meta") {
          setSessionId(data.session_id);
          update((m) => ({ ...m, sources: data.sources, searchQuery: data.search_query, tool: data.tool }));
        } else if (event === "thought") {
          update((m) => ({ ...m, reasoning: (m.reasoning ?? "") + data.text }));
        } else if (event === "token") {
          update((m) => ({ ...m, content: m.content + data.text }));
        } else if (event === "error") {
          update((m) => ({ ...m, error: data.detail ?? "Could not answer this question." }));
        }
      });
      update((m) => ({ ...m, pending: false, content: m.content.trim() }));
      if (activeDocumentRef.current === documentId) void loadSessions(documentId, false);
    } catch (cause) {
      const stopped = controller.signal.aborted;
      update((m) => ({ ...m, pending: false, error: stopped ? undefined : (cause instanceof Error ? cause.message : "Could not answer this question."), content: m.content + (stopped ? " [stopped]" : "") }));
    } finally {
      abortRef.current = null;
      setAsking(false);
    }
  }

  function newChat() {
    abortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    setAskError("");
  }

  async function retryProcessing() {
    if (!selectedId || busy) return;
    setError("");
    setPhase("processing");
    try {
      const response = await fetch(`${API}/process/${selectedId}`, { method: "POST" });
      const queued = await response.json();
      if (!response.ok) throw new Error(queued.detail ?? "Could not retry document processing.");
      for (let attempt = 0; attempt < 180; attempt++) {
        await new Promise((resolve) => window.setTimeout(resolve, 2000));
        const statusResponse = await fetch(`${API}/documents/${selectedId}`);
        const document = await statusResponse.json();
        if (!statusResponse.ok) throw new Error(document.detail ?? "Could not check processing status.");
        if (document.status === "completed") {
          setResult(document);
          setPhase("done");
          await refreshDocuments();
          return;
        }
        if (document.status === "failed") throw new Error(document.error ?? "Document processing failed.");
      }
      throw new Error("Processing is taking longer than expected. Check this document again in Recent documents.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not retry document processing.");
      setPhase("error");
      await refreshDocuments();
      if (selectedId) await openDocument(selectedId);
    }
  }

  const busy = phase === "uploading" || phase === "processing";
  return (
    <main className="shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="Little Agent Lab home"><span className="brand-mark">L</span><span>little agent lab</span></a>
        <span className="local-badge"><i /> LOCAL WORKSPACE</span>
      </header>
      <section className="intro">
        <div className="eyebrow"><span>01</span> DOCUMENT EXPERIMENT</div>
        <h1>Give a document<br /><em>a little intelligence.</em></h1>
        <p className="lead">Upload a PDF, get a local summary, then ask questions and check the cited pages.</p>
      </section>
      <section className="workspace" aria-label="PDF summarization">
        <div className="panel upload-panel">
          <div className="panel-heading"><div><span className="step">STEP 01</span><h2>Add a document</h2></div><span className="file-kind">PDF · MAX 20 MB</span></div>
          <form onSubmit={submit}>
            <input ref={inputRef} className="file-input" type="file" accept="application/pdf,.pdf" onChange={selectFile} aria-label="Choose a PDF" />
            <button className={`dropzone ${file ? "has-file" : ""}`} type="button" onClick={() => inputRef.current?.click()} disabled={busy}>
              <span className="upload-icon">↑</span>
              <span className="drop-title">{file ? file.name : "Choose a PDF to get started"}</span>
              <span className="drop-hint">{file ? `${(file.size / (1024 * 1024)).toFixed(2)} MB · Select another file` : "Select a file from your computer"}</span>
            </button>
            <button className="submit" type="submit" disabled={!file || busy}>
              {phase === "uploading" ? "Uploading…" : phase === "processing" ? "Reading and indexing…" : "Upload and prepare document"}
              {!busy && <span aria-hidden="true">↗</span>}
            </button>
          </form>
          <p className="privacy-note"><span>⌑</span> Local Ollama summaries and embeddings. No paid API is used.</p>
        </div>
        <div className="panel result-panel" aria-live="polite">
          <div className="panel-heading"><div><span className="step">STEP 02</span><h2>Your document</h2></div>{result?.status === "completed" && <span className="status-pill">READY</span>}</div>
          {busy ? (
            <div className="progress-state"><span className="spinner" /><div><strong>{phase === "uploading" ? "Uploading your PDF" : "Preparing document search"}</strong><p>{phase === "uploading" ? "Saving the document to your local workspace." : "Extracting pages, creating embeddings, and generating a summary."}</p></div></div>
          ) : result?.status === "completed" ? (
            <div className="summary"><div className="result-meta"><span>{result.filename}</span><span>DOC #{result.document_id}</span></div><p>{result.summary}</p><div className="completed"><span>✓</span> Summary and page chunks saved locally</div></div>
          ) : phase === "error" ? (
            <div className="error-state"><strong>We couldn’t finish this run.</strong><p>{error}</p><span>Your uploaded document is still available. Check the API, Ollama, and Qdrant before retrying.</span>{result?.status === "failed" && selectedId && <button className="ask-button" type="button" onClick={() => void retryProcessing()}>Retry processing <span aria-hidden="true">↻</span></button>}</div>
          ) : result ? (
            <div className="empty-state"><span className="spark">◷</span><strong>Document {result.status}</strong><p>This document does not have a saved summary yet.</p></div>
          ) : (
            <div className="empty-state"><span className="spark">✳</span><strong>Select a document to begin</strong><p>Choose a PDF to upload or reopen a saved document from your workspace.</p></div>
          )}
        </div>
      </section>
      {result?.status === "completed" && selectedId && (
        <section className="panel ask-panel" aria-label="Ask this document">
          <div className="panel-heading">
            <div><span className="step">STEP 03 · DEEP READER</span><h2>Chat with this document</h2></div>
            <div className="chat-controls">
              {sessions.length > 0 && (
                <select aria-label="Previous chats" value={sessionId ?? ""} onChange={(event) => event.target.value ? void loadSession(event.target.value) : newChat()} disabled={asking}>
                  <option value="">New chat</option>
                  {sessions.map((s) => <option key={s.session_id} value={s.session_id}>{s.title}</option>)}
                </select>
              )}
              <button className="ghost-button" type="button" onClick={newChat} disabled={asking || (!sessionId && messages.length === 0)}>+ New chat</button>
            </div>
          </div>
          <div className="thread" aria-live="polite">
            {messages.length === 0 && <p className="thread-empty">Ask anything about this document. Follow-up questions remember the conversation.</p>}
            {messages.map((m) => m.role === "user" ? (
              <div className="bubble user" key={m.id}>{m.content}</div>
            ) : (
              <div className="bubble assistant" key={m.id}>
                {(m.tool || (m.searchQuery && m.pending)) && (
                  <div className="trace">{m.tool ? `Used tool: ${m.tool}` : `Searching: “${m.searchQuery}”`}</div>
                )}
                {m.reasoning ? (
                  <details className="reasoning" open={m.pending && !m.content}>
                    <summary>{m.pending && !m.content ? "Thinking…" : "Reasoning"}</summary>
                    <p>{m.reasoning.trim()}</p>
                  </details>
                ) : null}
                {m.content ? <p className="answer-text">{m.content}{m.pending && <span className="caret" />}</p>
                  : m.pending && !m.reasoning ? <div className="answer-loading"><span className="spinner" /><span>Finding relevant pages…</span></div> : null}
                {m.error && <p className="ask-error" role="alert">{m.error}</p>}
                {!!m.sources?.length && (
                  <div className="source-badges">
                    {m.sources.map((s, i) => (
                      <a className="source-badge" key={`${s.page}-${i}`} href={`${API}/documents/${s.document_id}/file#page=${s.page}`} target="_blank" rel="noreferrer" title={`${s.excerpt}${s.excerpt.length >= 240 ? "…" : ""}\n\nMatched by: ${s.matched_by.join(" + ")}`}>
                        <span className="badge-page">p.{s.page}</span><span className="badge-file">{s.filename}</span>
                      </a>
                    ))}
                  </div>
                )}
              </div>
            ))}
            <div ref={threadEndRef} />
          </div>
          <form className="question-form" onSubmit={askQuestion}>
            <label className="question-label" htmlFor="document-question">{messages.length ? "Ask a follow-up" : "What would you like to know?"}</label>
            <div className="question-row">
              <input id="document-question" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="e.g. What is the total amount due?" maxLength={1000} autoComplete="off" />
              {asking
                ? <button className="ask-button stop" type="button" onClick={() => abortRef.current?.abort()}>Stop<span aria-hidden="true">■</span></button>
                : <button className="ask-button" type="submit" disabled={!question.trim()}>Send<span aria-hidden="true">↗</span></button>}
            </div>
          </form>
          {askError && <p className="ask-error" role="alert">{askError}</p>}
        </section>
      )}
      <section className="panel history-panel">
        <div className="panel-heading"><div><span className="step">YOUR WORKSPACE</span><h2>Recent documents</h2></div><span className="file-kind">{documents.length} SAVED</span></div>
        {documents.length === 0 ? <p className="history-empty">Uploaded documents will appear here.</p> : (
          <div className="history-list">
            {documents.map((document) => (
              <button className={`history-row ${selectedId === document.document_id ? "selected" : ""}`} key={document.document_id} type="button" onClick={() => void openDocument(document.document_id)}>
                <span className="doc-icon">PDF</span>
                <span className="doc-info"><strong>{document.filename}</strong><small>#{document.document_id} · {new Date(document.created_at).toISOString().replace("T", " ").slice(0, 16)} UTC</small></span>
                <span className={`doc-status ${document.status}`}>{document.status}</span>
                <span className="row-arrow" aria-hidden="true">↗</span>
              </button>
            ))}
          </div>
        )}
      </section>
      <footer><span>LITTLE AGENT LAB</span><span>Local tools. Small experiments. Useful results.</span></footer>
    </main>
  );
}
