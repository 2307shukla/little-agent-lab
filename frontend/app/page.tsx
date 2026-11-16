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
type Citation = { page: number; excerpt: string };
type Answer = { question: string; answer: string; citations: Citation[] };

export default function Home() {
  const [file, setFile] = useState<File | null>(null);
  const [phase, setPhase] = useState<"idle" | "uploading" | "processing" | "done" | "error">("idle");
  const [result, setResult] = useState<DocumentResult | null>(null);
  const [documents, setDocuments] = useState<DocumentRow[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [askError, setAskError] = useState("");
  const [asking, setAsking] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const activeDocumentRef = useRef<number | null>(null);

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
    setAnswer(null);
    setAskError("");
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
      setAnswer(null);
      setAskError("");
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
  }, [refreshDocuments]);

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
    setAnswer(null);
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
    if (!selectedId || !question.trim() || asking) return;
    setAsking(true);
    setAnswer(null);
    setAskError("");
    try {
      const response = await fetch(`${API}/documents/${selectedId}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: question.trim() }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "Could not answer this question.");
      setAnswer(payload);
    } catch (cause) {
      setAskError(cause instanceof Error ? cause.message : "Could not answer this question.");
    } finally {
      setAsking(false);
    }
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
          <div className="panel-heading"><div><span className="step">STEP 03 · DEEP READER</span><h2>Ask this document</h2></div><span className="file-kind">CITED ANSWERS</span></div>
          <form className="question-form" onSubmit={askQuestion}>
            <label className="question-label" htmlFor="document-question">What would you like to know?</label>
            <div className="question-row"><input id="document-question" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="e.g. What is the total amount due?" maxLength={1000} /><button className="ask-button" type="submit" disabled={!question.trim() || asking}>{asking ? "Searching…" : "Ask question"}<span aria-hidden="true">↗</span></button></div>
          </form>
          {asking && <div className="answer-loading"><span className="spinner" /><span>Finding relevant pages and drafting an answer…</span></div>}
          {askError && <p className="ask-error" role="alert">{askError}</p>}
          {answer && <div className="answer-block" aria-live="polite"><span className="step">ANSWER</span><p>{answer.answer}</p><div className="citation-list"><span className="step">SOURCES</span>{answer.citations.map((citation, index) => <div className="citation" key={`${citation.page}-${index}`}><span>PAGE {citation.page}</span><p>{citation.excerpt}{citation.excerpt.length >= 240 ? "…" : ""}</p></div>)}</div></div>}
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
