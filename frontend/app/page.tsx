"use client";

import { ChangeEvent, FormEvent, useCallback, useEffect, useRef, useState } from "react";
import Markdown, { RunOutput } from "./Markdown";
import ResultChart, { chartPoints } from "./ResultChart";

const BUILD_API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
// Opened through the HTTPS gateway (e.g. from a phone): the API is on the same address under /api.
const API = typeof window !== "undefined" && window.location.protocol === "https:" ? "/api" : BUILD_API;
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
  tag_ids?: number[];
  collection_ids?: number[];
};
type Label = { id: number; name: string; document_count: number; description?: string | null };
type Analytics = {
  statistics: { total_documents: number; processed_documents: number; total_chats: number; total_messages: number; questions: number;
    memories: number; collections: number; tags: number };
  timeline: { date: string; questions: number }[];
  chats_by_kind: Record<string, number>;
  most_asked_documents: { document_id: number; filename: string; questions: number }[];
  feedback: { up: number; down: number };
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
  webError?: string | null;
  linkErrors?: string[] | null;   // pasted links (or the Google Sheet) that could not be read
  recalled?: number;              // exchanges recalled from earlier chats
  memorySaved?: string | null;
  analysis?: { code?: string; result?: AnalysisResult; attempts?: number; filename?: string } | null;
  at?: string;         // when it was sent (shown on hover and next to the answer's speed)
  pending?: boolean;
  error?: string;
  images?: string[];   // photo URLs (data: while sending, then /chat/images/...)
  model?: string;      // the model that wrote this answer
  switchedToVision?: boolean;
  serverId?: number;   // the stored message (needed for edit, regenerate and 👍/👎)
  feedback?: "up" | "down" | null;
  speed?: { tokens: number; tokens_per_second: number; seconds: number; load_seconds: number } | null;
};
type SendAction = { regenerate?: boolean; editId?: number };
type ChatModel = { name: string; vision: boolean; default: boolean; size_gb: number; parameters?: string | null };
type SessionRow = { session_id: string; title: string; updated_at: string; message_count?: number; document_ids?: number[] | null; model?: string | null; project_id?: number | null; pinned?: boolean; code_mode?: boolean };
type SavedPrompt = { id: number; title: string; text: string };
type PromptForm = { id?: number; title: string; text: string };
type ChatScope = "general" | "document" | "workspace";
type ChatTarget = number | "workspace" | "general";
type QueueItem = { id: string; name: string; kind: "pdf" | "sheet" | "other"; status: "waiting" | "uploading" | "queued" | "done" | "error"; message?: string };
type Theme = "system" | "light" | "dark";
const isPdf = (f: File) => f.name.toLowerCase().endsWith(".pdf");
const isSheet = (f: File) => /\.(csv|tsv|xlsx|xlsm)$/i.test(f.name);
const isImage = (f: File) => f.type.startsWith("image/") || /\.(jpe?g|png|webp|heic|heif|gif)$/i.test(f.name);
const MAX_PHOTOS = 3;
const MODEL_KEY = "lal-chat-model";

/** Phone photos are large: shrink to 1600px JPEG in the browser before sending. */
async function shrinkPhoto(file: File): Promise<string> {
  const bitmap = await createImageBitmap(file).catch(() => null);
  if (!bitmap) throw new Error(`${file.name} could not be opened as a photo.`);
  const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.85);
}
type ServiceState = { state: "ok" | "warn" | "down" | "off"; detail: string };
type SystemStatus = { overall: "ok" | "warn" | "down"; services: Record<string, ServiceState>; version?: string };
const SERVICE_LABELS: Record<string, string> = {
  ollama: "AI model (Ollama)", database: "Database", vectors: "Vector search", redis: "Redis",
  worker: "Background worker", reranker: "Reranker", sandbox: "Spreadsheet sandbox",
  voice: "Voice", web: "Web search", backups: "Backups",
};
type DatasetRow = { dataset_id: number; filename: string; rows: number };
type DatasetDetail = DatasetRow & { columns: { name: string; dtype: string }[] };
type AnalysisResult = { kind: string; rows?: number; columns?: string[]; data: any; text: string };
type Analysis = { id: string; question: string; answer?: string; code?: string; result?: AnalysisResult; attempts?: number; error?: string; pending?: boolean };
type Memory = { id: number; text: string; created_at: string };
type Project = { id: number; name: string; instructions: string; chat_count: number };
type ProjectForm = { id?: number; name: string; instructions: string };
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

type Suggestion = { icon: string; title: string; hint: string; prompt: string };
// A prompt ending in ": " is put in the message box for the user to finish; the others are sent.
const SUGGESTIONS: Suggestion[] = [
  { icon: "💡", title: "Explain a concept", hint: "How does HTTPS keep data safe?", prompt: "Explain how HTTPS keeps data safe, in simple terms with a short example." },
  { icon: "🐍", title: "Write and run code", hint: "A Python function, tested with ▶ Run", prompt: "Write a short Python function that checks whether a string is a palindrome, then print a few test cases." },
  { icon: "✍️", title: "Improve my writing", hint: "Paste text to make it clearer", prompt: "Rewrite this to sound clear and professional: " },
  { icon: "🗓️", title: "Make a plan", hint: "A 7-day plan to learn Docker", prompt: "Give me a 7-day plan to learn Docker basics, one hour a day." },
];
const SHEET_SUGGESTIONS: Suggestion[] = [
  { icon: "📏", title: "Size and columns", hint: "Rows, columns and their types", prompt: "How many rows and columns are there, and what type is each column?" },
  { icon: "🕳️", title: "Missing values", hint: "Which columns have gaps?", prompt: "How many missing values does each column have?" },
  { icon: "📊", title: "Totals by group", hint: "Sum a number column by a category", prompt: "Show the total of the main numeric column for each value of the first text column." },
  { icon: "🔎", title: "Ask your own", hint: "Type a question about the data", prompt: "" },
];

/** "2:14 pm" today, "17 Nov, 2:14 pm" earlier. */
function timeLabel(iso?: string): string | null {
  if (!iso) return null;
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return null;
  const time = when.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  return when.toDateString() === new Date().toDateString()
    ? time : `${when.toLocaleDateString(undefined, { day: "numeric", month: "short" })}, ${time}`;
}

function greeting(): string {
  const hour = new Date().getHours();
  return hour < 5 ? "Working late" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

/** ▶ Run on a Python code block: executed in the sandbox container, never in the browser. */
async function runCode(code: string): Promise<RunOutput> {
  const response = await fetch(`${API}/code/run`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "Could not run this code.");
  return payload;
}

/** A computed spreadsheet result: chart (when it fits one) or table or value, then the code. */
function AnalysisView({ result, code, attempts }: { result?: AnalysisResult; code?: string; attempts?: number }) {
  let shown = null;
  if (result?.kind === "table" && Array.isArray(result.data)) {
    const table = (
      <div className="result-table-wrap">
        <table className="result-table">
          <thead><tr>{(result.columns ?? []).map((c) => <th key={c}>{c}</th>)}</tr></thead>
          <tbody>{result.data.slice(0, 20).map((row: any[], i: number) => <tr key={i}>{row.map((cell, j) => <td key={j}>{String(cell ?? "")}</td>)}</tr>)}</tbody>
        </table>
        {(result.rows ?? 0) > 20 && <p className="thread-empty">Showing 20 of {result.rows} rows.</p>}
      </div>
    );
    shown = chartPoints(result.columns, result.data) ? (
      <>
        <ResultChart columns={result.columns} data={result.data} />
        <details className="reasoning"><summary>Show table</summary>{table}</details>
      </>
    ) : table;
  } else if (result) {
    shown = <p className="result-value"><span className="step">RESULT</span> {result.text}</p>;
  }
  return (
    <>
      {shown}
      {code && <details className="reasoning"><summary>Show code{attempts && attempts > 1 ? ` (fixed after ${attempts - 1} failed attempt)` : ""}</summary><pre className="code-block">{code}</pre></details>}
    </>
  );
}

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
  const [chatQuery, setChatQuery] = useState("");
  const chatQueryRef = useRef("");
  const [renamingChat, setRenamingChat] = useState<string | null>(null);
  const [chatTitleDraft, setChatTitleDraft] = useState("");
  // "document": chat with the selected PDF. "workspace": ask across several PDFs at once.
  const [chatScope, setChatScope] = useState<ChatScope>("general");
  const [workspaceIds, setWorkspaceIds] = useState<number[] | null>(null); // null = all processed documents
  const chatScopeRef = useRef<ChatScope>("general");
  const [askError, setAskError] = useState("");
  const [asking, setAsking] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const activeDocumentRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const threadEndRef = useRef<HTMLDivElement>(null);
  const followRef = useRef(true);
  const [awayFromBottom, setAwayFromBottom] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  // Chat is the home screen; documents, insights and spreadsheets are on the second tab.
  const [view, setView] = useState<"chat" | "docs" | "data">("chat");
  const [docMenu, setDocMenu] = useState<number | null>(null);  // the open ⋮ menu in the document list
  const [tags, setTags] = useState<Label[]>([]);
  const [collections, setCollections] = useState<Label[]>([]);
  const [docGroup, setDocGroup] = useState("");                    // "" | "t:<tag id>" | "c:<collection id>"
  const [organizeDoc, setOrganizeDoc] = useState<number | null>(null);
  const [newTag, setNewTag] = useState("");
  const [newCollection, setNewCollection] = useState("");
  const [labelError, setLabelError] = useState("");
  const [statsOpen, setStatsOpen] = useState(false);
  const [stats, setStats] = useState<Analytics | null>(null);
  const [suggestions, setSuggestions] = useState<Record<string, string[] | "loading">>({});
  const [chatListOpen, setChatListOpen] = useState(false);  // phones: past chats behind ☰
  const attachRef = useRef<HTMLInputElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  // The message box grows with its text (pasted code keeps its lines), up to about 8 lines.
  useEffect(() => {
    const box = composerRef.current;
    if (!box) return;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, 200)}px`;
  });
  const cameraRef = useRef<HTMLInputElement>(null);
  const [photos, setPhotos] = useState<string[]>([]);            // photos waiting to be sent
  const [chatModels, setChatModels] = useState<ChatModel[]>([]);
  const [chatModel, setChatModel] = useState<string>("");         // "" = the default model
  const [editing, setEditing] = useState<{ serverId: number; localId: string } | null>(null);
  const [instructionsOpen, setInstructionsOpen] = useState(false);
  const [instructions, setInstructions] = useState("");
  const [instructionsSaved, setInstructionsSaved] = useState("");
  const [instructionsState, setInstructionsState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [memoriesOpen, setMemoriesOpen] = useState(false);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [memoryDraft, setMemoryDraft] = useState("");
  const [memoryError, setMemoryError] = useState("");
  // A spreadsheet pinned to Just chat: questions go to the sandbox until it is unpinned.
  const [chatSheet, setChatSheet] = useState<{ dataset_id: number; filename: string } | null>(null);
  // Projects group Just chats; the chat list and new chats follow the selected one (null = all chats).
  const [projects, setProjects] = useState<Project[]>([]);
  const [activeProject, setActiveProject] = useState<number | null>(null);
  const activeProjectRef = useRef<number | null>(null);
  const [projectForm, setProjectForm] = useState<ProjectForm | null>(null);
  const [projectError, setProjectError] = useState("");
  const [moveMenu, setMoveMenu] = useState<string | null>(null);
  // Saved prompts: typing "/" in an empty message box lists them.
  const [savedPrompts, setSavedPrompts] = useState<SavedPrompt[]>([]);
  const [promptPick, setPromptPick] = useState(0);
  const [promptForm, setPromptForm] = useState<PromptForm | null>(null);
  const [promptError, setPromptError] = useState("");
  const [exportMenu, setExportMenu] = useState(false);
  useEffect(() => {
    try { setChatModel(localStorage.getItem(MODEL_KEY) ?? ""); } catch { /* storage may be blocked */ }
    fetch(`${API}/chat/models`).then((r) => (r.ok ? r.json() : null)).then((body) => {
      if (body?.models) setChatModels(body.models);
    }).catch(() => {});
    // Load the model now so the first answer doesn't wait 20-70 s for it.
    let saved = "";
    try { saved = localStorage.getItem(MODEL_KEY) ?? ""; } catch { /* ignore */ }
    warmUp(saved);
  }, []);
  useEffect(() => {
    if (docMenu === null) return;
    const close = (event: MouseEvent) => { if (!(event.target as Element).closest?.(".row-menu")) setDocMenu(null); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [docMenu]);
  useEffect(() => {
    if (!exportMenu) return;
    const close = (event: MouseEvent) => { if (!(event.target as Element).closest?.(".export-wrap")) setExportMenu(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [exportMenu]);
  const [attachments, setAttachments] = useState<{ id: string; name: string; state: "working" | "done" | "error"; note: string }[]>([]);

  const [insights, setInsights] = useState<Insights | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [dragging, setDragging] = useState(false);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [docFilter, setDocFilter] = useState("");
  const [theme, setTheme] = useState<Theme>("system");

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("lal-theme");
      if (saved === "light" || saved === "dark") setTheme(saved);
    } catch {
      // Storage can be unavailable (private mode); the system theme is used.
    }
  }, []);
  useEffect(() => {
    if (theme === "system") delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme = theme;
    try { window.localStorage.setItem("lal-theme", theme); } catch { /* ignore */ }
  }, [theme]);
  const [statusOpen, setStatusOpen] = useState(false);
  const [apiDown, setApiDown] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    const check = () => fetch(`${API}/status`).then((r) => {
        // Through the phone gateway an expired session gets 401: go to the login page.
        if (r.status === 401 && window.location.protocol === "https:") {
          window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
          throw new Error("signed out");
        }
        return r.json();
      })
      .then((s: SystemStatus) => { setSystemStatus(s); setApiDown(false); })
      .catch(() => setApiDown(true));
    void check();
    const timer = window.setInterval(check, 30000);
    return () => window.clearInterval(timer);
  }, []);

  async function copyAnswer(id: string, text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((current) => (current === id ? null : current)), 1500);
    } catch {
      // Clipboard can be blocked; nothing else to do.
    }
  }

  function exportChat() {
    const title = chatScope === "general" ? "Chat" : chatScope === "workspace" ? "Workspace chat" : `Chat about ${result?.filename ?? "document"}`;
    const lines = [`# ${title}`, "", `_Exported ${new Date().toLocaleString()} from Little Agent Lab_`, ""];
    for (const m of messages) {
      if (m.role === "user") { lines.push(`## Q: ${m.content}`, ""); continue; }
      lines.push(m.content || "_(no answer)_", "");
      if (m.sources?.length) {
        lines.push("**Sources**", "");
        for (const s of m.sources) {
          lines.push(s.kind === "web" ? `- [Web ${s.web_index}] ${s.title} - ${s.url}` : `- ${s.filename}, page ${s.page}: "${s.excerpt.replace(/\s+/g, " ").slice(0, 160)}"`);
        }
        lines.push("");
      }
    }
    const name = `${title.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}-${new Date().toISOString().slice(0, 10)}.md`;
    const text = lines.join("\n");
    const touch = typeof window !== "undefined" && window.matchMedia?.("(pointer: coarse)").matches;
    if (touch && typeof navigator.share === "function" && typeof File !== "undefined") {
      const shared = new File([text], name, { type: "text/markdown" });
      if (navigator.canShare?.({ files: [shared] })) {
        navigator.share({ files: [shared], title }).catch(() => downloadText(name, text));
        return;
      }
    }
    downloadText(name, text);
  }

  function downloadText(name: string, text: string) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  }
  const [datasets, setDatasets] = useState<DatasetRow[]>([]);
  const [dataset, setDataset] = useState<DatasetDetail | null>(null);
  const [dataQuestion, setDataQuestion] = useState("");
  const [analyses, setAnalyses] = useState<Analysis[]>([]);
  const [dataBusy, setDataBusy] = useState(false);
  const [dataError, setDataError] = useState("");
  const dataInputRef = useRef<HTMLInputElement>(null);
  const [dataSessionId, setDataSessionId] = useState<string | null>(null);
  const [dataSessions, setDataSessions] = useState<SessionRow[]>([]);

  const openDataSession = useCallback(async (id: string) => {
    const response = await fetch(`${API}/sessions/${id}/messages`);
    if (!response.ok) return;
    const rows: { id: number; role: string; content: string; analysis?: { code: string; result: AnalysisResult; attempts: number } | null }[] = await response.json();
    const items: Analysis[] = [];
    for (const row of rows) {
      if (row.role === "user") items.push({ id: `saved-${row.id}`, question: row.content });
      else if (items.length) Object.assign(items[items.length - 1], { answer: row.content, code: row.analysis?.code, result: row.analysis?.result, attempts: row.analysis?.attempts });
    }
    setAnalyses(items);
    setDataSessionId(id);
    setDataError("");
  }, []);

  const loadDataSessions = useCallback(async (datasetId: number, openLatest: boolean) => {
    const response = await fetch(`${API}/chat/data/sessions?dataset_id=${datasetId}`).catch(() => null);
    const rows: SessionRow[] = response?.ok ? await response.json() : [];
    setDataSessions(rows);
    if (openLatest && rows.length) await openDataSession(rows[0].session_id);
  }, [openDataSession]);

  const openDataset = useCallback(async (datasetId: number) => {
    const response = await fetch(`${API}/datasets/${datasetId}`);
    if (!response.ok) return;
    setDataset(await response.json());
    setAnalyses([]);
    setDataSessionId(null);
    setDataSessions([]);
    setDataError("");
    await loadDataSessions(datasetId, true);
  }, [loadDataSessions]);

  function newDataChat() {
    setAnalyses([]);
    setDataSessionId(null);
    setDataError("");
  }

  async function deleteDataChat(row: SessionRow) {
    if (!window.confirm(`Delete the chat "${row.title}"?`)) return;
    const response = await fetch(`${API}/sessions/${row.session_id}`, { method: "DELETE" }).catch(() => null);
    if (!response?.ok && response?.status !== 404) { setDataError("Could not delete that chat."); return; }
    setDataSessions((rows) => rows.filter((r) => r.session_id !== row.session_id));
    if (row.session_id === dataSessionId) newDataChat();
  }

  useEffect(() => {
    fetch(`${API}/datasets`).then((r) => (r.ok ? r.json() : [])).then((rows: DatasetRow[]) => {
      setDatasets(rows);
      if (rows.length) void openDataset(rows[0].dataset_id);
    }).catch(() => setDatasets([]));
  }, [openDataset]);

  async function uploadDataset(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = "";
    if (chosen) await uploadDatasetFile(chosen);
  }

  /** The new spreadsheet, or an error message. */
  async function uploadDatasetFile(chosen: File): Promise<DatasetDetail | string> {
    setDataBusy(true);
    setDataError("");
    try {
      const body = new FormData();
      body.append("file", chosen);
      const response = await fetch(`${API}/datasets`, { method: "POST", body });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail ?? "Could not read this file.");
      // The same file uploaded again comes back as the existing spreadsheet ("reused"), with its chats.
      setDatasets((rows) => [payload, ...rows.filter((row) => row.dataset_id !== payload.dataset_id)]);
      if (payload.reused) await openDataset(payload.dataset_id);
      else {
        setDataset(payload);
        setAnalyses([]);
        setDataSessionId(null);
        setDataSessions([]);
      }
      return payload as DatasetDetail;
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "Could not read this file.";
      setDataError(message);
      return message;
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
    setAnalyses((rows) => [...rows, { id, question: text, pending: true }]);
    const update = (patch: Partial<Analysis>) => setAnalyses((rows) => rows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
    try {
      const response = await fetch(`${API}/chat/data`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ dataset_id: dataset.dataset_id, question: text, session_id: dataSessionId ?? undefined }),
      });
      const payload = await response.json();
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : payload.detail?.message;
        throw new Error(detail ?? "Could not analyse this question.");
      }
      const { code, result, attempts } = payload.analysis;
      update({ pending: false, answer: payload.answer, code, result, attempts });
      setDataSessionId(payload.session_id);
      void loadDataSessions(dataset.dataset_id, false);
    } catch (cause) {
      update({ pending: false, error: cause instanceof Error ? cause.message : "Could not analyse this question." });
    } finally {
      setDataBusy(false);
    }
  }
  const [voiceEnabled, setVoiceEnabled] = useState(false);
  const [webAvailable, setWebAvailable] = useState(false);
  const [codeMode, setCodeMode] = useState(false);            // Just chat: Code mode (coding model + prompt)
  const [codeModel, setCodeModel] = useState<string | null>(null);
  const [pastChats, setPastChats] = useState(true);
  useEffect(() => {
    fetch(`${API}/chat/settings`).then((r) => r.json()).then((s) => { setCodeModel(s.code_model ?? null); setPastChats(Boolean(s.past_chats)); })
      .catch(() => undefined);
  }, []);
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

  // Follow new text only while the reader is at the bottom; otherwise offer "↓ Latest".
  useEffect(() => {
    if (followRef.current) threadEndRef.current?.scrollIntoView({ block: "nearest" });
  }, [messages]);

  function onThreadScroll(event: React.UIEvent<HTMLDivElement>) {
    const box = event.currentTarget;
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
    followRef.current = atBottom;
    setAwayFromBottom(!atBottom);
  }

  function jumpToLatest() {
    followRef.current = true;
    setAwayFromBottom(false);
    threadEndRef.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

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
    setChatQuery("");
    chatQueryRef.current = "";
    setRenamingChat(null);
    setAskError("");
  }, []);

  const loadSession = useCallback(async (id: string) => {
    const response = await fetch(`${API}/sessions/${id}/messages`);
    if (!response.ok) return;
    const rows = await response.json();
    setSessionId(id);
    setEditing(null);
    setAskError("");
    followRef.current = true;
    setAwayFromBottom(false);
    setMessages(rows.map((row: any) => ({ id: String(row.id), role: row.role, content: row.content, reasoning: row.reasoning, sources: row.sources, at: row.created_at,
      images: (row.images ?? []).map((url: string) => `${API}${url}`), serverId: row.id, feedback: row.feedback ?? null,
      analysis: row.analysis ?? null })));
    // The pin follows the chat: if its last answer came from a spreadsheet (still there), pin it again,
    // so a follow-up isn't sent to the model, which would guess the numbers.
    const lastAnswer = [...rows].reverse().find((row: any) => row.role === "assistant");
    const sheetId: number | undefined = lastAnswer?.analysis?.dataset_id;
    const sheetExists = sheetId !== undefined && (await fetch(`${API}/datasets/${sheetId}`).catch(() => null))?.ok;
    setChatSheet(sheetExists ? { dataset_id: sheetId!, filename: lastAnswer.analysis.filename ?? "the spreadsheet" } : null);
  }, []);

  const loadSessions = useCallback(async (target: ChatTarget, openLatest: boolean) => {
    try {
      const query = chatQueryRef.current.trim();
      const base = target === "general" ? `${API}/chat/sessions` : target === "workspace" ? `${API}/workspace/sessions` : `${API}/documents/${target}/sessions`;
      const params = new URLSearchParams();
      if (query) params.set("q", query);
      const project = activeProjectRef.current;
      if (target === "general" && project !== null) params.set("project_id", String(project));
      const response = await fetch(params.toString() ? `${base}?${params}` : base);
      if (!response.ok) return;
      const rows: SessionRow[] = await response.json();
      if (target === "general" && project !== activeProjectRef.current) return; // switched project meanwhile
      if (target === "general" ? chatScopeRef.current !== "general"
        : target === "workspace" ? chatScopeRef.current !== "workspace"
        : chatScopeRef.current !== "document" || activeDocumentRef.current !== target) return;
      if (query !== chatQueryRef.current.trim()) return; // a newer search is on its way
      setSessions(rows);
      if (openLatest && rows.length && !query) {
        if (target === "workspace") setWorkspaceIds(rows[0].document_ids ?? null);
        await loadSession(rows[0].session_id);
      }
    } catch {
      // Chat history is optional; asking still works without it.
    }
  }, [loadSession]);

  const loadLabels = useCallback(async () => {
    const [t, c] = await Promise.all([
      fetch(`${API}/tags`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
      fetch(`${API}/collections`).then((r) => (r.ok ? r.json() : [])).catch(() => []),
    ]);
    setTags(t); setCollections(c);
  }, []);
  useEffect(() => { void loadLabels(); }, [loadLabels]);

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
    const chosen = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (chosen.length) void handleFiles(chosen);
  }

  /** One PDF: the normal upload flow. Several files or spreadsheets: upload them all in turn. */
  async function handleFiles(list: File[]) {
    if (list.length === 1 && isPdf(list[0])) { chooseSinglePdf(list[0]); return; }
    const items: QueueItem[] = list.map((f) => ({ id: nextId(), name: f.name, kind: isPdf(f) ? "pdf" : isSheet(f) ? "sheet" : "other", status: "waiting" }));
    setQueue((current) => [...items, ...current].slice(0, 20));
    const update = (id: string, patch: Partial<QueueItem>) => setQueue((current) => current.map((q) => (q.id === id ? { ...q, ...patch } : q)));
    for (let i = 0; i < list.length; i++) {
      const f = list[i];
      const item = items[i];
      if (item.kind === "other") { update(item.id, { status: "error", message: "Only PDF, CSV and Excel files are supported" }); continue; }
      update(item.id, { status: "uploading" });
      if (item.kind === "sheet") {
        const added = await uploadDatasetFile(f);
        update(item.id, typeof added === "string" ? { status: "error", message: added }
          : { status: "done", message: (added as DatasetDetail & { reused?: boolean }).reused ? "Already added: using the existing copy" : "Added to spreadsheets" });
        continue;
      }
      try {
        const body = new FormData();
        body.append("file", f);
        const upload = await fetch(`${API}/upload/`, { method: "POST", body });
        const uploaded = await upload.json();
        if (!upload.ok) throw new Error(uploaded.detail ?? "Upload failed");
        const queued = await fetch(`${API}/process/${uploaded.document_id}`, { method: "POST" });
        if (!queued.ok) throw new Error((await queued.json()).detail ?? "Could not start processing");
        update(item.id, { status: "queued", message: "Processing in the background" });
      } catch (cause) {
        update(item.id, { status: "error", message: cause instanceof Error ? cause.message : "Upload failed" });
      }
      void refreshDocuments();
    }
  }

  function chooseSinglePdf(selected: File) {
    setFile(selected);
    activeDocumentRef.current = null;
    setSelectedId(null);
    setResult(null);
    setError("");
    setPhase("idle");
    resetChat();
  }

  const openDocument = useCallback(async (documentId: number, switchChat = true) => {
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
      if (switchChat) {
        resetChat();
        chatScopeRef.current = "document";
        setChatScope("document");
        if (document.status === "completed") void loadSessions(documentId, true);
      }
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
      if (active && latest) void openDocument(latest.document_id, false);  // the chat stays on "Just chat"
    });
    void loadSessions("general", true);
    return () => { active = false; };
  }, [openDocument, refreshDocuments, loadSessions]);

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

  /** 📎 in the chat: PDFs are uploaded and read, then the chat switches to them; spreadsheets
   * are added for analysis. Progress shows as chips above the question box. */
  async function attachFiles(event: ChangeEvent<HTMLInputElement>) {
    const list = Array.from(event.target.files ?? []);
    event.target.value = "";
    const pdfIds: number[] = [];
    const images = list.filter(isImage);
    if (images.length) await addPhotos(images);
    for (const f of list.filter((file) => !isImage(file))) {
      const id = nextId();
      const set = (patch: Partial<{ state: "working" | "done" | "error"; note: string }>) =>
        setAttachments((all) => all.map((a) => (a.id === id ? { ...a, ...patch } : a)));
      setAttachments((all) => [...all, { id, name: f.name, state: "working", note: "Uploading…" }]);
      if (isSheet(f)) {
        const added = await uploadDatasetFile(f);
        if (typeof added === "string") set({ state: "error", note: added });
        else if (chatScopeRef.current === "general") {
          setChatSheet({ dataset_id: added.dataset_id, filename: added.filename });
          set({ state: "done", note: "Pinned to this chat. Ask about it below." });
        } else set({ state: "done", note: "Added. Ask about it in the ▦ Data tab or in Just chat." });
        continue;
      }
      if (!isPdf(f)) { set({ state: "error", note: "Only PDF, CSV and Excel files can be attached." }); continue; }
      try {
        const body = new FormData();
        body.append("file", f);
        const upload = await fetch(`${API}/upload/`, { method: "POST", body });
        const uploaded = await upload.json();
        if (!upload.ok) throw new Error(uploaded.detail ?? "Upload failed.");
        const queued = await fetch(`${API}/process/${uploaded.document_id}`, { method: "POST" });
        if (!queued.ok) throw new Error((await queued.json()).detail ?? "Could not start reading the document.");
        set({ note: "Reading the document… (usually a minute or two)" });
        void refreshDocuments();
        let ready = false;
        for (let attempt = 0; attempt < 300 && !ready; attempt++) {
          await new Promise((resolve) => window.setTimeout(resolve, 2000));
          const status = await (await fetch(`${API}/documents/${uploaded.document_id}`)).json();
          if (status.status === "failed") throw new Error(status.error ?? "Could not read this document.");
          ready = status.status === "completed";
        }
        if (!ready) throw new Error("Still reading. It will appear under 📄 Documents when done.");
        pdfIds.push(uploaded.document_id);
        set({ state: "done", note: "Ready. Ask about it below." });
      } catch (cause) {
        set({ state: "error", note: cause instanceof Error ? cause.message : "Upload failed." });
      }
    }
    await refreshDocuments();
    if (pdfIds.length === 1) await openDocument(pdfIds[0]);
    else if (pdfIds.length > 1) switchScope("workspace");
    window.setTimeout(() => setAttachments((all) => all.filter((a) => a.state !== "done")), 8000);
  }

  /** Photos are for Just chat: they are shown above the message box and sent with the next message. */
  async function addPhotos(files: File[]) {
    if (chatScopeRef.current !== "general") {
      // Photos are for Just chat: start a fresh one (without reopening the latest chat).
      resetChat();
      chatScopeRef.current = "general";
      setChatScope("general");
      void loadSessions("general", false);
    }
    const room = MAX_PHOTOS - photos.length;
    if (room <= 0) { setAskError(`At most ${MAX_PHOTOS} photos per message.`); return; }
    if (files.length > room) setAskError(`Only the first ${room} photo(s) were added (at most ${MAX_PHOTOS} per message).`);
    for (const file of files.slice(0, room)) {
      try {
        const url = await shrinkPhoto(file);
        setPhotos((all) => [...all, url].slice(0, MAX_PHOTOS));
      } catch (cause) {
        setAskError(cause instanceof Error ? cause.message : "Could not open that photo.");
      }
    }
    window.setTimeout(() => document.getElementById("document-question")?.focus(), 0);
  }

  async function takePhoto(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files ?? []);
    event.target.value = "";
    if (files.length) await addPhotos(files);
  }

  function startEdit(m: ChatMessage) {
    if (!m.serverId) return;
    setEditing({ serverId: m.serverId, localId: m.id });
    setQuestion(m.content);
    window.setTimeout(() => document.getElementById("document-question")?.focus(), 0);
  }

  function cancelEdit() {
    setEditing(null);
    setQuestion("");
  }

  async function giveFeedback(m: ChatMessage, value: "up" | "down") {
    if (!m.serverId) return;
    const next = m.feedback === value ? null : value;
    setMessages((all) => all.map((x) => (x.id === m.id ? { ...x, feedback: next } : x)));
    const response = await fetch(`${API}/messages/${m.serverId}/feedback`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ value: next }),
    }).catch(() => null);
    if (!response?.ok) setMessages((all) => all.map((x) => (x.id === m.id ? { ...x, feedback: m.feedback ?? null } : x)));
  }

  async function openInstructions() {
    setInstructionsOpen(true);
    setInstructionsState("idle");
    const body = await fetch(`${API}/settings/instructions`).then((r) => r.json()).catch(() => null);
    if (body) { setInstructions(body.instructions ?? ""); setInstructionsSaved(body.instructions ?? ""); }
  }

  async function toggleLabel(kind: "tag" | "collection", labelId: number, documentId: number, on: boolean) {
    setLabelError("");
    const url = kind === "tag" ? `${API}/documents/${documentId}/tags/${labelId}` : `${API}/collections/${labelId}/documents/${documentId}`;
    const response = await fetch(url, { method: on ? "POST" : "DELETE" }).catch(() => null);
    if (!response?.ok) setLabelError("Could not save that change.");
    await Promise.all([refreshDocuments(), loadLabels()]);
  }

  async function createLabel(kind: "tag" | "collection", documentId: number | null) {
    const name = (kind === "tag" ? newTag : newCollection).trim();
    if (!name) return;
    setLabelError("");
    const response = await fetch(`${API}/${kind === "tag" ? "tags" : "collections"}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name }),
    }).catch(() => null);
    if (!response?.ok) {
      const body = await response?.json().catch(() => ({}));
      setLabelError(typeof body?.detail === "string" ? body.detail : `Could not create that ${kind}.`);
      return;
    }
    const created = await response.json();
    if (kind === "tag") setNewTag(""); else setNewCollection("");
    if (documentId !== null) await toggleLabel(kind, created.id, documentId, true);
    else await loadLabels();
  }

  async function deleteLabel(kind: "tag" | "collection", label: Label) {
    if (!window.confirm(`Delete the ${kind} "${label.name}"? Documents stay; only the ${kind} is removed.`)) return;
    await fetch(`${API}/${kind === "tag" ? "tags" : "collections"}/${label.id}`, { method: "DELETE" }).catch(() => null);
    if (docGroup === `${kind === "tag" ? "t" : "c"}:${label.id}`) setDocGroup("");
    await Promise.all([refreshDocuments(), loadLabels()]);
  }

  async function openStats() {
    setStatsOpen(true);
    setStats(null);
    const body = await fetch(`${API}/analytics/overview?days=14`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    setStats(body);
  }

  async function exportWorkspace() {
    const response = await fetch(`${API}/export/workspace`).catch(() => null);
    if (!response?.ok) return;
    const blob = new Blob([JSON.stringify(await response.json(), null, 2)], { type: "application/json" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `little-agent-lab-workspace-${new Date().toISOString().slice(0, 10)}.json`;
    link.click();
    URL.revokeObjectURL(link.href);
  }

  async function loadSuggestions(messageId: string) {
    if (!sessionId) return;
    setSuggestions((all) => ({ ...all, [messageId]: "loading" }));
    const body = await fetch(`${API}/suggestions/follow-up?session_id=${encodeURIComponent(sessionId)}`)
      .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    setSuggestions((all) => ({ ...all, [messageId]: body?.suggestions ?? [] }));
  }

  async function savePastChats(on: boolean) {
    setPastChats(on);
    const response = await fetch(`${API}/chat/settings`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ past_chats: on }),
    }).catch(() => null);
    if (!response?.ok) setPastChats(!on);
  }

  async function saveInstructions() {
    setInstructionsState("saving");
    const response = await fetch(`${API}/settings/instructions`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ instructions }),
    }).catch(() => null);
    if (response?.ok) {
      const body = await response.json();
      setInstructions(body.instructions); setInstructionsSaved(body.instructions); setInstructionsState("saved");
      window.setTimeout(() => setInstructionsOpen(false), 700);
    } else setInstructionsState("error");
  }

  // Keyboard: Ctrl+Shift+O new chat, Ctrl+K search chats, "/" type a message, Esc stop or close.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const typing = (event.target as HTMLElement)?.closest?.("input, textarea, select, [contenteditable]");
      const mod = event.ctrlKey || event.metaKey;
      if (mod && event.shiftKey && event.key.toLowerCase() === "o") {
        event.preventDefault();
        setView("chat");
        newChat();
      } else if (mod && !event.shiftKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setView("chat");
        setChatListOpen(true);
        window.setTimeout(() => document.querySelector<HTMLInputElement>(".chat-search")?.focus(), 0);
      } else if (event.key === "?" && !typing && !mod) {
        event.preventDefault();
        setShortcutsOpen(true);
      } else if (event.key === "/" && !typing && !mod) {
        event.preventDefault();
        document.getElementById("document-question")?.focus();
      } else if (event.key === "Escape") {
        if (abortRef.current) abortRef.current.abort();
        else { setInstructionsOpen(false); setMemoriesOpen(false); setProjectForm(null); setPromptForm(null); setMoveMenu(null); setExportMenu(false); setShortcutsOpen(false); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  async function loadProjects() {
    const response = await fetch(`${API}/projects`).catch(() => null);
    if (response?.ok) setProjects(await response.json());
  }

  async function loadPrompts() {
    const response = await fetch(`${API}/prompts`).catch(() => null);
    if (response?.ok) setSavedPrompts(await response.json());
  }

  useEffect(() => { void loadProjects(); void loadPrompts(); }, []);

  async function togglePin(row: SessionRow) {
    const response = await fetch(`${API}/sessions/${row.session_id}/pin`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pinned: !row.pinned }),
    }).catch(() => null);
    if (!response?.ok) { setAskError("Could not pin that chat."); return; }
    const target = chatTarget();
    if (target !== null) await loadSessions(target, false);
  }

  async function savePrompt() {
    if (!promptForm) return;
    const response = await fetch(promptForm.id ? `${API}/prompts/${promptForm.id}` : `${API}/prompts`, {
      method: promptForm.id ? "PATCH" : "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: promptForm.title, text: promptForm.text }),
    }).catch(() => null);
    if (!response?.ok) {
      const detail = await response?.json().then((b) => (typeof b.detail === "string" ? b.detail : null)).catch(() => null);
      setPromptError(detail ?? "Could not save the prompt. Give it a name and some text.");
      return;
    }
    setPromptForm(null);
    await loadPrompts();
  }

  async function deletePrompt(prompt: SavedPrompt) {
    if (!window.confirm(`Delete the saved prompt "${prompt.title}"?`)) return;
    const response = await fetch(`${API}/prompts/${prompt.id}`, { method: "DELETE" }).catch(() => null);
    if (response?.ok || response?.status === 404) setSavedPrompts((all) => all.filter((p) => p.id !== prompt.id));
  }

  function applyPrompt(prompt: SavedPrompt) {
    setQuestion(/[:\n]$/.test(prompt.text) ? `${prompt.text} ` : prompt.text);
    setPromptPick(0);
    window.setTimeout(() => document.getElementById("document-question")?.focus(), 0);
  }

  function askAboutCode(code: string, language: string) {
    setQuestion(`Explain this code:\n\`\`\`${language}\n${code}\n\`\`\`\n`);
    window.setTimeout(() => {
      const box = composerRef.current;
      if (!box) return;
      box.focus();
      box.setSelectionRange("Explain this code".length, "Explain this code".length);  // easy to reword
    }, 0);
  }

  function printChat() {
    setExportMenu(false);
    window.setTimeout(() => window.print(), 50);
  }

  function pickProject(id: number | null) {
    activeProjectRef.current = id;
    setActiveProject(id);
    setMoveMenu(null);
    newChat();
    void loadSessions("general", true);
  }

  async function saveProject() {
    if (!projectForm) return;
    const body = JSON.stringify({ name: projectForm.name, instructions: projectForm.instructions });
    const response = await fetch(projectForm.id ? `${API}/projects/${projectForm.id}` : `${API}/projects`, {
      method: projectForm.id ? "PATCH" : "POST", headers: { "Content-Type": "application/json" }, body,
    }).catch(() => null);
    if (!response?.ok) { setProjectError("Could not save the project. Give it a name."); return; }
    const saved: Project = await response.json();
    setProjectForm(null);
    await loadProjects();
    if (!projectForm.id) pickProject(saved.id);
  }

  async function deleteProject(project: ProjectForm) {
    if (!project.id || !window.confirm(`Delete the project "${project.name}"? Its chats are kept, outside any project.`)) return;
    const response = await fetch(`${API}/projects/${project.id}`, { method: "DELETE" }).catch(() => null);
    if (!response?.ok && response?.status !== 404) { setProjectError("Could not delete the project."); return; }
    setProjectForm(null);
    await loadProjects();
    pickProject(null);
  }

  async function moveChat(row: SessionRow, projectId: number | null) {
    setMoveMenu(null);
    const response = await fetch(`${API}/sessions/${row.session_id}/project`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ project_id: projectId }),
    }).catch(() => null);
    if (!response?.ok) { setAskError("Could not move that chat."); return; }
    await Promise.all([loadProjects(), loadSessions("general", false)]);
  }

  async function loadMemories() {
    const response = await fetch(`${API}/memories`).catch(() => null);
    if (response?.ok) setMemories(await response.json());
    else setMemoryError("Could not load memories.");
  }

  async function openMemories() {
    setMemoriesOpen(true);
    setMemoryError("");
    setMemoryDraft("");
    await loadMemories();
  }

  async function addMemory(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = memoryDraft.trim();
    if (text.length < 3) return;
    setMemoryError("");
    const response = await fetch(`${API}/memories`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }),
    }).catch(() => null);
    if (!response?.ok) { setMemoryError("Could not save that."); return; }
    setMemoryDraft("");
    await loadMemories();
  }

  async function forgetMemory(id: number) {
    const response = await fetch(`${API}/memories/${id}`, { method: "DELETE" }).catch(() => null);
    if (response?.ok || response?.status === 404) setMemories((rows) => rows.filter((m) => m.id !== id));
    else setMemoryError("Could not delete that.");
  }

  async function forgetAllMemories() {
    if (!window.confirm("Forget everything the assistant remembers? This cannot be undone.")) return;
    const response = await fetch(`${API}/memories`, { method: "DELETE" }).catch(() => null);
    if (response?.ok) setMemories([]);
    else setMemoryError("Could not delete memories.");
  }

  function warmUp(model: string) {
    fetch(`${API}/chat/warmup`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(model ? { model } : {}) }).catch(() => {});
  }

  function pickModel(name: string) {
    setChatModel(name);
    warmUp(name);
    try { if (name) localStorage.setItem(MODEL_KEY, name); else localStorage.removeItem(MODEL_KEY); } catch { /* ignore */ }
  }

  async function askQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await sendQuestion(question, false, editing ? { editId: editing.serverId } : {});
  }

  async function sendQuestion(rawText: string, spoken: boolean, action: SendAction = {}) {
    const text = rawText.trim();
    const workspace = chatScope === "workspace";
    const generalChat = chatScope === "general";
    const sendingPhotos = chatScope === "general" ? photos : [];
    if (action.regenerate && (!generalChat || !sessionId)) return;
    if ((!text && !sendingPhotos.length && !action.regenerate) || asking || (chatScope === "document" && !selectedId)) return;
    const sheet = generalChat && chatSheet && !action.regenerate && action.editId === undefined ? chatSheet : null;
    const startedNew = generalChat && !sessionId;
    if (sheet && sendingPhotos.length) { setAskError(`Unpin ${sheet.filename} to send photos.`); return; }
    if (sheet && text.length < 3) { setAskError("Type a question about the spreadsheet."); return; }
    const documentId = selectedId;
    const assistantId = nextId();
    const userId = nextId();
    const update = (patch: (message: ChatMessage) => ChatMessage) =>
      setMessages((all) => all.map((m) => (m.id === assistantId ? patch(m) : m)));

    setAsking(true);
    setAskError("");
    setPhotos([]);
    setEditing(null);
    const pending: ChatMessage = { id: assistantId, role: "assistant", content: "", reasoning: "", pending: true, at: new Date().toISOString() };
    followRef.current = true;
    setAwayFromBottom(false);
    if (action.regenerate) {
      // Drop the last answer; the last question is answered again.
      setMessages((all) => {
        const lastUser = all.map((m) => m.role).lastIndexOf("user");
        return [...all.slice(0, lastUser + 1), pending];
      });
    } else {
      setQuestion("");
      setMessages((all) => {
        // Editing: the edited question and everything after it are replaced.
        const cut = action.editId !== undefined ? all.findIndex((m) => m.serverId === action.editId) : -1;
        const kept = cut >= 0 ? all.slice(0, cut) : all;
        const keptPhotos = cut >= 0 && !sendingPhotos.length ? all[cut].images : sendingPhotos;
        return [...kept, { id: userId, role: "user", content: text, images: keptPhotos, at: new Date().toISOString() }, pending];
      });
    }

    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const response = await fetch(generalChat ? `${API}/chat/stream` : workspace ? `${API}/ask/stream` : `${API}/documents/${documentId}/ask/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(generalChat
          ? { question: text, session_id: sessionId, model: chatModel || undefined, images: sendingPhotos.length ? sendingPhotos : undefined,
              regenerate: action.regenerate || undefined, edit_message_id: action.editId, web: allowWeb || undefined, code: codeMode,
              dataset_id: sheet?.dataset_id, project_id: sessionId ? undefined : activeProject ?? undefined }
          : workspace
          ? { question: text, session_id: sessionId, document_ids: sessionId ? undefined : workspaceIds, allow_web: allowWeb }
          : { question: text, session_id: sessionId, allow_web: allowWeb }),
        signal: controller.signal,
      });
      if (!response.ok || !response.body) {
        const payload = await response.json().catch(() => ({}));
        const detail = typeof payload.detail === "string" ? payload.detail : payload.detail?.message;
        throw new Error(detail ?? "Could not answer this question.");
      }
      await readEventStream(response, (event, data) => {
        if (event === "meta") {
          setSessionId(data.session_id);
          update((m) => ({ ...m, sources: data.sources, searchQuery: data.search_query, tool: data.tool, cached: data.cached, web: data.web,
            model: data.model, switchedToVision: data.switched_to_vision, memorySaved: data.memory_saved, webError: data.web_error, analysis: data.analysis ?? null,
            linkErrors: data.link_errors ?? null, recalled: data.recalled ?? 0 }));          if (data.user_message_id) {
            setMessages((all) => all.map((m) => (m.id === userId ? { ...m, serverId: data.user_message_id } : m)));
          }
        } else if (event === "thought") {
          update((m) => ({ ...m, reasoning: (m.reasoning ?? "") + data.text }));
        } else if (event === "token") {
          update((m) => ({ ...m, content: m.content + data.text }));
        } else if (event === "error") {
          update((m) => ({ ...m, error: data.detail ?? "Could not answer this question." }));
        } else if (event === "done") {
          update((m) => ({ ...m, serverId: data.message_id, speed: data.speed ?? null, feedback: null }));
        }
      });
      let finalText = "";
      update((m) => { finalText = m.content.trim(); return { ...m, pending: false, content: finalText }; });
      // A spoken question gets a spoken answer.
      if (spoken && finalText) window.setTimeout(() => void speak(assistantId, finalText), 0);
      if (generalChat) {
        void loadSessions("general", false);
        // A new chat's short title is written in the background after its first answer.
        if (startedNew) {
          [5000, 12000].forEach((ms) => window.setTimeout(() => void loadSessions("general", false), ms));
          if (activeProject !== null) void loadProjects();  // chat counts
        }
      }
      else if (workspace) void loadSessions("workspace", false);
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
    if (chatSheet?.dataset_id === dataset.dataset_id) setChatSheet(null);
    setDatasets(remaining);
    setAnalyses([]);
    setDataSessionId(null);
    setDataSessions([]);
    setDataset(null);
    if (remaining.length) void openDataset(remaining[0].dataset_id);
  }

  function askSheetInChat(sheet: DatasetDetail) {
    if (chatScopeRef.current !== "general") {
      resetChat();
      chatScopeRef.current = "general";
      setChatScope("general");
      void loadSessions("general", false);
    } else newChat();
    setChatSheet({ dataset_id: sheet.dataset_id, filename: sheet.filename });
    setView("chat");
  }

  function newChat() {
    setEditing(null);
    abortRef.current?.abort();
    setMessages([]);
    setSessionId(null);
    setAskError("");
    setChatListOpen(false);
    window.setTimeout(() => document.getElementById("document-question")?.focus(), 0);
  }

  function switchScope(scope: ChatScope) {
    if (scope === chatScope) return;
    resetChat();
    chatScopeRef.current = scope;
    setChatScope(scope);
    if (scope === "general") {
      void loadSessions("general", true);
    } else if (scope === "workspace") {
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
    setChatListOpen(false);
    const row = sessions.find((r) => r.session_id === id);
    if (chatScope === "general" && row) { setChatModel(row.model ?? ""); setCodeMode(Boolean(row.code_mode)); }
    if (!id) { newChat(); return; }
    if (chatScope === "workspace") setWorkspaceIds(sessions.find((row) => row.session_id === id)?.document_ids ?? null);
    void loadSession(id);
  }

  const chatTarget = (): ChatTarget | null => chatScope === "document" ? selectedId : chatScope;

  useEffect(() => {
    chatQueryRef.current = chatQuery;
    const target: ChatTarget | null = chatScope === "document" ? selectedId : chatScope;
    if (target === null) return;
    const timer = setTimeout(() => void loadSessions(target, false), 250);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chatQuery]);

  function startRenameChat(row: SessionRow) {
    setRenamingChat(row.session_id);
    setChatTitleDraft(row.title);
  }

  async function saveChatTitle(id: string) {
    const title = chatTitleDraft.trim();
    setRenamingChat(null);
    const current = sessions.find((row) => row.session_id === id);
    if (!title || title === current?.title) return;
    setSessions((rows) => rows.map((row) => row.session_id === id ? { ...row, title } : row));
    const response = await fetch(`${API}/sessions/${id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }),
    });
    const target = chatTarget();
    if (!response.ok && target !== null) void loadSessions(target, false);
  }

  async function deleteChat(row: SessionRow) {
    if (!window.confirm(`Delete the chat "${row.title}"?\n\nIts ${row.message_count ?? ""} messages are removed. This cannot be undone.`)) return;
    const response = await fetch(`${API}/sessions/${row.session_id}`, { method: "DELETE" });
    if (!response.ok && response.status !== 404) { setAskError("Could not delete that chat. Please try again."); return; }
    setSessions((rows) => rows.filter((r) => r.session_id !== row.session_id));
    if (row.session_id === sessionId) newChat();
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

  const anyProcessing = documents.some((d) => d.status === "processing" || d.status === "uploaded");
  useEffect(() => {
    if (!anyProcessing) return;
    const timer = window.setInterval(() => void refreshDocuments(), 4000);
    return () => window.clearInterval(timer);
  }, [anyProcessing, refreshDocuments]);

  const busy = phase === "uploading" || phase === "processing";
  const completedDocuments = documents.filter((d) => d.status === "completed");
  const visibleDocuments = documents.filter((d) => (!docFilter.trim() || d.filename.toLowerCase().includes(docFilter.trim().toLowerCase()))
    && (!docGroup || (docGroup.startsWith("t:") ? d.tag_ids?.includes(Number(docGroup.slice(2))) : d.collection_ids?.includes(Number(docGroup.slice(2))))));
  const tagName = (id: number) => tags.find((t) => t.id === id)?.name ?? "";
  const documentChatReady = result?.status === "completed" && !!selectedId;
  const lastUserId = [...messages].reverse().find((m) => m.role === "user")?.id;
  const lastAssistantId = [...messages].reverse().find((m) => m.role === "assistant")?.id;
  const lastAnswerIsAnalysis = Boolean([...messages].reverse().find((m) => m.role === "assistant")?.analysis);
  // "/" at the start of the message box opens the saved-prompt menu, filtered by what follows.
  const slashQuery = question.startsWith("/") && !question.includes("\n") ? question.slice(1).trim().toLowerCase() : null;
  const promptMatches = slashQuery === null ? [] : savedPrompts.filter((p) =>
    !slashQuery || p.title.toLowerCase().includes(slashQuery) || p.text.toLowerCase().includes(slashQuery)).slice(0, 8);
  const pick = Math.min(promptPick, Math.max(0, promptMatches.length - 1));
  const showChat = chatScope === "general" || (chatScope === "workspace" ? completedDocuments.length > 0 : documentChatReady);
  return (
    <main className={`shell view-${view}`}>
      <header className="topbar">
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); setView("chat"); }} aria-label="Little Agent Lab home"><span className="brand-mark">L</span><span>little agent lab</span></a>
        <nav className="view-tabs" aria-label="Sections">
          <button type="button" className={view === "chat" ? "active" : ""} aria-current={view === "chat" ? "page" : undefined} onClick={() => setView("chat")}>💬 <span>Chat</span></button>
          <button type="button" className={view === "docs" ? "active" : ""} aria-current={view === "docs" ? "page" : undefined} onClick={() => setView("docs")}>📄 <span>Documents</span></button>
          <button type="button" className={view === "data" ? "active" : ""} aria-current={view === "data" ? "page" : undefined} onClick={() => setView("data")}>▦ <span>Data</span></button>
          <a href="/agents" className="tab-link" title="Agents: builder, teams, workflows, playground">🤖 <span>Agents</span></a>
          <a href="/platform" className="tab-link" title="Platform: dashboards, governance, tools, knowledge, models">🏢 <span>Platform</span></a>
        </nav>
        <div className="topbar-actions">
        <button type="button" className="theme-button" onClick={() => void openStats()} title="Usage stats and workspace export" aria-label="Usage stats">📊</button>
        <button type="button" className="theme-button" onClick={() => setTheme((t) => (t === "system" ? "dark" : t === "dark" ? "light" : "system"))} title={`Theme: ${theme} (click to change)`} aria-label={`Colour theme: ${theme}`}>
          {theme === "dark" ? "☾" : theme === "light" ? "☀" : "◐"}
        </button>
        <div className="status-area">
          <button type="button" className={`status-button ${apiDown ? "down" : systemStatus?.overall ?? "pending"}`} onClick={() => setStatusOpen((open) => !open)} aria-expanded={statusOpen}>
            <i /> {apiDown ? "API OFFLINE" : !systemStatus ? "CHECKING…" : systemStatus.overall === "ok" ? "ALL SYSTEMS LOCAL & OK" : systemStatus.overall === "warn" ? "RUNNING, CHECK STATUS" : "SOMETHING IS DOWN"}
          </button>
          {statusOpen && (
            <div className="status-panel" role="dialog" aria-label="Service status">
              {apiDown ? <p className="status-row down"><i /> <span><strong>API</strong><small>Not reachable. Is Docker Desktop running? Then run docker compose up -d.</small></span></p>
                : systemStatus && Object.entries(systemStatus.services).map(([name, service]) => (
                  <p className={`status-row ${service.state}`} key={name}><i /><span><strong>{SERVICE_LABELS[name] ?? name}</strong><small>{service.detail}</small></span></p>
                ))}
              {window.location.protocol === "https:" && (
                <a className="sign-out" href="/logout">Sign out of this phone</a>
              )}
            </div>
          )}
        </div>
        </div>
      </header>
      {view === "chat" && (
        <section className="panel ask-panel chat-home" id="chat" aria-label={chatScope === "general" ? "Chat" : chatScope === "workspace" ? "Ask across documents" : "Ask this document"}>
          <div className="panel-heading">
            <div>
              <button type="button" className="chat-list-toggle" onClick={() => setChatListOpen((open) => !open)} aria-expanded={chatListOpen} aria-label="Show past chats">☰ Chats</button>
              <span className="step">{chatScope === "general"
                ? (activeProject !== null ? `PROJECT · ${(projects.find((p) => p.id === activeProject)?.name ?? "").toUpperCase()}` : "ASK ANYTHING · RUNS ON THIS COMPUTER")
                : "DEEP READER · ANSWERS CITE THE PAGES"}</span>
              <h2>{chatScope === "general" ? "Chat with the assistant" : chatScope === "workspace" ? "Ask across your documents" : `Chat with ${result?.filename ?? "this document"}`}</h2>
              <div className="scope-toggle" role="tablist" aria-label="What to search">
                <button type="button" role="tab" aria-selected={chatScope === "general"} className={chatScope === "general" ? "active" : ""} onClick={() => switchScope("general")} disabled={asking}>Just chat</button>
                <button type="button" role="tab" aria-selected={chatScope === "document"} className={chatScope === "document" ? "active" : ""} onClick={() => switchScope("document")} disabled={asking || !documentChatReady}>This document</button>
                <button type="button" role="tab" aria-selected={chatScope === "workspace"} className={chatScope === "workspace" ? "active" : ""} onClick={() => switchScope("workspace")} disabled={asking || completedDocuments.length === 0}>All documents</button>
              </div>
            </div>
            <div className="chat-controls">
              {chatScope === "general" && chatModels.length > 0 && (
                <select className="model-select" value={chatModel} onChange={(event) => pickModel(event.target.value)} disabled={asking} aria-label="Model for this chat" title="Which local model answers">
                  <option value="">{(chatModels.find((m) => m.default)?.name ?? "Default model") + " (default)"}</option>
                  {chatModels.filter((m) => !m.default).map((m) => (
                    <option key={m.name} value={m.name}>{m.name}{m.vision ? " 📷" : ""}{m.parameters ? ` · ${m.parameters}` : ""}</option>
                  ))}
                </select>
              )}
              {chatScope === "general" && (
                <>
                  <div className="mode-toggle" role="group" aria-label="Chat or Code mode">
                    <button type="button" className={codeMode ? "" : "on"} aria-pressed={!codeMode} onClick={() => setCodeMode(false)} disabled={asking}
                      title="Normal chat with the general model">💬 <span className="hide-narrow">Chat</span></button>
                    <button type="button" className={codeMode ? "on" : ""} aria-pressed={codeMode} onClick={() => setCodeMode(true)} disabled={asking}
                      title={codeModel ? `Code mode: answers from ${codeModel} with a coding prompt` : "Code mode: coding prompt (install a coding model, e.g. ollama pull qwen2.5-coder:3b, for better code)"}>{"</>"} <span className="hide-narrow">Code</span></button>
                  </div>
                  <button className="ghost-button" type="button" onClick={() => void openInstructions()} title="Custom instructions: about you and how to answer">⚙ <span className="hide-narrow">Instructions</span></button>
                  <button className="ghost-button" type="button" onClick={() => void openMemories()} title="Facts the assistant remembers in every Just chat">🧠 <span className="hide-narrow">Memory</span></button>
                </>
              )}
              <span className="export-wrap">
                <button className="ghost-button" type="button" onClick={() => setExportMenu((open) => !open)} disabled={messages.length === 0}
                  title={messages.length ? "Save or print this chat" : "Nothing to export yet"} aria-label="Export this chat" aria-haspopup="menu" aria-expanded={exportMenu}>⤓ <span className="hide-narrow">Export</span></button>
                {exportMenu && (
                  <span className="menu export-menu" role="menu">
                    <button type="button" role="menuitem" onClick={() => { setExportMenu(false); exportChat(); }}>⤓ Markdown file</button>
                    <button type="button" role="menuitem" onClick={printChat}>🖨 Print or save as PDF</button>
                  </span>
                )}
              </span>
              <button className="ghost-button" type="button" onClick={newChat} title={asking ? "Stop this answer and start a new chat" : "Start a new chat"} aria-label="New chat">+ <span className="hide-narrow">New chat</span></button>
            </div>
          </div>
          <div className={`chat-layout ${chatListOpen ? "list-open" : ""}`}>
          <aside className="chat-list" aria-label="Your chats">
            {chatScope === "general" && (
              <div className="project-bar">
                <select value={activeProject ?? ""} onChange={(event) => pickProject(event.target.value ? Number(event.target.value) : null)}
                  disabled={asking} aria-label="Project" title="Show the chats of one project; new chats start in it">
                  <option value="">All chats</option>
                  {projects.map((p) => <option key={p.id} value={p.id}>📁 {p.name} ({p.chat_count})</option>)}
                </select>
                {activeProject !== null && (
                  <button type="button" onClick={() => { const p = projects.find((x) => x.id === activeProject); if (p) { setProjectError(""); setProjectForm({ id: p.id, name: p.name, instructions: p.instructions }); } }}
                    disabled={asking} aria-label="Edit this project" title="Edit project">⚙</button>
                )}
                <button type="button" onClick={() => { setProjectError(""); setProjectForm({ name: "", instructions: "" }); }} disabled={asking}
                  aria-label="New project" title="New project">＋</button>
              </div>
            )}
            <input className="chat-search" type="search" value={chatQuery} onChange={(event) => setChatQuery(event.target.value)} placeholder="Search chats…" aria-label="Search chats" maxLength={100} />
            {sessions.length === 0 ? (
              <p className="chat-list-empty">{chatQuery.trim() ? "No chats match." : "No chats yet. Your conversations appear here."}</p>
            ) : (
              <ul>
                {sessions.map((s) => (
                  <li key={s.session_id} className={s.session_id === sessionId ? "active" : ""}>
                    {renamingChat === s.session_id ? (
                      <input className="chat-rename" autoFocus value={chatTitleDraft} maxLength={200} aria-label="Chat name"
                        onChange={(event) => setChatTitleDraft(event.target.value)}
                        onBlur={() => void saveChatTitle(s.session_id)}
                        onKeyDown={(event) => { if (event.key === "Enter") void saveChatTitle(s.session_id); if (event.key === "Escape") setRenamingChat(null); }} />
                    ) : (
                      <button type="button" className="chat-open" onClick={() => selectSession(s.session_id)} disabled={asking} title={s.title}>
                        <span className="chat-title">{s.pinned && <span className="pin-mark" aria-label="Pinned">📌 </span>}{s.title}</span>
                        <span className="chat-meta">{new Date(s.updated_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}{s.message_count ? ` · ${s.message_count} msgs` : ""}</span>
                      </button>
                    )}
                    <span className="chat-actions">
                      {chatScope === "general" && projects.length > 0 && (
                        <button type="button" onClick={() => setMoveMenu((open) => (open === s.session_id ? null : s.session_id))} disabled={asking}
                          aria-haspopup="menu" aria-expanded={moveMenu === s.session_id} aria-label={`Move chat ${s.title} to a project`} title="Move to project">📁</button>
                      )}
                      <button type="button" className={s.pinned ? "pinned" : ""} onClick={() => void togglePin(s)} disabled={asking}
                        aria-pressed={Boolean(s.pinned)} aria-label={`${s.pinned ? "Unpin" : "Pin"} chat ${s.title}`} title={s.pinned ? "Unpin" : "Pin to the top"}>📌</button>
                      <button type="button" onClick={() => startRenameChat(s)} disabled={asking} aria-label={`Rename chat ${s.title}`} title="Rename">✎</button>
                      <button type="button" onClick={() => void deleteChat(s)} disabled={asking} aria-label={`Delete chat ${s.title}`} title="Delete">×</button>
                    </span>
                    {moveMenu === s.session_id && (
                      <div className="move-menu" role="menu" aria-label="Move to project">
                        {s.project_id != null && <button type="button" role="menuitem" onClick={() => void moveChat(s, null)}>No project</button>}
                        {projects.filter((p) => p.id !== s.project_id).map((p) => (
                          <button type="button" role="menuitem" key={p.id} onClick={() => void moveChat(s, p.id)}>📁 {p.name}</button>
                        ))}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </aside>
          <div className="chat-main">
          {chatScope === "workspace" && (
            <div className="scope-docs">
              <span className="step">{sessionId ? "THIS CHAT SEARCHES" : "SEARCHING"} · {(workspaceIds ?? completedDocuments.map((d) => d.document_id)).length} OF {completedDocuments.length} DOCUMENTS</span>
              {!sessionId && (collections.length > 0 || tags.length > 0) && (
                <select className="model-select scope-select" aria-label="Search a collection or tag" value=""
                  onChange={(event) => {
                    const value = event.target.value;
                    if (!value) return;
                    if (value === "all") { setWorkspaceIds(null); return; }
                    const id = Number(value.slice(2));
                    const ids = completedDocuments.filter((d) => (value.startsWith("c:") ? d.collection_ids : d.tag_ids)?.includes(id)).map((d) => d.document_id);
                    setWorkspaceIds(ids.length ? ids : null);
                  }} disabled={asking}>
                  <option value="">Search only…</option>
                  <option value="all">All documents</option>
                  {collections.map((c) => <option key={`c${c.id}`} value={`c:${c.id}`}>📁 {c.name}</option>)}
                  {tags.map((t) => <option key={`t${t.id}`} value={`t:${t.id}`}>#{t.name}</option>)}
                </select>
              )}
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
          <div className="print-title" aria-hidden="true">
            <strong>{sessions.find((s) => s.session_id === sessionId)?.title ?? "Chat"}</strong>
            {/* The time differs between the pre-built page and the browser: don't let React compare it. */}
            <span suppressHydrationWarning>Little Agent Lab · printed {new Date().toLocaleString()}</span>
          </div>
          <div className="thread" aria-live="polite" onScroll={onThreadScroll}>
            {messages.length === 0 && chatScope === "general" && (
              <div className="welcome">
                <p className="welcome-greeting" suppressHydrationWarning>{greeting()}</p>
                <h3>What can I help with?</h3>
                <p className="welcome-context">
                  {chatSheet ? `Questions go to ${chatSheet.filename}: answered by code run on it.`
                    : activeProject !== null ? `New chats here use the "${projects.find((p) => p.id === activeProject)?.name ?? "project"}" instructions.`
                    : "Runs on this computer. Attach 📎 a PDF, spreadsheet or photo, or turn on 🌐 web search."}
                </p>
                <div className="welcome-cards">
                  {(chatSheet ? SHEET_SUGGESTIONS : SUGGESTIONS).map((s) => (
                    <button type="button" key={s.title} className="welcome-card" disabled={asking}
                      onClick={() => {
                        if (s.prompt && !s.prompt.endsWith(": ")) { void sendQuestion(s.prompt, false); return; }
                        setQuestion(s.prompt);
                        window.setTimeout(() => document.getElementById("document-question")?.focus(), 0);
                      }}>
                      <span className="welcome-icon" aria-hidden="true">{s.icon}</span>
                      <strong>{s.title}</strong>
                      <span>{s.hint}</span>
                    </button>
                  ))}
                </div>
                <p className="welcome-keys"><kbd>Enter</kbd> send · <kbd>Shift</kbd>+<kbd>Enter</kbd> new line · <kbd>/</kbd> saved prompts · <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>O</kbd> new chat ·{" "}
                  <button type="button" className="link-button" onClick={() => setShortcutsOpen(true)}><kbd>?</kbd> all shortcuts</button></p>
              </div>
            )}
            {messages.length === 0 && chatScope !== "general" && <p className="thread-empty">{chatScope === "workspace" ? "Ask a question and every selected document is searched at once; answers cite the file and page." : "Ask anything about this document. Follow-up questions remember the conversation."}</p>}
            {messages.map((m) => m.role === "user" ? (
              <div className={`bubble user ${editing?.localId === m.id ? "editing" : ""}`} key={m.id} title={m.at ? new Date(m.at).toLocaleString() : undefined}>
                {chatScope === "general" && !asking && m.serverId && m.id === lastUserId && !lastAnswerIsAnalysis && (
                  <button type="button" className="edit-question" onClick={() => startEdit(m)} aria-label="Edit this question" title="Edit and resend">✎</button>
                )}
                {!!m.images?.length && (
                  <div className="bubble-photos">
                    {m.images.map((src, i) => <a key={i} href={src} target="_blank" rel="noreferrer"><img src={src} alt={`Photo ${i + 1}`} /></a>)}
                  </div>
                )}
                {m.content}
              </div>
            ) : (
              <div className="bubble assistant" key={m.id}>
                {m.memorySaved && (
                  <div className="memory-note">🧠 Remembered: “{m.memorySaved}” <button type="button" onClick={() => void openMemories()}>Manage memory</button></div>
                )}
                {m.analysis && <div className="trace">▦ Computed from {m.analysis.filename ?? "the spreadsheet"} with pandas in the sandbox</div>}
                {m.webError && <div className="memory-note warn">🌐 Web search didn’t work ({m.webError}), so this answer is from the model alone.</div>}
                {m.linkErrors?.map((e) => <div key={e} className="memory-note warn">🔗 Couldn’t read {e}</div>)}
                {Boolean(m.recalled) && <div className="memory-note">🧠 Used {m.recalled === 1 ? "an earlier chat" : `${m.recalled} earlier chats`} for context</div>}
                {(m.web || m.cached || m.tool || (m.searchQuery && m.pending)) && (
                  <div className="trace">{m.web ? (chatScope === "general" ? "🌐 Answer uses web search results" : "🌐 Not in your documents, so this answer comes from web search") : m.cached ? "⚡ Instant answer from cache (same question asked before)" : m.tool ? `Used tool: ${m.tool}` : `Searching: “${m.searchQuery}”`}</div>
                )}
                {m.reasoning ? (
                  <details className="reasoning" open={m.pending && !m.content}>
                    <summary>{m.pending && !m.content ? "Thinking…" : "Reasoning"}</summary>
                    <p>{m.reasoning.trim()}</p>
                  </details>
                ) : null}
                {m.content ? <div className={`answer-text ${m.pending ? "streaming" : ""}`}><Markdown text={m.content} runCode={m.pending ? undefined : runCode} askCode={m.pending ? undefined : askAboutCode} /></div>
                  : m.pending && !m.reasoning ? <div className="answer-loading"><span className="typing" aria-label="Thinking"><i /><i /><i /></span><span>{chatScope === "general" ? (chatSheet ? `Writing and running pandas code on ${chatSheet.filename}…` : "Thinking…") : "Finding relevant pages…"}</span></div> : null}
                {m.analysis && !m.pending && <AnalysisView result={m.analysis.result} code={m.analysis.code} attempts={m.analysis.attempts} />}
                {m.error && <p className="ask-error" role="alert">{m.error}</p>}
                {!m.pending && (m.model || m.speed || m.at) && (
                  <span className="bubble-model">
                    {[timeLabel(m.at),
                      chatScope === "general" && m.model ? (m.switchedToVision ? `📷 ${m.model} (can see photos)` : m.model) : null,
                      m.speed ? `${m.speed.tokens_per_second} tok/s` : null,
                      m.speed ? `${m.speed.seconds} s` : null,
                      m.speed && m.speed.load_seconds >= 1 ? `model load ${m.speed.load_seconds} s` : null].filter(Boolean).join(" · ")}
                  </span>
                )}
                {!m.pending && m.content && (
                  <span className="answer-actions">
                    <button type="button" className="speak-button" onClick={() => void copyAnswer(m.id, m.content)}>{copiedId === m.id ? "✓ Copied" : "⧉ Copy"}</button>
                    {chatScope === "general" && m.id === lastAssistantId && !asking && sessionId && !m.analysis && (
                      <button type="button" className="speak-button" onClick={() => void sendQuestion("", false, { regenerate: true })} title="Answer again">↻ Regenerate</button>
                    )}
                    {m.serverId && (
                      <>
                        <button type="button" className={`thumb ${m.feedback === "up" ? "on" : ""}`} onClick={() => void giveFeedback(m, "up")} aria-pressed={m.feedback === "up"} aria-label="Good answer" title="Good answer">👍</button>
                        <button type="button" className={`thumb ${m.feedback === "down" ? "on" : ""}`} onClick={() => void giveFeedback(m, "down")} aria-pressed={m.feedback === "down"} aria-label="Bad answer" title="Bad answer">👎</button>
                      </>
                    )}
                  </span>
                )}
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
                {m.id === lastAssistantId && !m.pending && !asking && sessionId && m.content && !m.error && (
                  suggestions[m.id] === undefined ? (
                    <button type="button" className="speak-button ideas-button" onClick={() => void loadSuggestions(m.id)} title="Suggest follow-up questions">💡 Follow-up ideas</button>
                  ) : suggestions[m.id] === "loading" ? (
                    <span className="ideas-loading"><span className="spinner small" /> Thinking of follow-ups…</span>
                  ) : (suggestions[m.id] as string[]).length > 0 ? (
                    <div className="ideas" role="group" aria-label="Follow-up questions">
                      {(suggestions[m.id] as string[]).map((q) => (
                        <button type="button" key={q} className="doc-chip" onClick={() => void sendQuestion(q, false)}>{q}</button>
                      ))}
                    </div>
                  ) : <span className="ideas-loading">No follow-up ideas this time.</span>
                )}
              </div>
            ))}
            {awayFromBottom && messages.length > 0 && (
              <button type="button" className="jump-latest" onClick={jumpToLatest} aria-label="Scroll to the latest message">↓ Latest</button>
            )}
            <div ref={threadEndRef} />
          </div>
          {attachments.length > 0 && (
            <ul className="attach-chips" aria-live="polite">
              {attachments.map((a) => (
                <li key={a.id} className={a.state}>
                  {a.state === "working" ? <span className="spinner small" /> : a.state === "done" ? "✓" : "!"}
                  <strong>{a.name}</strong><span>{a.note}</span>
                  {a.state !== "working" && <button type="button" onClick={() => setAttachments((all) => all.filter((x) => x.id !== a.id))} aria-label="Dismiss">×</button>}
                </li>
              ))}
            </ul>
          )}
          {chatScope === "general" && chatSheet && (
            <div className="sheet-pin" role="status">
              <span aria-hidden="true">▦</span>
              <span className="sheet-pin-text"><strong>{chatSheet.filename}</strong> Questions are answered by code run on this spreadsheet.</span>
              <button type="button" onClick={() => setChatSheet(null)} disabled={asking} aria-label={`Unpin ${chatSheet.filename}`} title="Back to normal chat">×</button>
            </div>
          )}
          {photos.length > 0 && (
            <div className="photo-tray" aria-label="Photos to send">
              {photos.map((src, i) => (
                <span className="photo-thumb" key={i}>
                  <img src={src} alt={`Photo ${i + 1} to send`} />
                  <button type="button" onClick={() => setPhotos((all) => all.filter((_, j) => j !== i))} aria-label={`Remove photo ${i + 1}`}>×</button>
                </span>
              ))}
              <span className="photo-hint">Sent with your next message{!question.trim() ? " (or just press ➤)" : ""}</span>
            </div>
          )}
          {editing && (
            <div className="editing-bar">✎ Editing your question. Send to replace it and get a new answer. <button type="button" onClick={cancelEdit}>Cancel</button></div>
          )}
          {slashQuery !== null && (
            <div className="prompt-menu" id="prompt-menu" role="listbox" aria-label="Saved prompts">
              {promptMatches.length === 0 && (
                <p className="prompt-empty">{savedPrompts.length ? "No saved prompt matches." : "No saved prompts yet. Save text you type often, like \"Review this code for bugs:\"."}</p>
              )}
              {promptMatches.map((p, i) => (
                <div key={p.id} className={`prompt-item ${i === pick ? "active" : ""}`} role="option" aria-selected={i === pick}
                  onMouseEnter={() => setPromptPick(i)}>
                  <button type="button" className="prompt-use" onClick={() => applyPrompt(p)}>
                    <strong>{p.title}</strong><span>{p.text}</span>
                  </button>
                  <button type="button" className="prompt-tool" onClick={() => { setPromptError(""); setPromptForm({ id: p.id, title: p.title, text: p.text }); }} aria-label={`Edit prompt ${p.title}`} title="Edit">✎</button>
                  <button type="button" className="prompt-tool" onClick={() => void deletePrompt(p)} aria-label={`Delete prompt ${p.title}`} title="Delete">×</button>
                </div>
              ))}
              <button type="button" className="prompt-new" onClick={() => { setPromptError(""); setPromptForm({ title: slashQuery ? question.slice(1).trim() : "", text: "" }); }}>＋ Save a new prompt</button>
              <p className="prompt-hint">↑↓ choose · Enter insert · Esc cancel</p>
            </div>
          )}
          <form className="question-form composer" onSubmit={askQuestion}>
            <div className="question-row">
              <input ref={attachRef} className="file-input" type="file" multiple accept="application/pdf,.pdf,.csv,.tsv,.xlsx,.xlsm,image/*" onChange={(event) => void attachFiles(event)} aria-label="Attach photos, PDF, CSV or Excel files" />
              <input ref={cameraRef} className="file-input" type="file" accept="image/*" capture="environment" onChange={(event) => void takePhoto(event)} aria-label="Take a photo" />
              <button type="button" className="attach-button" onClick={() => attachRef.current?.click()} disabled={asking} title="Attach photos, a PDF, CSV or Excel file" aria-label="Attach a file">📎</button>
              <button type="button" className="attach-button camera-button" onClick={() => cameraRef.current?.click()} disabled={asking} title="Take a photo" aria-label="Take a photo">📷</button>
              <textarea id="document-question" ref={composerRef} rows={1} className={chatScope === "general" && codeMode ? "code-input" : undefined} aria-label={messages.length ? "Ask a follow-up" : "Type a message"} value={question}
                onChange={(event) => { setQuestion(event.target.value); setPromptPick(0); }}
                aria-autocomplete="list" aria-expanded={slashQuery !== null} aria-controls="prompt-menu"
                onKeyDown={(event) => {
                  // Enter sends, Shift+Enter is a new line. On touch screens Enter is a new line; ➤ sends.
                  const sendKey = event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing
                    && !window.matchMedia("(pointer: coarse)").matches;
                  if (slashQuery === null) {
                    if (sendKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit(); }
                    return;
                  }
                  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
                    event.preventDefault();
                    const n = promptMatches.length || 1;
                    setPromptPick((pick + (event.key === "ArrowDown" ? 1 : n - 1)) % n);
                  } else if ((event.key === "Enter" || event.key === "Tab") && promptMatches[pick]) {
                    event.preventDefault();
                    applyPrompt(promptMatches[pick]);
                  } else if (event.key === "Escape") {
                    event.stopPropagation();
                    setQuestion("");
                  } else if (sendKey) {
                    event.preventDefault();
                    event.currentTarget.form?.requestSubmit();
                  }
                }} placeholder={chatScope === "general" ? (chatSheet ? `Ask about ${chatSheet.filename}…` : codeMode ? "Describe the code you need, or paste code or an error…" : "Message the assistant, or paste a link…") : chatScope === "workspace" ? "Ask about your documents…" : `Ask about ${result?.filename ?? "this document"}…`} maxLength={chatScope === "general" ? 4000 : 1000} autoComplete="off" />
              {voiceEnabled && (
                <button className={`mic-button ${recording ? "recording" : ""}`} type="button" onClick={() => void toggleRecording()} disabled={asking || transcribing} aria-label={recording ? "Stop recording" : "Ask by voice"} title={recording ? "Click to stop and send" : "Ask by voice"}>
                  {transcribing ? <span className="spinner small" /> : recording ? "■" : "🎙"}
                </button>
              )}
              {asking
                ? <button className="ask-button stop" type="button" onClick={() => abortRef.current?.abort()} aria-label="Stop the answer">■</button>
                : <button className="ask-button" type="submit" disabled={!question.trim() && !(chatScope === "general" && photos.length)} aria-label="Send">➤</button>}
            </div>
          </form>
          {webAvailable && (
            <label className="web-toggle" title={chatScope === "general" ? "Search the web and give the results to the model. This sends the question to public search engines." : "If your documents don't answer, search the web. This sends the question to public search engines."}>
              <input type="checkbox" checked={allowWeb} onChange={(event) => setAllowWeb(event.target.checked)} disabled={asking} />
              {chatScope === "general" ? "🌐 Search the web for answers" : "🌐 Allow web search when the documents don't have the answer"} <span>(sends the question to search engines)</span>
            </label>
          )}
          {recording && <p className="voice-hint"><span className="rec-dot" /> Listening… click ■ to stop and send.</p>}
          {transcribing && <p className="voice-hint">Transcribing your question locally…</p>}
          {voiceError && <p className="ask-error" role="alert">{voiceError}</p>}
          {askError && <p className="ask-error" role="alert">{askError}</p>}
          </div>
          </div>
          {instructionsOpen && (
            <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setInstructionsOpen(false); }}>
              <div className="modal" role="dialog" aria-modal="true" aria-labelledby="instructions-title">
                <h3 id="instructions-title">Custom instructions</h3>
                <p className="modal-hint">Tell the assistant about you and how to answer. Used in every Just chat.</p>
                <label className="modal-check">
                  <input type="checkbox" checked={pastChats} onChange={(event) => void savePastChats(event.target.checked)} />
                  Use relevant earlier chats as memory <span>(searches your past Just chats on this computer)</span>
                </label>
                <textarea value={instructions} onChange={(event) => { setInstructions(event.target.value); setInstructionsState("idle"); }} maxLength={1500} rows={7} autoFocus
                  placeholder={"e.g.\n- I'm a Java developer learning Python.\n- Reply in simple English (or Hindi).\n- Keep answers short; use examples."} />
                <div className="modal-row">
                  <span className="modal-count">{instructions.length} / 1500</span>
                  {instructionsState === "error" && <span className="modal-error">Could not save. Try again.</span>}
                  {instructionsState === "saved" && <span className="modal-ok">✓ Saved</span>}
                  <button type="button" className="ghost-button" onClick={() => setInstructionsOpen(false)}>Cancel</button>
                  <button type="button" className="ask-button" onClick={() => void saveInstructions()} disabled={instructionsState === "saving" || instructions === instructionsSaved}>Save</button>
                </div>
              </div>
            </div>
          )}
          {shortcutsOpen && (
            <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setShortcutsOpen(false); }}>
              <div className="modal shortcuts" role="dialog" aria-modal="true" aria-labelledby="shortcuts-title">
                <h3 id="shortcuts-title">Keyboard shortcuts</h3>
                <dl>
                  {[["Enter", "Send"], ["Shift + Enter", "New line"], ["/", "Jump to the message box; at its start, saved prompts"],
                    ["Ctrl + Shift + O", "New chat"], ["Ctrl + K", "Search chats"], ["↑ ↓ then Enter", "Pick a saved prompt"],
                    ["Esc", "Stop the answer, or close a dialog"], ["?", "This list"]].map(([keys, what]) => (
                    <div key={keys}><dt>{keys.split(" + ").map((k, i) => <span key={k}>{i > 0 && " + "}<kbd>{k}</kbd></span>)}</dt><dd>{what}</dd></div>
                  ))}
                </dl>
                <div className="modal-row"><span className="modal-count">On a phone, Enter adds a new line and ➤ sends.</span>
                  <button type="button" className="ghost-button" onClick={() => setShortcutsOpen(false)}>Close</button></div>
              </div>
            </div>
          )}
          {promptForm && (
            <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setPromptForm(null); }}>
              <div className="modal" role="dialog" aria-modal="true" aria-labelledby="prompt-title">
                <h3 id="prompt-title">{promptForm.id ? "Edit prompt" : "Save a prompt"}</h3>
                <p className="modal-hint">Type <kbd>/</kbd> in the message box to insert it. End it with ":" to add your own text after it.</p>
                <input className="modal-input" value={promptForm.title} maxLength={80} autoFocus placeholder="Name, e.g. Code review" aria-label="Prompt name"
                  onChange={(event) => { setPromptForm({ ...promptForm, title: event.target.value }); setPromptError(""); }} />
                <textarea value={promptForm.text} maxLength={4000} rows={6} aria-label="Prompt text"
                  onChange={(event) => { setPromptForm({ ...promptForm, text: event.target.value }); setPromptError(""); }}
                  placeholder={"e.g. Review this code for bugs, security problems and readability. Suggest fixes:"} />
                <div className="modal-row">
                  <span className="modal-count">{promptForm.text.length} / 4000</span>
                  {promptError && <span className="modal-error">{promptError}</span>}
                  <button type="button" className="ghost-button" onClick={() => setPromptForm(null)}>Cancel</button>
                  <button type="button" className="ask-button" onClick={() => void savePrompt()} disabled={!promptForm.title.trim() || !promptForm.text.trim()}>Save</button>
                </div>
              </div>
            </div>
          )}
          {projectForm && (
            <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setProjectForm(null); }}>
              <div className="modal" role="dialog" aria-modal="true" aria-labelledby="project-title">
                <h3 id="project-title">{projectForm.id ? "Edit project" : "New project"}</h3>
                <p className="modal-hint">Group related chats. The instructions are added to every chat in this project, on top of your ⚙ Instructions.</p>
                <input className="modal-input" value={projectForm.name} maxLength={100} autoFocus placeholder="Project name, e.g. Java interview prep"
                  aria-label="Project name" onChange={(event) => { setProjectForm({ ...projectForm, name: event.target.value }); setProjectError(""); }}
                  onKeyDown={(event) => { if (event.key === "Enter") void saveProject(); }} />
                <textarea value={projectForm.instructions} maxLength={3000} rows={6} aria-label="Project instructions"
                  onChange={(event) => setProjectForm({ ...projectForm, instructions: event.target.value })}
                  placeholder={"e.g.\n- I'm preparing for Spring Boot interviews.\n- Use Java 21 and short code examples.\n- End with one practice question."} />
                <div className="modal-row">
                  <span className="modal-count">{projectForm.instructions.length} / 3000</span>
                  {projectError && <span className="modal-error">{projectError}</span>}
                  {projectForm.id && <button type="button" className="ghost-button danger" onClick={() => void deleteProject(projectForm)}>Delete</button>}
                  <button type="button" className="ghost-button" onClick={() => setProjectForm(null)}>Cancel</button>
                  <button type="button" className="ask-button" onClick={() => void saveProject()} disabled={!projectForm.name.trim()}>Save</button>
                </div>
              </div>
            </div>
          )}
          {memoriesOpen && (
            <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setMemoriesOpen(false); }}>
              <div className="modal" role="dialog" aria-modal="true" aria-labelledby="memory-title">
                <h3 id="memory-title">Memory</h3>
                <p className="modal-hint">Facts used in every Just chat. Say “Remember that …” in a chat, or add one here.</p>
                <form className="memory-add" onSubmit={(event) => void addMemory(event)}>
                  <input value={memoryDraft} onChange={(event) => setMemoryDraft(event.target.value)} maxLength={300} placeholder="e.g. I work as a Java developer" aria-label="New memory" autoFocus />
                  <button type="submit" className="ask-button" disabled={memoryDraft.trim().length < 3}>Add</button>
                </form>
                {memories.length === 0 ? <p className="thread-empty">Nothing remembered yet.</p> : (
                  <ul className="memory-list">
                    {memories.map((m) => (
                      <li key={m.id}>
                        <span>{m.text}</span>
                        <button type="button" className="icon-button danger" onClick={() => void forgetMemory(m.id)} aria-label={`Forget: ${m.text}`} title="Forget">×</button>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="modal-row">
                  <span className="modal-count">{memories.length} / 100</span>
                  {memoryError && <span className="modal-error">{memoryError}</span>}
                  {memories.length > 0 && <button type="button" className="ghost-button danger" onClick={() => void forgetAllMemories()}>Forget everything</button>}
                  <button type="button" className="ghost-button" onClick={() => setMemoriesOpen(false)}>Close</button>
                </div>
              </div>
            </div>
          )}
        </section>
      )}
      {view === "docs" && (<>
      <section className="workspace" aria-label="PDF summarization">
        <div className="panel upload-panel">
          <div className="panel-heading"><div><span className="step">STEP 01</span><h2>Add files</h2></div><span className="file-kind">PDF · CSV · EXCEL · MAX 20 MB</span></div>
          <form onSubmit={submit}>
            <input ref={inputRef} className="file-input" type="file" multiple accept="application/pdf,.pdf,.csv,.tsv,.xlsx,.xlsm" onChange={selectFile} aria-label="Choose PDF, CSV or Excel files" />
            <button className={`dropzone ${file ? "has-file" : ""} ${dragging ? "dragging" : ""}`} type="button" onClick={() => inputRef.current?.click()} disabled={busy}
              onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(event) => { event.preventDefault(); setDragging(false); const dropped = Array.from(event.dataTransfer.files); if (dropped.length) void handleFiles(dropped); }}>
              <span className="upload-icon">📎</span>
              <span className="drop-title">{dragging ? "Drop to upload" : file ? file.name : "Choose PDFs or spreadsheets"}</span>
              <span className="drop-hint">{file ? `${(file.size / (1024 * 1024)).toFixed(2)} MB · tap to change` : "or drag them here"}</span>
            </button>
            <button className="submit" type="submit" disabled={!file || busy}>
              {phase === "uploading" ? "Uploading…" : phase === "processing" ? "Reading and indexing…" : "Upload and prepare document"}
              {!busy && <span aria-hidden="true">↗</span>}
            </button>
          </form>
          {queue.length > 0 && (
            <ul className="upload-queue" aria-live="polite">
              {queue.map((q) => (
                <li key={q.id} className={q.status}>
                  <span className="queue-name">{q.kind === "sheet" ? "▦" : q.kind === "pdf" ? "▤" : "?"} {q.name}</span>
                  <span className="queue-status">{q.status === "uploading" ? "uploading…" : q.status === "waiting" ? "waiting" : q.message ?? q.status}</span>
                </li>
              ))}
              <li className="queue-clear"><button type="button" className="icon-button" onClick={() => setQueue([])}>Clear list</button></li>
            </ul>
          )}
          <p className="privacy-note"><span>⌑</span> Everything is processed on this computer.</p>
        </div>
        <div className="panel result-panel" aria-live="polite">
          <div className="panel-heading"><div><span className="step">STEP 02</span><h2>Your document</h2></div>{result?.status === "completed" && <span className="doc-ready"><span className="status-pill">READY</span><button type="button" className="ghost-button" onClick={() => { if (chatScope !== "document") switchScope("document"); setView("chat"); }}>💬 Chat about it</button></span>}</div>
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
      <section className="panel history-panel">
        <div className="panel-heading">
          <div><span className="step">YOUR WORKSPACE</span><h2>Recent documents</h2></div>
          {documents.length > 3 && (
            <input className="doc-search" type="search" value={docFilter} onChange={(event) => setDocFilter(event.target.value)} placeholder="Search documents…" aria-label="Search documents" />
          )}
          <div className="chat-controls">
            {completedDocuments.length > 1 && <button className="ghost-button" type="button" onClick={() => { switchScope("workspace"); setView("chat"); }}>Ask across all ↗</button>}
            <span className="file-kind">{documents.length} SAVED</span>
          </div>
        </div>
        {(tags.length > 0 || collections.length > 0) && documents.length > 0 && (
          <div className="label-filter" role="group" aria-label="Filter by collection or tag">
            <button type="button" className={`doc-chip ${docGroup === "" ? "on" : ""}`} onClick={() => setDocGroup("")} aria-pressed={docGroup === ""}>All</button>
            {collections.map((c) => (
              <button type="button" key={`c${c.id}`} className={`doc-chip ${docGroup === `c:${c.id}` ? "on" : ""}`} aria-pressed={docGroup === `c:${c.id}`}
                onClick={() => setDocGroup(docGroup === `c:${c.id}` ? "" : `c:${c.id}`)} title={c.description ?? `Collection · ${c.document_count} documents`}>📁 {c.name} <small>{c.document_count}</small></button>
            ))}
            {tags.map((t) => (
              <button type="button" key={`t${t.id}`} className={`doc-chip ${docGroup === `t:${t.id}` ? "on" : ""}`} aria-pressed={docGroup === `t:${t.id}`}
                onClick={() => setDocGroup(docGroup === `t:${t.id}` ? "" : `t:${t.id}`)}>#{t.name} <small>{t.document_count}</small></button>
            ))}
          </div>
        )}
        {documents.length === 0 ? <p className="history-empty">Uploaded documents will appear here.</p> : (
          <div className="history-list">
            {visibleDocuments.length === 0 && (
              <p className="history-empty">No documents match{docFilter.trim() ? ` “${docFilter}”` : " this filter"}.</p>
            )}
            {visibleDocuments.map((document) => (
              <div className={`history-item ${selectedId === document.document_id ? "selected" : ""}`} key={document.document_id}>
                <button className={`history-row ${selectedId === document.document_id ? "selected" : ""}`} type="button" onClick={() => { setDocMenu(null); void openDocument(document.document_id); }} title={document.filename}>
                  <span className="doc-icon" aria-hidden="true">📄</span>
                  <span className="doc-info"><strong>{document.filename}</strong><small>{new Date(document.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric" })}
                    {document.tag_ids?.map((id) => tagName(id) && <span className="tag-chip" key={id}>#{tagName(id)}</span>)}</small></span>
                  <span className={`status-dot ${document.status}`} title={document.status} aria-label={document.status} />
                </button>
                <div className="row-menu">
                  <button type="button" className="icon-button menu-button" onClick={() => setDocMenu((open) => open === document.document_id ? null : document.document_id)} aria-haspopup="menu" aria-expanded={docMenu === document.document_id} aria-label={`Actions for ${document.filename}`}>⋮</button>
                  {docMenu === document.document_id && (
                    <div className="menu" role="menu">
                      {document.status === "completed" && <button type="button" role="menuitem" onClick={() => { setDocMenu(null); void openDocument(document.document_id).then(() => setView("chat")); }}>💬 Chat about it</button>}
                      <button type="button" role="menuitem" onClick={() => { setDocMenu(null); void openDocument(document.document_id); }}>📄 Open</button>
                      <button type="button" role="menuitem" onClick={() => { setDocMenu(null); setLabelError(""); setOrganizeDoc(document.document_id); }}>🏷 Tags & collections</button>
                      <button type="button" role="menuitem" onClick={() => { setDocMenu(null); void renameDocument(document.document_id, document.filename); }}>✎ Rename</button>
                      <button type="button" role="menuitem" className="danger" disabled={document.status === "processing"} onClick={() => { setDocMenu(null); void deleteDocument(document.document_id, document.filename); }}>🗑 Delete</button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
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
            <div className="insight-sections">
              <details>
                <summary>Summary</summary>
                <p className="insight-summary">{insights.executive_summary}</p>
              </details>
              {!!insights.entities?.length && (
                <details>
                  <summary>Key facts, people and amounts <small>{insights.entities.length}</small></summary>
                  <div className="entity-groups">
                    {Object.entries(insights.entities.reduce<Record<string, Entity[]>>((groups, entity) => {
                      (groups[entity.type] ??= []).push(entity);
                      return groups;
                    }, {})).map(([type, items]) => (
                      <div className="entity-group" key={type}>
                        <span className="group-label">{ENTITY_LABELS[type] ?? type}</span>
                        <div className="entity-chips">
                          {items.map((entity) => <span className={`entity-chip ${entity.type}`} key={entity.name} title={entity.detail || undefined}>{entity.name}</span>)}
                        </div>
                      </div>
                    ))}
                  </div>
                </details>
              )}
              <details>
                <summary>Timeline <small>{insights.timeline?.length ?? 0}</small></summary>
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
              </details>
            </div>
          )}
        </section>
      )}
      </>)}
      {view === "data" && (<>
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
                <button type="button" className="icon-button" onClick={() => askSheetInChat(dataset)} aria-label={`Ask about ${dataset.filename} in the chat`} title="Ask in the chat">💬</button>
                <button type="button" className="icon-button" onClick={() => void renameDataset()} aria-label={`Rename ${dataset.filename}`} title="Rename">✎</button>
                <button type="button" className="icon-button danger" onClick={() => void deleteDataset()} aria-label={`Delete ${dataset.filename}`} title="Delete" disabled={dataBusy}>🗑</button>
              </span>
            </p>
            <div className="data-sessions" aria-label="Saved chats about this spreadsheet">
              <span className="step">CHATS</span>
              <button type="button" className={`doc-chip ${dataSessionId === null ? "on" : ""}`} onClick={newDataChat} disabled={dataBusy}>+ New chat</button>
              {dataSessions.map((row) => (
                <span key={row.session_id} className={`doc-chip data-session ${dataSessionId === row.session_id ? "on" : ""}`}>
                  <button type="button" onClick={() => void openDataSession(row.session_id)} disabled={dataBusy} title={row.title}>{row.title}</button>
                  <button type="button" className="chip-x" onClick={() => void deleteDataChat(row)} disabled={dataBusy} aria-label={`Delete chat ${row.title}`} title="Delete chat">×</button>
                </span>
              ))}
            </div>
          </>
        )}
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
                  <div className="answer-text"><Markdown text={a.answer ?? ""} /></div>
                  <AnalysisView result={a.result} code={a.code} attempts={a.attempts} />
                </div>
              )}
            </div>
          ))}
        </div>
        {dataset && (
          <form className="question-form" onSubmit={askDataset}>
            <div className="question-row">
              <input value={dataQuestion} onChange={(event) => setDataQuestion(event.target.value)} placeholder={analyses.length ? "Ask a follow-up…" : "e.g. Which region had the highest total revenue?"} maxLength={1000} autoComplete="off" aria-label="Question about the spreadsheet" />
              <button className="ask-button" type="submit" disabled={dataQuestion.trim().length < 3 || dataBusy}>{dataBusy ? "Working…" : "Analyse"}<span aria-hidden="true">↗</span></button>
            </div>
          </form>
        )}
        {dataError && <p className="ask-error" role="alert">{dataError}</p>}
      </section>
      </>)}
      {organizeDoc !== null && (() => {
        const doc = documents.find((d) => d.document_id === organizeDoc);
        if (!doc) return null;
        return (
          <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setOrganizeDoc(null); }}>
            <div className="modal organize" role="dialog" aria-modal="true" aria-labelledby="organize-title">
              <h3 id="organize-title">🏷 {doc.filename}</h3>
              <p className="modal-hint">Collections group documents (e.g. Work, Bills). Tags are quick labels. Filter the list by either, or search only a collection in “All documents” chat.</p>
              {(["collection", "tag"] as const).map((kind) => {
                const labels = kind === "tag" ? tags : collections;
                const mine = (kind === "tag" ? doc.tag_ids : doc.collection_ids) ?? [];
                return (
                  <fieldset key={kind} className="label-set">
                    <legend>{kind === "tag" ? "Tags" : "Collections"}</legend>
                    {labels.length === 0 && <p className="modal-hint">None yet.</p>}
                    {labels.map((label) => (
                      <span className="label-row" key={label.id}>
                        <label><input type="checkbox" checked={mine.includes(label.id)} onChange={(event) => void toggleLabel(kind, label.id, doc.document_id, event.target.checked)} />
                          {kind === "tag" ? `#${label.name}` : `📁 ${label.name}`} <small>{label.document_count}</small></label>
                        <button type="button" className="icon-button" onClick={() => void deleteLabel(kind, label)} aria-label={`Delete ${kind} ${label.name}`} title={`Delete this ${kind}`}>×</button>
                      </span>
                    ))}
                    <form className="label-new" onSubmit={(event) => { event.preventDefault(); void createLabel(kind, doc.document_id); }}>
                      <input value={kind === "tag" ? newTag : newCollection} maxLength={kind === "tag" ? 50 : 100}
                        onChange={(event) => (kind === "tag" ? setNewTag : setNewCollection)(event.target.value)}
                        placeholder={kind === "tag" ? "New tag, e.g. finance" : "New collection, e.g. Work"} aria-label={`New ${kind}`} />
                      <button type="submit" className="ghost-button" disabled={!(kind === "tag" ? newTag : newCollection).trim()}>Add</button>
                    </form>
                  </fieldset>
                );
              })}
              <div className="modal-row">
                {labelError && <span className="modal-error">{labelError}</span>}
                <button type="button" className="ask-button" onClick={() => setOrganizeDoc(null)}>Done</button>
              </div>
            </div>
          </div>
        );
      })()}
      {statsOpen && (
        <div className="modal-backdrop" onClick={(event) => { if (event.target === event.currentTarget) setStatsOpen(false); }}>
          <div className="modal stats" role="dialog" aria-modal="true" aria-labelledby="stats-title">
            <h3 id="stats-title">📊 Your workspace</h3>
            {!stats ? <div className="answer-loading"><span className="spinner" /><span>Counting…</span></div> : (
              <>
                <div className="stat-tiles">
                  {[["Questions asked", stats.statistics.questions], ["Chats", stats.statistics.total_chats],
                    ["Documents", `${stats.statistics.processed_documents}/${stats.statistics.total_documents}`], ["Memories", stats.statistics.memories]]
                    .map(([label, value]) => <div className="stat-tile" key={label as string}><strong>{value}</strong><span>{label}</span></div>)}
                </div>
                <h4>Questions per day · last 14 days</h4>
                {(() => {
                  const peak = Math.max(1, ...stats.timeline.map((d) => d.questions));
                  return (
                    <div className="day-bars" role="img" aria-label={`Questions per day: ${stats.timeline.map((d) => `${d.date} ${d.questions}`).join(", ")}`}>
                      {stats.timeline.map((d) => (
                        <span key={d.date} className="day-bar" title={`${new Date(d.date + "T00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })}: ${d.questions}`}>
                          <i style={{ height: `${Math.max(d.questions ? 6 : 2, (d.questions / peak) * 100)}%` }} />
                        </span>
                      ))}
                    </div>
                  );
                })()}
                <div className="stats-columns">
                  <div>
                    <h4>Chats by kind</h4>
                    <ul className="stats-list">
                      <li><span>💬 Just chat</span><b>{stats.chats_by_kind.general ?? 0}</b></li>
                      <li><span>📄 Documents</span><b>{stats.chats_by_kind.documents ?? 0}</b></li>
                      <li><span>▦ Data</span><b>{stats.chats_by_kind.data ?? 0}</b></li>
                      <li><span>👍 / 👎 answers</span><b>{stats.feedback.up} / {stats.feedback.down}</b></li>
                    </ul>
                  </div>
                  <div>
                    <h4>Most-asked documents</h4>
                    {stats.most_asked_documents.length === 0 ? <p className="modal-hint">No document questions yet.</p> : (
                      <ul className="stats-list">
                        {stats.most_asked_documents.map((d) => <li key={d.document_id}><span>{d.filename}</span><b>{d.questions}</b></li>)}
                      </ul>
                    )}
                  </div>
                </div>
              </>
            )}
            <div className="modal-row">
              <span className="modal-hint">Export saves document names, tags, collections and chats as JSON.</span>
              <button type="button" className="ghost-button" onClick={() => void exportWorkspace()}>⤓ Export workspace</button>
              <button type="button" className="ask-button" onClick={() => setStatsOpen(false)}>Close</button>
            </div>
          </div>
        </div>
      )}
      {view !== "chat" && <footer><span>LITTLE AGENT LAB{systemStatus?.version ? ` · v${systemStatus.version}` : ""}</span><span>Local tools. Small experiments. Useful results.</span></footer>}
    </main>
  );
}
