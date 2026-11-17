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
type Source = { document_id: number | null; filename: string | null; page: number | null; excerpt: string; matched_by: string[]; kind?: string; url?: string; title?: string; web_index?: number };
type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  reasoning?: string | null;
  sources?: Source[];
  searchQuery?: string | null;
  tool?: string | null;
  cached?: boolean;
  web?: boolean;
  pending?: boolean;
  error?: string;
};
type SessionRow = { session_id: string; title: string; updated_at: string; document_ids?: number[] | null };
type ChatScope = "document" | "workspace";
type DatasetRow = { dataset_id: number; filename: string; rows: number };
type DatasetDetail = DatasetRow & { columns: { name: string; dtype: string }[] };
type AnalysisResult = { kind: string; rows?: number; columns?: string[]; data: any; text: string };
type Analysis = { id: string; question: string; answer?: string; code?: string; result?: AnalysisResult; attempts?: number; error?: string; pending?: boolean };
type Entity = { name: string; type: string; detail?: string };
type TimelineEvent = { date: string; event: string; page?: number | null };
type Insights = {
  document_id: number;
  status: "missing" | "pending" | "running" | "completed" | "failed";
  executive_summary?: string | null;
  entities?: Entity[];
  timeline?: TimelineEvent[];
  error?: string | null;
};
const ENTITY_LABELS: Record<string, string> = {
  person: "People", organization: "Organizations", location: "Places", amount: "Amounts",
  date: "Dates", product: "Products", identifier: "Identifiers", other: "Other",
};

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
  // "document": chat with the selected PDF. "workspace": ask across several PDFs at once.
  const [chatScope, setChatScope] = useState<ChatScope>("document");
  const [workspaceIds, setWorkspaceIds] = useState<number[] | null>(null); // null = all processed documents
  const chatScopeRef = useRef<ChatScope>("document");
  const [askError, setAskError] = useState("");
  const [asking, setAsking] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const activeDocumentRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const threadEndRef = useRef<HTMLDivElement>(null);

  const [insights, setInsights] = useState<Insights | null>(null);
  const [datasets, setDatasets] = useState<DatasetRow[]>([]);
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [dataQuestion, setDataQuestion] = useState("");
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [dataBusy, setDataBusy] = useState(false);
  const [dataError, setDataError] = useState("");
  const dataInputRef = useRef<HTMLInputElement>(null);

  const openDataset = useCallback(async (datasetId: number) => {
    const response = await fetch(`${API}/datasets/${datasetId}`);
    if (!response.ok) return;
    setDataset(await response.json());
    setAnalyses([]);
    setDataError("");
  }, []);

  useEffect(() => {
    fetch(`${API}/datasets`).then((r) => (r.ok ? r.json() : [])).then((rows: DatasetRow[]) => {
      setDatasets(rows);
      if (rows.length) void openDataset(rows[0].dataset_id);
    }).catch(() => setDatasets([]));
  }, [openDataset]);

  async function uploadDataset(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = "";
    if (!chosen) return;
    setDataBusy(true);
    setDataError("");
    try {
      const body = new FormData();
      body.append("file", chosen);
      const response = await fetch(`${API}/datasets`, { method: "POST", body });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "Could not read this file.");
      setDatasets((rows) => [payload, ...rows]);
      setDataset(payload);
      setAnalyses([]);
    } catch (cause) {
      setDataError(cause instanceof Error ? cause.message : "Could not read this file.");
    } finally {
      setDataBusy(false);
    }
  }

  async function askDataset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = dataQuestion.trim();
    if (!dataset || !text || dataBusy) return;
    const id = nextId();
    setDataBusy(true);
    setDataError("");
    setDataQuestion("");
    setAnalyses((rows) => [{ id, question: text, pending: true }, ...rows]);
    const update = (patch: Partial<Analysis>) => setAnalyses((rows) => rows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
    try {
      const response = await fetch(`${API}/datasets/${dataset.dataset_id}/ask`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: text }),
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : payload.detail?.message;
        throw new Error(detail ?? "Could not analyse this question.");
      }
      update({ pending: false, answer: payload.answer, code: payload.code, result: payload.result, attempts: payload.attempts });
    } catch (cause) {
      update({ pending: false, error: cause instanceof Error ? cause.message : "Could not analyse this question." });
    } finally {
      setDataBusy(false);
    }
  }
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [webAvailable, setWebAvailable] = useState(false);
  const [allowWeb, setAllowWeb] = useState(false); // off by default: web search sends the question outside this machine

  // Web search is optional (`docker compose --profile web up -d`); check like voice.
  useEffect(() => {
    const check = () => fetch(`${API}/web/status`).then((r) => r.json())
      .then((s) => { setWebAvailable(Boolean(s.running)); if (!s.running) setAllowWeb(false); }).catch(() => setWebAvailable(false));
    void check();
    const timer = window.setInterval(check, 30000);
    return () => window.clearInterval(timer);
  }, []);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [speakingId, setSpeakingId] = useState<string | null>(null);
  const [voiceError, setVoiceError] = useState("");
  const recorderRef = useRef<MediaRecorder | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  // Voice is optional (`docker compose --profile voice up -d`). Re-check periodically so the
  // buttons appear when it is started and disappear when it is stopped.
  useEffect(() => {
    const check = () => fetch(`${API}/voice/status`).then((r) => r.json())
      .then((s) => setVoiceEnabled(Boolean(s.enabled && s.ready))).catch(() => setVoiceEnabled(false));
    void check();
    const timer = window.setInterval(check, 30000);
    return () => window.clearInterval(timer);
  }, []);

  function stopSpeaking() {
    audioRef.current?.pause();
    audioRef.current = null;
    setSpeakingId(null);
  }

  async function speak(messageId: string, text: string) {
    if (speakingId === messageId) { stopSpeaking(); return; }
    stopSpeaking();
    setVoiceError("");
    setSpeakingId(messageId);
    try {
      const response = await fetch(`${API}/voice/speak`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
      });
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? "Could not read this answer aloud.");
      const url = URL.createObjectURL(await response.blob());
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => { URL.revokeObjectURL(url); setSpeakingId((id) => (id === messageId ? null : id)); };
      await audio.play();
    } catch (cause) {
      setSpeakingId(null);
      setVoiceError(cause instanceof Error ? cause.message : "Could not read this answer aloud.");
    }
  }

  async function toggleRecording() {
    setVoiceError("");
    if (recording) { recorderRef.current?.stop(); return; }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setVoiceError("Microphone access was blocked. Allow it in the browser to ask by voice.");
      return;
    }
    const chunks: Blob[] = [];
    const recorder = new MediaRecorder(stream);
    recorderRef.current = recorder;
    recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    recorder.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      setRecording(false);
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      if (!blob.size) return;
      setTranscribing(true);
      try {
        const body = new FormData();
        body.append("audio", blob, "question.webm");
        const response = await fetch(`${API}/voice/transcribe`, { method: "POST", body });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.detail ?? "Could not transcribe the recording.");
        const text = String(payload.text ?? "").trim();
        if (!text) throw new Error("I didn't catch that. Try again a little closer to the microphone.");
        setQuestion(text);
        await sendQuestion(text, true);
      } catch (cause) {
        setVoiceError(cause instanceof Error ? cause.message : "Could not transcribe the recording.");
      } finally {
        setTranscribing(false);
      }
    };
    recorder.start();
    setRecording(true);
  }

  useEffect(() => { threadEndRef.current?.scrollIntoView({ block: "nearest" }); }, [messages]);

  // Insights are generated by the background worker; poll while they are on their way.
  const insightsDocument = result?.status === "completed" ? selectedId : null;
  useEffect(() => {
    setInsights(null);
    if (!insightsDocument) return;
    let active = true;
    let timer: number | undefined;
    const load = async () => {
      try {
        const response = await fetch(`${API}/documents/${insightsDocument}/insights`);
        if (!response.ok || !active) return;
        const data: Insights = await response.json();
        setInsights(data);
        if (data.status === "pending" || data.status === "running") timer = window.setTimeout(load, 3000);
      } catch {
        if (active) timer = window.setTimeout(load, 5000);
      }
    };
    void load();
    return () => { active = false; window.clearTimeout(timer); };
  }, [insightsDocument]);

  async function regenerateInsights() {
    if (!insightsDocument) return;
    const response = await fetch(`${API}/documents/${insightsDocument}/insights`, { method: "POST" });
    if (response.ok) {
      setInsights(await response.json());
      const documentId = insightsDocument;
      const poll = async () => {
        const r = await fetch(`${API}/documents/${documentId}/insights`);
        if (!r.ok) return;
        const data: Insights = await r.json();
        setInsights(data);
        if (data.status === "pending" || data.status === "running") window.setTimeout(poll, 3000);
      };
      window.setTimeout(poll, 3000);
    }
  }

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

  const loadSessions = useCallback(async (target: number | "workspace", openLatest: boolean) => {
    try {
      const response = await fetch(target === "workspace" ? `${API}/workspace/sessions` : `${API}/documents/${target}/sessions`);
      if (!response.ok) return;
      const rows: SessionRow[] = await response.json();
      if (target === "workspace" ? chatScopeRef.current !== "workspace"
        : chatScopeRef.current !== "document" || activeDocumentRef.current !== target) return;
      setSessions(rows);
      if (openLatest && rows.length) {
        if (target === "workspace") setWorkspaceIds(rows[0].document_ids ?? null);
        await loadSession(rows[0].session_id);
      }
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
      chatScopeRef.current = "document";
      setChatScope("document");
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
    await sendQuestion(question, false);
  }

  async function sendQuestion(rawText: string, spoken: boolean) {
    const text = rawText.trim();
    const workspace = chatScope === "workspace";
    if (!text || asking || (!workspace && !selectedId)) return;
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
      const response = await fetch(workspace ? `${API}/ask/stream` : `${API}/documents/${documentId}/ask/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(workspace
          ? { question: text, session_id: sessionId, document_ids: sessionId ? undefined : workspaceIds, allow_web: allowWeb }
          : { question: text, session_id: sessionId, allow_web: allowWeb }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.detail ?? "Could not answer this question.");
      }
      await readEventStream(response, (event, data) => {
        if (event === "meta") {
          setSessionId(data.session_id);
          update((m) => ({ ...m, sources: data.sources, searchQuery: data.search_query, tool: data.tool, cached: data.cached, web: data.web }));
        } else if (event === "thought") {
          update((m) => ({ ...m, reasoning: (m.reasoning ?? "") + data.text }));
        } else if (event === "token") {
          update((m) => ({ ...m, content: m.content + data.text }));
        } else if (event === "error") {
          update((m) => ({ ...m, error: data.detail ?? "Could not answer this question." }));
        }
      });
      let finalText = "";
      update((m) => { finalText = m.content.trim(); return { ...m, pending: false, content: finalText }; });
      // A spoken question gets a spoken answer.
      if (spoken && finalText) window.setTimeout(() => void speak(assistantId, finalText), 0);
      if (workspace) void loadSessions("workspace", false);
      else if (documentId && activeDocumentRef.current === documentId) void loadSessions(documentId, false);
    } catch (cause) {
      const stopped = controller.signal.aborted;
      update((m) => ({ ...m, pending: false, error: stopped ? undefined : (cause instanceof Error ? cause.message : "Could not answer this question."), content: m.content + (stopped ? " [stopped]" : "") }));
    } finally {
      abortRef.current = null;
      setAsking(false);
    }
  }

  async function renameDocument(documentId: number, current: string) {
    const name = window.prompt("Rename document", current)?.trim();
    if (!name || name === current) return;
    const response = await fetch(`${API}/documents/${documentId}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ filename: name }),
    });
    if (!response.ok) { window.alert((await response.json().catch(() => ({}))).detail ?? "Could not rename the document."); return; }
    const updated = await response.json();
    setDocuments((rows) => rows.map((row) => (row.document_id === documentId ? { ...row, filename: updated.filename } : row)));
    if (selectedId === documentId) setResult((r) => (r ? { ...r, filename: updated.filename } : r));
  }

  async function deleteDocument(documentId: number, name: string) {
    if (!window.confirm(`Delete "${name}"?\n\nThis removes the PDF, its search index, insights and its chats. It cannot be undone.`)) return;
    const response = await fetch(`${API}/documents/${documentId}`, { method: "DELETE" });
    if (!response.ok && response.status !== 404) {
      window.alert((await response.json().catch(() => ({}))).detail ?? "Could not delete the document.");
      return;
    }
    setDocuments((rows) => rows.filter((row) => row.document_id !== documentId));
    setWorkspaceIds((ids) => (ids ? ids.filter((id) => id !== documentId) : ids));
    if (selectedId === documentId) {
      activeDocumentRef.current = null;
      setSelectedId(null);
      setResult(null);
      setPhase("idle");
      resetChat();
    }
  }

  async function renameDataset() {
    if (!dataset) return;
    const name = window.prompt("Rename spreadsheet", dataset.filename)?.trim();
    if (!name || name === dataset.filename) return;
    const response = await fetch(`${API}/datasets/${dataset.dataset_id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ filename: name }),
    });
    if (!response.ok) { setDataError("Could not rename the spreadsheet."); return; }
    const updated = await response.json();
    setDataset(updated);
    setDatasets((rows) => rows.map((row) => (row.dataset_id === updated.dataset_id ? { ...row, filename: updated.filename } : row)));
  }

  async function deleteDataset() {
    if (!dataset || !window.confirm(`Delete "${dataset.filename}"? This cannot be undone.`)) return;
    const response = await fetch(`${API}/datasets/${dataset.dataset_id}`, { method: "DELETE" });
    if (!response.ok && response.status !== 404) { setDataError("Could not delete the spreadsheet."); return; }
    const remaining = datasets.filter((row) => row.dataset_id !== dataset.dataset_id);
    setDatasets(remaining);
    setAnalyses([]);
    setDataset(null);
    if (remaining.length) void openDataset(remaining[0].dataset_id);
  }

  function newChat() {
    abortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    setAskError("");
  }

  function switchScope(scope: ChatScope) {
    if (scope === chatScope) return;
    resetChat();
    chatScopeRef.current = scope;
    setChatScope(scope);
    if (scope === "workspace") {
      setWorkspaceIds(null);
      void loadSessions("workspace", true);
    } else if (selectedId && result?.status === "completed") {
      void loadSessions(selectedId, true);
    }
  }

  function toggleWorkspaceDocument(documentId: number) {
    const all = completedDocuments.map((d) => d.document_id);
    const current = workspaceIds ?? all;
    const next = current.includes(documentId) ? current.filter((id) => id !== documentId) : [...current, documentId];
    if (next.length === 0) return; // keep at least one document
    setWorkspaceIds(next.length === all.length ? null : next);
  }

  function selectSession(id: string) {
    if (!id) { newChat(); return; }
    if (chatScope === "workspace") setWorkspaceIds(sessions.find((row) => row.session_id === id)?.document_ids ?? null);
    void loadSession(id);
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
  const completedDocuments = documents.filter((d) => d.status === "completed");
  const documentChatReady = result?.status === "completed" && !!selectedId;
  const showChat = chatScope === "workspace" ? completedDocuments.length > 0 : documentChatReady;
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
      {result?.status === "completed" && selectedId && insights && (
        <section className="panel insights-panel" aria-label="Document insights" aria-live="polite">
          <div className="panel-heading">
            <div><span className="step">DEEP DIVE</span><h2>Document insights</h2></div>
            {(insights.status === "completed" || insights.status === "failed") && (
              <button className="ghost-button" type="button" onClick={() => void regenerateInsights()}>↻ Regenerate</button>
            )}
          </div>
          {insights.status === "pending" || insights.status === "running" || insights.status === "missing" ? (
            <div className="answer-loading"><span className="spinner" /><span>{insights.status === "running" ? "Reading the whole document for key facts, people and dates…" : "Queued for a background deep dive…"}</span></div>
          ) : insights.status === "failed" ? (
            <p className="ask-error" role="alert">{insights.error ?? "Insight generation failed."}</p>
          ) : (
            <div className="insights-grid">
              <div>
                <span className="step">EXECUTIVE SUMMARY</span>
                <p className="insight-summary">{insights.executive_summary}</p>
                {!!insights.entities?.length && (
                  <div className="entity-groups">
                    {Object.entries(insights.entities.reduce<Record<string, Entity[]>>((groups, entity) => {
                      (groups[entity.type] ??= []).push(entity);
                      return groups;
                    }, {})).map(([type, items]) => (
                      <div className="entity-group" key={type}>
                        <span className="step">{(ENTITY_LABELS[type] ?? type).toUpperCase()}</span>
                        <div className="entity-chips">
                          {items.map((entity) => <span className={`entity-chip ${entity.type}`} key={entity.name} title={entity.detail || undefined}>{entity.name}</span>)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <div>
                <span className="step">TIMELINE</span>
                {insights.timeline?.length ? (
                  <ol className="timeline">
                    {insights.timeline.map((item, index) => (
                      <li key={`${item.date}-${index}`}>
                        <span className="timeline-date">{item.date}</span>
                        <span className="timeline-event">{item.event}</span>
                        {item.page ? <a className="timeline-page" href={`${API}/documents/${selectedId}/file#page=${item.page}`} target="_blank" rel="noreferrer">p.{item.page}</a> : null}
                      </li>
                    ))}
                  </ol>
                ) : <p className="thread-empty">No dated events found in this document.</p>}
              </div>
            </div>
          )}
        </section>
      )}
      {showChat && (
        <section className="panel ask-panel" aria-label={chatScope === "workspace" ? "Ask across documents" : "Ask this document"}>
          <div className="panel-heading">
            <div>
              <span className="step">STEP 03 · DEEP READER</span>
              <h2>{chatScope === "workspace" ? "Ask across your documents" : "Chat with this document"}</h2>
              <div className="scope-toggle" role="tablist" aria-label="What to search">
                <button type="button" role="tab" aria-selected={chatScope === "document"} className={chatScope === "document" ? "active" : ""} onClick={() => switchScope("document")} disabled={asking || !documentChatReady}>This document</button>
                <button type="button" role="tab" aria-selected={chatScope === "workspace"} className={chatScope === "workspace" ? "active" : ""} onClick={() => switchScope("workspace")} disabled={asking}>All documents</button>
              </div>
            </div>
            <div className="chat-controls">
              {sessions.length > 0 && (
                <select aria-label="Previous chats" value={sessionId ?? ""} onChange={(event) => selectSession(event.target.value)} disabled={asking}>
                  <option value="">New chat</option>
                  {sessions.map((s) => <option key={s.session_id} value={s.session_id}>{s.title}</option>)}
                </select>
              )}
              <button className="ghost-button" type="button" onClick={newChat} disabled={asking || (!sessionId && messages.length === 0)}>+ New chat</button>
            </div>
          </div>
          {chatScope === "workspace" && (
            <div className="scope-docs">
              <span className="step">{sessionId ? "THIS CHAT SEARCHES" : "SEARCHING"} · {(workspaceIds ?? completedDocuments.map((d) => d.document_id)).length} OF {completedDocuments.length} DOCUMENTS</span>
              <div className="entity-chips">
                {completedDocuments.map((d) => {
                  const included = workspaceIds === null || workspaceIds.includes(d.document_id);
                  return (
                    <button type="button" key={d.document_id} className={`doc-chip ${included ? "on" : ""}`} onClick={() => toggleWorkspaceDocument(d.document_id)} disabled={asking || !!sessionId} aria-pressed={included} title={sessionId ? "Start a new chat to change which documents are searched" : undefined}>
                      {included ? "✓ " : ""}{d.filename}
                    </button>
                  );
                })}
              </div>
            </div>
          )}
          <div className="thread" aria-live="polite">
            {messages.length === 0 && <p className="thread-empty">{chatScope === "workspace" ? "Ask a question and every selected document is searched at once; answers cite the file and page." : "Ask anything about this document. Follow-up questions remember the conversation."}</p>}
            {messages.map((m) => m.role === "user" ? (
              <div className="bubble user" key={m.id}>{m.content}</div>
            ) : (
              <div className="bubble assistant" key={m.id}>
                {(m.web || m.cached || m.tool || (m.searchQuery && m.pending)) && (
                  <div className="trace">{m.web ? "🌐 Not in your documents, so this answer comes from web search" : m.cached ? "⚡ Instant answer from cache (same question asked before)" : m.tool ? `Used tool: ${m.tool}` : `Searching: “${m.searchQuery}”`}</div>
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
                {voiceEnabled && !m.pending && m.content && (
                  <button className={`speak-button ${speakingId === m.id ? "active" : ""}`} type="button" onClick={() => void speak(m.id, m.content)} aria-label={speakingId === m.id ? "Stop reading aloud" : "Read answer aloud"}>
                    {speakingId === m.id ? "■ Stop" : "🔊 Listen"}
                  </button>
                )}
                {!!m.sources?.length && (
                  <div className="source-badges">
                    {m.sources.map((s, i) => s.kind === "web" && s.url ? (
                      <a className="source-badge web" key={`web-${i}`} href={s.url} target="_blank" rel="noreferrer noopener" title={`${s.excerpt}\n\n${s.url}`}>
                        <span className="badge-page">🌐 {s.web_index}</span><span className="badge-file">{s.title}</span>
                      </a>
                    ) : (
                      <a className="source-badge" key={`${s.document_id}-${s.page}-${i}`} href={`${API}/documents/${s.document_id}/file#page=${s.page}`} target="_blank" rel="noreferrer" title={`${s.excerpt}${s.excerpt.length >= 240 ? "…" : ""}\n\nMatched by: ${s.matched_by.join(" + ")}`}>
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
              {voiceEnabled && (
                <button className={`mic-button ${recording ? "recording" : ""}`} type="button" onClick={() => void toggleRecording()} disabled={asking || transcribing} aria-label={recording ? "Stop recording" : "Ask by voice"} title={recording ? "Click to stop and send" : "Ask by voice"}>
                  {transcribing ? <span className="spinner small" /> : recording ? "■" : "🎙"}
                </button>
              )}
              {asking
                ? <button className="ask-button stop" type="button" onClick={() => abortRef.current?.abort()}>Stop<span aria-hidden="true">■</span></button>
                : <button className="ask-button" type="submit" disabled={!question.trim()}>Send<span aria-hidden="true">↗</span></button>}
            </div>
          </form>
          {webAvailable && (
            <label className="web-toggle" title="If your documents don't answer, search the web. This sends the question to public search engines.">
              <input type="checkbox" checked={allowWeb} onChange={(event) => setAllowWeb(event.target.checked)} disabled={asking} />
              🌐 Allow web search when the documents don't have the answer <span>(sends the question to search engines)</span>
            </label>
          )}
          {recording && <p className="voice-hint"><span className="rec-dot" /> Listening… click ■ to stop and send.</p>}
          {transcribing && <p className="voice-hint">Transcribing your question locally…</p>}
          {voiceError && <p className="ask-error" role="alert">{voiceError}</p>}
          {askError && <p className="ask-error" role="alert">{askError}</p>}
        </section>
      )}
      <section className="panel data-panel" aria-label="Spreadsheet analysis">
        <div className="panel-heading">
          <div><span className="step">DATA ANALYSIS</span><h2>Ask a spreadsheet</h2></div>
          <div className="chat-controls">
            <input ref={dataInputRef} className="file-input" type="file" accept=".csv,.tsv,.xlsx,.xlsm" onChange={(event) => void uploadDataset(event)} aria-label="Choose a CSV or Excel file" />
            <button className="ghost-button" type="button" onClick={() => dataInputRef.current?.click()} disabled={dataBusy}>↑ Upload CSV / Excel</button>
          </div>
        </div>
        <p className="thread-empty">Questions are answered by pandas code that runs in an isolated sandbox, so the numbers are computed, not guessed. The code is shown with every answer.</p>
        {datasets.length > 0 && (
          <div className="entity-chips dataset-chips">
            {datasets.map((row) => (
              <button type="button" key={row.dataset_id} className={`doc-chip ${dataset?.dataset_id === row.dataset_id ? "on" : ""}`} onClick={() => void openDataset(row.dataset_id)} disabled={dataBusy}>
                {row.filename} · {row.rows} rows
              </button>
            ))}
          </div>
        )}
        {dataset && (
          <>
            <p className="dataset-columns">
              <span className="step">COLUMNS</span> {dataset.columns.map((c) => c.name).join(" · ")}
              <span className="row-actions inline">
                <button type="button" className="icon-button" onClick={() => void renameDataset()} aria-label={`Rename ${dataset.filename}`} title="Rename">✎</button>
                <button type="button" className="icon-button danger" onClick={() => void deleteDataset()} aria-label={`Delete ${dataset.filename}`} title="Delete" disabled={dataBusy}>🗑</button>
              </span>
            </p>
            <form className="question-form" onSubmit={askDataset}>
              <div className="question-row">
                <input value={dataQuestion} onChange={(event) => setDataQuestion(event.target.value)} placeholder="e.g. Which region had the highest total revenue?" maxLength={1000} autoComplete="off" aria-label="Question about the spreadsheet" />
                <button className="ask-button" type="submit" disabled={!dataQuestion.trim() || dataBusy}>{dataBusy ? "Working…" : "Analyse"}<span aria-hidden="true">↗</span></button>
              </div>
            </form>
          </>
        )}
        {dataError && <p className="ask-error" role="alert">{dataError}</p>}
        <div className="analyses">
          {analyses.map((a) => (
            <div className="analysis" key={a.id}>
              <div className="bubble user">{a.question}</div>
              {a.pending ? (
                <div className="answer-loading"><span className="spinner" /><span>Writing pandas code and running it in the sandbox…</span></div>
              ) : a.error ? (
                <p className="ask-error" role="alert">{a.error}</p>
              ) : (
                <div className="bubble assistant">
                  <p className="answer-text">{a.answer}</p>
                  {a.result?.kind === "table" && Array.isArray(a.result.data) ? (
                    <div className="result-table-wrap">
                      <table className="result-table">
                        <thead><tr>{(a.result.columns ?? []).map((c) => <th key={c}>{c}</th>)}</tr></thead>
                        <tbody>{a.result.data.slice(0, 20).map((row: any[], i: number) => <tr key={i}>{row.map((cell, j) => <td key={j}>{String(cell ?? "")}</td>)}</tr>)}</tbody>
                      </table>
                      {(a.result.rows ?? 0) > 20 && <p className="thread-empty">Showing 20 of {a.result.rows} rows.</p>}
                    </div>
                  ) : a.result ? <p className="result-value"><span className="step">RESULT</span> {a.result.text}</p> : null}
                  <details className="reasoning"><summary>Show code{a.attempts && a.attempts > 1 ? ` (fixed after ${a.attempts - 1} failed attempt)` : ""}</summary><pre className="code-block">{a.code}</pre></details>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
      <section className="panel history-panel">
        <div className="panel-heading">
          <div><span className="step">YOUR WORKSPACE</span><h2>Recent documents</h2></div>
          <div className="chat-controls">
            {completedDocuments.length > 1 && <button className="ghost-button" type="button" onClick={() => { switchScope("workspace"); window.setTimeout(() => document.querySelector(".ask-panel")?.scrollIntoView({ behavior: "smooth" }), 50); }}>Ask across all ↗</button>}
            <span className="file-kind">{documents.length} SAVED</span>
          </div>
        </div>
        {documents.length === 0 ? <p className="history-empty">Uploaded documents will appear here.</p> : (
          <div className="history-list">
            {documents.map((document) => (
              <div className={`history-item ${selectedId === document.document_id ? "selected" : ""}`} key={document.document_id}>
                <button className={`history-row ${selectedId === document.document_id ? "selected" : ""}`} type="button" onClick={() => void openDocument(document.document_id)}>
                  <span className="doc-icon">PDF</span>
                  <span className="doc-info"><strong>{document.filename}</strong><small>#{document.document_id} · {new Date(document.created_at).toISOString().replace("T", " ").slice(0, 16)} UTC</small></span>
                  <span className={`doc-status ${document.status}`}>{document.status}</span>
                  <span className="row-arrow" aria-hidden="true">↗</span>
                </button>
                <span className="row-actions">
                  <button type="button" className="icon-button" onClick={() => void renameDocument(document.document_id, document.filename)} aria-label={`Rename ${document.filename}`} title="Rename">✎</button>
                  <button type="button" className="icon-button danger" onClick={() => void deleteDocument(document.document_id, document.filename)} aria-label={`Delete ${document.filename}`} title="Delete" disabled={document.status === "processing"}>🗑</button>
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
      <footer><span>LITTLE AGENT LAB</span><span>Local tools. Small experiments. Useful results.</span></footer>
    </main>
  );
}
