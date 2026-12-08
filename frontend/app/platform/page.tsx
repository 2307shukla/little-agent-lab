"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import "../agents/agents.css";
import "./platform.css";

const BUILD_API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const API = typeof window !== "undefined" && window.location.protocol === "https:" ? "/api" : BUILD_API;

type Json = any; // eslint-disable-line @typescript-eslint/no-explicit-any
type Item = { id: number; name: string; data: Json; created_at: string };
type Agent = { id: number; name: string; role: string; lifecycle: string; workspace: string; rating: number | null;
  ratings: number; certification: { level: string; pass_rate: number } | null; shared: boolean };

const TABS = ["Dashboard", "Agents", "Workflow builder", "Tools", "Connectors", "Knowledge", "Memory", "Models",
  "Evaluate", "Multi-modal", "Autonomous", "Observability", "Governance", "Automation", "Inbox", "Admin"] as const;
type Tab = (typeof TABS)[number];

async function call<T = Json>(path: string, method = "GET", body?: unknown, form?: FormData): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    method, headers: body ? { "Content-Type": "application/json" } : undefined,
    body: form ?? (body ? JSON.stringify(body) : undefined),
  });
  if (response.status === 401 && window.location.protocol === "https:") {
    window.location.href = "/login?next=/platform";
    throw new Error("Please sign in.");
  }
  if (response.status === 204 || response.status === 202 && !response.headers.get("content-type")) return undefined as T;
  const type = response.headers.get("content-type") ?? "";
  const data = type.includes("json") ? await response.json().catch(() => null) : await response.text();
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: { msg: string }) => d.msg).join("; ") : `Request failed (${response.status})`);
  }
  return data as T;
}

function download(name: string, text: string, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  URL.revokeObjectURL(url);
}

/** Generic table for lists of flat-ish objects. */
function Table({ rows, cols, actions }: { rows: Json[]; cols?: string[]; actions?: (row: Json) => React.ReactNode }) {
  if (!rows?.length) return <p className="ag-muted">Nothing yet.</p>;
  const keys = cols ?? Object.keys(rows[0]).filter((k) => typeof rows[0][k] !== "object" || rows[0][k] === null).slice(0, 7);
  const cell = (v: Json) => v === null || v === undefined ? "—" : typeof v === "boolean" ? (v ? "✓" : "✗")
    : typeof v === "object" ? JSON.stringify(v).slice(0, 120) : String(v).slice(0, 160);
  return (
    <div className="pf-table-wrap"><table className="pf-table">
      <thead><tr>{keys.map((k) => <th key={k}>{k.replace(/_/g, " ")}</th>)}{actions && <th />}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={r.id ?? i}>{keys.map((k) => <td key={k}>{cell(k.includes(".") ? k.split(".").reduce((o, p) => o?.[p], r) : r[k])}</td>)}
        {actions && <td className="pf-actions">{actions(r)}</td>}</tr>)}</tbody>
    </table></div>
  );
}

function Kpi({ label, value }: { label: string; value: React.ReactNode }) {
  return <div className="ag-card"><span className="ag-cat">{label}</span><strong className="pf-kpi">{value}</strong></div>;
}

function Bars({ data, x, y }: { data: Json[]; x: string; y: string }) {
  const max = Math.max(1, ...data.map((d) => Number(d[y]) || 0));
  if (!data.length) return <p className="ag-muted">No data yet.</p>;
  return <div className="pf-bars">{data.map((d) => <div key={d[x]} title={`${d[x]}: ${d[y]}`}>
    <span style={{ height: `${(100 * (Number(d[y]) || 0)) / max}%` }} /><small>{String(d[x]).slice(5)}</small></div>)}</div>;
}

function Graph({ nodes, edges }: { nodes: Json[]; edges: Json[] }) {
  const size = 520, r = 200;
  const pos = new Map(nodes.map((n, i) => [n.id, { x: size / 2 + r * Math.cos((2 * Math.PI * i) / Math.max(1, nodes.length)),
    y: size / 2 + r * Math.sin((2 * Math.PI * i) / Math.max(1, nodes.length)) }]));
  if (!nodes.length) return <p className="ag-muted">Nothing to draw yet.</p>;
  const color: Record<string, string> = { agent: "#183e37", memory: "#7aa95c", topic: "#d79b3c", kb: "#4f7cac", entity: "#8a6fb3" };
  return <svg viewBox={`0 0 ${size} ${size}`} className="pf-graph" role="img" aria-label="Graph">
    {edges.map((e, i) => { const a = pos.get(e.source), b = pos.get(e.target); return a && b ? <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#9aa" strokeOpacity={0.4} /> : null; })}
    {nodes.map((n) => { const p = pos.get(n.id)!; return <g key={n.id}><circle cx={p.x} cy={p.y} r={6} fill={color[n.type] ?? "#666"} />
      <text x={p.x + 8} y={p.y + 4} fontSize={10} fill="currentColor">{String(n.label).slice(0, 28)}</text></g>; })}
  </svg>;
}

export default function PlatformPage() {
  const [tab, setTab] = useState<Tab>("Dashboard");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [unread, setUnread] = useState(0);
  const [live, setLive] = useState<string[]>([]);
  const [online, setOnline] = useState(1);

  const run = useCallback(async (fn: () => Promise<unknown>, done?: string) => {
    setBusy(true); setError(""); setNote("");
    try { await fn(); if (done) setNote(done); } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }, []);

  const loadAgents = useCallback(() => call<Agent[]>("/platform/agents").then(setAgents).catch(() => undefined), []);
  useEffect(() => { void loadAgents(); }, [loadAgents]);

  // Realtime: live event feed, notification badge and presence.
  useEffect(() => {
    const refresh = () => call<Item[]>("/platform/notifications").then((n) => setUnread(n.filter((x) => !x.data.read).length)).catch(() => undefined);
    void refresh();
    let source: EventSource | null = null;
    try {
      source = new EventSource(`${API}/platform/events`);
      const push = (ev: MessageEvent) => { setLive((l) => [`${new Date().toLocaleTimeString()} ${ev.type}: ${ev.data.slice(0, 110)}`, ...l].slice(0, 30)); if (ev.type === "notification") void refresh(); };
      ["run.completed", "run.failed", "run.awaiting_approval", "notification", "agent.lifecycle", "kb.synced", "custom"].forEach((t) => source!.addEventListener(t, push as EventListener));
      source.addEventListener("presence", (ev) => setOnline(JSON.parse((ev as MessageEvent).data).data?.count ?? 1));
    } catch { /* no SSE */ }
    const client = Math.random().toString(36).slice(2);
    const beat = () => call("/platform/presence", "POST", { client, page: "platform" }).then((p: Json) => setOnline(p.length)).catch(() => undefined);
    void beat();
    const timer = setInterval(beat, 30000);
    return () => { source?.close(); clearInterval(timer); };
  }, []);

  const props = { run, busy, agents, loadAgents, setNote };
  return (
    <main className="ag pf">
      <header className="ag-top">
        <a href="/" className="ag-brand"><span>L</span>little agent lab</a>
        <h1>Platform</h1>
        <span className="ag-muted" title="People on the platform now">👥 {online}</span>
        <button className="ag-secondary" onClick={() => setTab("Inbox")} title="Notifications">🔔 {unread || ""}</button>
        <a href="/agents" className="ag-back">Agents</a>
        <a href="/" className="ag-back">← Chat</a>
      </header>
      <nav className="ag-tabs" aria-label="Platform sections">
        {TABS.map((t) => <button key={t} className={tab === t ? "on" : ""} onClick={() => { setTab(t); setError(""); setNote(""); }}>{t}</button>)}
      </nav>
      {error && <p className="pf-error" role="alert">{error}</p>}
      {note && <p className="pf-note">{note}</p>}
      {tab === "Dashboard" && <Dashboard {...props} live={live} />}
      {tab === "Agents" && <AgentsTab {...props} />}
      {tab === "Workflow builder" && <WorkflowBuilder {...props} />}
      {tab === "Tools" && <ToolsTab {...props} />}
      {tab === "Connectors" && <ConnectorsTab {...props} />}
      {tab === "Knowledge" && <KnowledgeTab {...props} />}
      {tab === "Memory" && <MemoryTab {...props} />}
      {tab === "Models" && <ModelsTab {...props} />}
      {tab === "Evaluate" && <EvaluateTab {...props} />}
      {tab === "Multi-modal" && <MultiModalTab {...props} />}
      {tab === "Autonomous" && <AutonomousTab {...props} />}
      {tab === "Observability" && <ObservabilityTab {...props} />}
      {tab === "Governance" && <GovernanceTab {...props} />}
      {tab === "Automation" && <AutomationTab {...props} />}
      {tab === "Inbox" && <InboxTab {...props} />}
      {tab === "Admin" && <AdminTab {...props} />}
    </main>
  );
}

type P = { run: (fn: () => Promise<unknown>, done?: string) => Promise<void>; busy: boolean; agents: Agent[];
  loadAgents: () => Promise<void>; setNote: (s: string) => void };

function useLoad<T = Json>(path: string, deps: unknown[] = []): [T | null, () => void] {
  const [data, setData] = useState<T | null>(null);
  const load = useCallback(() => { call<T>(path).then(setData).catch(() => setData(null)); }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  return [data, load];
}

function AgentPick({ agents, value, onChange }: { agents: Agent[]; value: number; onChange: (n: number) => void }) {
  return <select value={value} onChange={(e) => onChange(Number(e.target.value))}>
    <option value={0}>Choose an agent…</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>;
}

// ------------------------------------------------------------------------------------------------
function Dashboard({ live }: P & { live: string[] }) {
  const [o] = useLoad("/platform/overview");
  const [health] = useLoad<Json[]>("/platform/health/agents");
  const [ready] = useLoad("/platform/readiness");
  if (!o) return <p className="ag-muted">Loading…</p>;
  const r = o.runs_14d;
  return <>
    <h3>Enterprise dashboard</h3>
    <div className="ag-kpis">
      <Kpi label="Agents" value={o.agents} /><Kpi label="Workflows" value={o.workflows} /><Kpi label="Runs (14 d)" value={r.runs} />
      <Kpi label="Error rate" value={`${r.error_rate}%`} /><Kpi label="p95 latency" value={`${r.p95_ms} ms`} />
      <Kpi label="Tokens" value={r.tokens.toLocaleString()} /><Kpi label="Est. cost" value={`$${r.cost}`} />
      <Kpi label="Cache hit rate" value={`${o.cache.hit_rate ?? 0}%`} /><Kpi label="Compliance" value={`${o.compliance_score}%`} />
      <Kpi label="Readiness" value={`${o.readiness}%`} /><Kpi label="Knowledge pages" value={o.kb_pages} /><Kpi label="Memories" value={o.memories} />
      <Kpi label="Custom tools" value={o.custom_tools} /><Kpi label="Connectors" value={o.connectors} /><Kpi label="Workspaces" value={o.workspaces} />
      <Kpi label="Awaiting approval" value={r.awaiting_approval} />
    </div>
    <div className="ag-two">
      <div><h3>Agent health</h3><Table rows={health ?? []} cols={["name", "state", "recent_runs", "failures", "avg_ms"]} /></div>
      <div><h3>Production readiness</h3><Table rows={ready?.agents ?? []} cols={["name", "lifecycle", "score"]} /></div>
    </div>
    <h3>Live activity</h3>
    <div className="pf-live">{live.length ? live.map((l, i) => <div key={i}>{l}</div>) : <span className="ag-muted">Waiting for events… run an agent to see them here.</span>}</div>
  </>;
}

// ------------------------------------------------------------------------------------------------
function AgentsTab({ run, busy, agents, loadAgents }: P) {
  const [workspace, setWorkspace] = useState("");
  const [workspaces, loadWs] = useLoad<Json[]>("/platform/workspaces");
  const [newWs, setNewWs] = useState("");
  const [market] = useLoad<Json[]>("/agents/marketplace");
  const [shareUrl, setShareUrl] = useState("");
  const [certFor, setCertFor] = useState(0);
  const [cases, setCases] = useState("What is 2+2? | 4\nSay hello | hello");
  const [streamOut, setStreamOut] = useState("");
  const [streamAgent, setStreamAgent] = useState(0);
  const [streamTask, setStreamTask] = useState("");
  const shown = agents.filter((a) => !workspace || a.workspace === workspace);
  const act = (fn: () => Promise<unknown>, msg: string) => run(async () => { await fn(); await loadAgents(); }, msg);

  async function stream() {
    setStreamOut("");
    const response = await fetch(`${API}/platform/agents/${streamAgent}/stream`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ task: streamTask }) });
    const reader = response.body?.getReader();
    const dec = new TextDecoder();
    let buf = "";
    while (reader) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split("\n\n"); buf = parts.pop() ?? "";
      for (const part of parts) {
        const ev = part.match(/^event: (.*)$/m)?.[1]; const data = part.match(/^data: (.*)$/m)?.[1] ?? "{}";
        const d = JSON.parse(data);
        setStreamOut((s) => s + (ev === "tool" ? `🔧 ${d.tool}(${String(d.input).slice(0, 80)}) → ${String(d.output).slice(0, 160)}\n`
          : ev === "model" ? `💭 ${String(d.text).slice(0, 200)}\n` : ev === "final" ? `\n✅ ${d.output}\n` : ev === "error" ? `❌ ${d.error}\n` : ""));
      }
    }
  }

  return <>
    <div className="ag-row pf-wrap">
      <label>Workspace <select value={workspace} onChange={(e) => setWorkspace(e.target.value)}><option value="">All</option>
        {(workspaces ?? []).map((w) => <option key={w.name} value={w.name}>{w.name} ({w.agents})</option>)}</select></label>
      <input placeholder="New workspace" value={newWs} onChange={(e) => setNewWs(e.target.value)} style={{ maxWidth: 200 }} />
      <button disabled={busy || !newWs} onClick={() => run(async () => { await call("/platform/workspaces", "POST", { name: newWs }); setNewWs(""); loadWs(); }, "Workspace created.")}>Add workspace</button>
    </div>
    <h3>Agent lifecycle, ratings, cloning, sharing</h3>
    <Table rows={shown} cols={["name", "workspace", "lifecycle", "rating", "ratings", "certification.level"]} actions={(a: Agent) => <>
      <select value={a.lifecycle} onChange={(e) => act(() => call(`/platform/agents/${a.id}/lifecycle`, "POST", { state: e.target.value }), "Lifecycle updated.")}>
        {["draft", "testing", "staging", "production", "retired"].map((s) => <option key={s}>{s}</option>)}</select>
      <select value={a.workspace} onChange={(e) => act(() => call(`/platform/agents/${a.id}/workspace`, "PUT", { workspace: e.target.value }), "Moved.")}>
        {(workspaces ?? []).map((w) => <option key={w.name}>{w.name}</option>)}</select>
      {[1, 2, 3, 4, 5].map((s) => <button key={s} className="ag-icon" title={`Rate ${s}`} onClick={() => act(() => call(`/platform/agents/${a.id}/rate`, "POST", { stars: s }), "Thanks for rating.")}>★</button>)}
      <button className="ag-secondary" onClick={() => act(() => call(`/platform/agents/${a.id}/clone`, "POST"), "Cloned.")}>Clone</button>
      <button className="ag-secondary" onClick={() => run(async () => { const s = await call(`/platform/agents/${a.id}/share`, "POST"); setShareUrl(s.url); await loadAgents(); })}>Share</button>
      <button className="ag-secondary" onClick={() => setCertFor(a.id)}>Certify</button>
    </>} />
    {shareUrl && <p className="pf-note">Share link (read-only, importable): <a href={shareUrl}>{shareUrl}</a></p>}
    {certFor > 0 && <div className="ag-form"><h3>Certification for {agents.find((a) => a.id === certFor)?.name}</h3>
      <label>Test cases — one per line: input | expected words (comma separated)<textarea rows={4} value={cases} onChange={(e) => setCases(e.target.value)} /></label>
      <button disabled={busy} onClick={() => run(async () => {
        const body = { cases: cases.split("\n").filter(Boolean).map((l) => { const [input, exp = ""] = l.split("|"); return { input: input.trim(), expect: exp.split(",").map((s) => s.trim()).filter(Boolean) }; }) };
        const r = await call(`/platform/agents/${certFor}/certify`, "POST", body); await loadAgents();
        throw new Error(r.certification ? `Certified ${r.certification.level} (${r.certification.pass_rate}%)` : `Not certified: pass rate ${r.benchmark.pass_rate}%`);
      })}>Run certification</button></div>}
    <h3>Real-time streaming run</h3>
    <div className="ag-form"><AgentPick agents={agents} value={streamAgent} onChange={setStreamAgent} />
      <textarea rows={2} placeholder="Task" value={streamTask} onChange={(e) => setStreamTask(e.target.value)} />
      <div className="ag-row"><button disabled={!streamAgent || !streamTask} onClick={() => void stream()}>Stream</button>
        <button className="ag-secondary" disabled={!streamAgent || !streamTask} onClick={() => run(async () => { const r = await call(`/platform/agents/${streamAgent}/background`, "POST", { task: streamTask }); setStreamOut(`Background run ${r.run_id} started; you will get a notification.`); })}>Run in background</button></div>
      {streamOut && <pre className="pf-pre">{streamOut}</pre>}</div>
    <h3>Agent marketplace (templates)</h3>
    <div className="ag-grid">{(market ?? []).slice(0, 12).map((t: Json) => <div className="ag-card" key={t.key}><span className="ag-cat">{t.category}</span><strong>{t.name}</strong><span className="ag-muted">{t.role}</span>
      <button onClick={() => act(() => call(`/agents/marketplace/${t.key}/install`, "POST"), `${t.name} added.`)}>Use template</button></div>)}</div>
    <h3>Import CrewAI agents (agents.yaml)</h3>
    <ImportCrew run={run} done={loadAgents} />
  </>;
}

function ImportCrew({ run, done }: { run: P["run"]; done: () => Promise<void> }) {
  const [yaml, setYaml] = useState("researcher:\n  role: Senior Researcher\n  goal: Find reliable facts\n  backstory: Careful and curious.");
  return <div className="ag-form"><textarea rows={5} value={yaml} onChange={(e) => setYaml(e.target.value)} />
    <button onClick={() => run(async () => { await call("/platform/import/crewai", "POST", { agents: yaml }); await done(); }, "Imported.")}>Import</button></div>;
}

// ------------------------------------------------------------------------------------------------
type Node = { agent_id: number; instruction: string; require_approval: boolean };

function WorkflowBuilder({ run, busy, agents }: P) {
  const [workflows, load] = useLoad<Json[]>("/agents/workflows");
  const [id, setId] = useState(0);
  const [name, setName] = useState("New workflow");
  const [nodes, setNodes] = useState<Node[]>([]);
  const [drag, setDrag] = useState<number | null>(null);
  const [versions, setVersions] = useState<Json[]>([]);
  const open = (w: Json) => { setId(w.id); setName(w.name); setNodes(w.steps); call(`/platform/workflows/${w.id}/versions`).then(setVersions).catch(() => setVersions([])); };
  const move = (from: number, to: number) => setNodes((n) => { const c = [...n]; const [x] = c.splice(from, 1); c.splice(to, 0, x); return c; });
  const save = () => run(async () => {
    const body = { name, description: "", steps: nodes };
    const w = id ? await call(`/agents/workflows/${id}`, "PUT", body) : await call("/agents/workflows", "POST", body);
    setId(w.id); load(); call(`/platform/workflows/${w.id}/versions`).then(setVersions).catch(() => undefined);
  }, "Saved (the previous definition was kept as a version).");
  const exportAs = (fw: string) => run(async () => download(`${fw}_${id}.py`, await call<string>(`/platform/workflows/${id}/export/${fw}`)));
  return <>
    <div className="ag-row pf-wrap">
      <select value={id} onChange={(e) => { const w = workflows?.find((x) => x.id === Number(e.target.value)); if (w) open(w); else { setId(0); setName("New workflow"); setNodes([]); setVersions([]); } }}>
        <option value={0}>+ New workflow</option>{(workflows ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>
      <input value={name} onChange={(e) => setName(e.target.value)} style={{ maxWidth: 260 }} />
      <button disabled={busy || !nodes.length || nodes.some((n) => !n.agent_id)} onClick={save}>Save</button>
      {id > 0 && <><button className="ag-secondary" onClick={() => exportAs("langgraph")}>Export LangGraph</button>
        <button className="ag-secondary" onClick={() => exportAs("crewai")}>Export CrewAI</button></>}
    </div>
    <p className="ag-muted">Drag cards to reorder. Use {"{input}"} for the workflow input and {"{previous}"} for the last step&apos;s output.</p>
    <div className="pf-canvas">
      <div className="pf-node pf-start">▶ Input</div>
      {nodes.map((n, i) => <div key={i} className="pf-flow">
        <span className="pf-arrow">→</span>
        <div className={`pf-node ${drag === i ? "dragging" : ""}`} draggable onDragStart={() => setDrag(i)} onDragOver={(e) => e.preventDefault()}
          onDrop={() => { if (drag !== null && drag !== i) move(drag, i); setDrag(null); }}>
          <div className="ag-row"><strong>Step {i + 1}</strong><button className="ag-icon" aria-label="Remove step" onClick={() => setNodes((x) => x.filter((_, j) => j !== i))}>✕</button></div>
          <AgentPick agents={agents} value={n.agent_id} onChange={(v) => setNodes((x) => x.map((s, j) => j === i ? { ...s, agent_id: v } : s))} />
          <textarea rows={3} value={n.instruction} onChange={(e) => setNodes((x) => x.map((s, j) => j === i ? { ...s, instruction: e.target.value } : s))} />
          <label className="ag-check"><input type="checkbox" checked={n.require_approval} onChange={(e) => setNodes((x) => x.map((s, j) => j === i ? { ...s, require_approval: e.target.checked } : s))} /> Human approval first</label>
        </div></div>)}
      <span className="pf-arrow">→</span>
      <button className="pf-node pf-add" onClick={() => setNodes((x) => [...x, { agent_id: agents[0]?.id ?? 0, instruction: x.length ? "Improve this: {previous}" : "Work on: {input}", require_approval: false }])}>+ Add step</button>
      <span className="pf-arrow">→</span><div className="pf-node pf-start">■ Output</div>
    </div>
    {id > 0 && <><h3>Workflow versions</h3><Table rows={versions} cols={["version", "name", "created_at"]} actions={(v) =>
      <button className="ag-secondary" onClick={() => run(async () => { const w = await call(`/platform/workflows/${id}/versions/${v.id}/restore`, "POST"); open(w); load(); }, "Restored.")}>Restore</button>} /></>}
  </>;
}

// ------------------------------------------------------------------------------------------------
function ToolsTab({ run, busy }: P) {
  const [tools, load] = useLoad<Item[]>("/platform/tools");
  const [market, loadMarket] = useLoad<Json[]>("/platform/tool-marketplace");
  const [plugins] = useLoad("/platform/plugins");
  const [f, setF] = useState({ name: "", type: "http", description: "", url: "", template: "", code: "", auth_env: "", published: false });
  const [testOut, setTestOut] = useState("");
  return <>
    <h3>Custom tool builder</h3>
    <div className="ag-form">
      <div className="ag-row"><input placeholder="name (lowercase_with_underscores)" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}><option value="http">HTTP API</option><option value="template">Text template</option><option value="python">Python (sandbox)</option></select></div>
      <input placeholder="What it does (agents read this)" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
      {f.type === "http" && <><input placeholder="https://api.example.com/search?q={input}" value={f.url} onChange={(e) => setF({ ...f, url: e.target.value })} />
        <input placeholder="Auth env variable name (optional, e.g. MY_API_KEY)" value={f.auth_env} onChange={(e) => setF({ ...f, auth_env: e.target.value })} /></>}
      {f.type === "template" && <textarea rows={3} placeholder="Text with {input}" value={f.template} onChange={(e) => setF({ ...f, template: e.target.value })} />}
      {f.type === "python" && <textarea rows={4} placeholder="print(INPUT.upper())" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />}
      <label className="ag-check"><input type="checkbox" checked={f.published} onChange={(e) => setF({ ...f, published: e.target.checked })} /> Publish to the tool marketplace</label>
      <button disabled={busy || !f.name || !f.description} onClick={() => run(async () => { await call("/platform/tools", "POST", f); load(); loadMarket(); }, "Tool created. Add it to an agent on the Agents page.")}>Create tool</button>
    </div>
    <h3>Your tools</h3>
    <Table rows={(tools ?? []).map((t) => ({ id: t.id, name: t.name, type: t.data.type, description: t.data.description, published: !!t.data.published }))}
      actions={(t) => <><button className="ag-secondary" onClick={() => run(async () => { const r = await call(`/platform/tools/${t.id}/test`, "POST", { input: "test" }); setTestOut(r.output); })}>Test</button>
        <button className="ag-icon" aria-label="Delete" onClick={() => run(async () => { await call(`/platform/tools/${t.id}`, "DELETE"); load(); })}>🗑</button></>} />
    {testOut && <pre className="pf-pre">{testOut}</pre>}
    <h3>Tool marketplace</h3>
    <div className="ag-grid">{(market ?? []).map((t) => <div key={t.key} className="ag-card"><span className="ag-cat">{t.source} · {t.type}</span><strong>{t.key}</strong><span className="ag-muted">{t.description}</span>
      {t.installed ? <span className="ag-muted">Installed</span> : <button onClick={() => run(async () => { await call(`/platform/tool-marketplace/${t.key}/install`, "POST"); load(); loadMarket(); }, "Installed.")}>Install</button>}</div>)}</div>
    <h3>Plugins ({plugins?.directory})</h3>
    <Table rows={plugins?.plugins ?? []} cols={["file", "tools", "error"]} />
    <p className="ag-muted">Drop a .py file with <code>register(api)</code> calling <code>api.add_tool(name, description, fn)</code> into the plugins folder and restart.</p>
  </>;
}

// ------------------------------------------------------------------------------------------------
const CONNECTOR_FIELDS: Record<string, [string, string][]> = {
  rest: [["base_url", "https://api.example.com"], ["auth_env", "Env var with the token"], ["auth_header", "Authorization"]],
  database: [["dsn_env", "Env var with a read-only database URL"]], github: [["token_env", "Env var with a GitHub token (optional)"]],
  slack: [["webhook_env", "Env var with the Slack incoming-webhook URL"]], teams: [["webhook_env", "Env var with the Teams webhook URL"]],
  gmail: [["user_env", "Env var with the Gmail address"], ["password_env", "Env var with an app password"], ["allowed_recipients", "Comma-separated allowed recipients"]],
  mcp: [["url", "https://mcp.example.com/mcp"], ["auth_env", "Env var with a bearer token (optional)"]],
};

function ConnectorsTab({ run, busy }: P) {
  const [list, load] = useLoad<Item[]>("/platform/connectors");
  const [type, setType] = useState("rest");
  const [name, setName] = useState("");
  const [config, setConfig] = useState<Record<string, string>>({});
  const [out, setOut] = useState("");
  const [testInput, setTestInput] = useState("");
  return <>
    <h3>Add a connector</h3>
    <p className="ag-muted">Secrets never go in here: give the <em>name</em> of an environment variable, and set its value on the server (e.g. Render → Environment). Sending tools (Slack, Teams, Gmail) wait for human approval by default.</p>
    <div className="ag-form">
      <div className="ag-row"><input placeholder="name, e.g. crm_api" value={name} onChange={(e) => setName(e.target.value)} />
        <select value={type} onChange={(e) => { setType(e.target.value); setConfig({}); }}>{Object.keys(CONNECTOR_FIELDS).map((t) => <option key={t}>{t}</option>)}</select></div>
      {CONNECTOR_FIELDS[type].map(([k, ph]) => <input key={k} placeholder={`${k}: ${ph}`} value={config[k] ?? ""} onChange={(e) => setConfig({ ...config, [k]: e.target.value })} />)}
      <button disabled={busy || !name} onClick={() => run(async () => {
        const c: Json = { ...config }; if (c.allowed_recipients) c.allowed_recipients = c.allowed_recipients.split(",").map((s: string) => s.trim());
        await call("/platform/connectors", "POST", { name, type, config: c }); setName(""); setConfig({}); load();
      }, "Connector added. Agents can use it as a tool by its name.")}>Add connector</button>
    </div>
    <h3>Connectors</h3>
    <input placeholder="Test input (e.g. GET /users, SELECT 1, repo owner/name)" value={testInput} onChange={(e) => setTestInput(e.target.value)} />
    <Table rows={(list ?? []).map((c) => ({ id: c.id, name: c.name, type: c.data.type, tools: c.data.tool_names?.join(", ") ?? "" }))}
      actions={(c) => <><button className="ag-secondary" onClick={() => run(async () => { const r = await call(`/platform/connectors/${c.id}/test`, "POST", { input: testInput }); setOut(`${r.ok ? "✓" : "✗"} ${r.output}`); load(); })}>Test</button>
        <button className="ag-icon" aria-label="Delete" onClick={() => run(async () => { await call(`/platform/connectors/${c.id}`, "DELETE"); load(); })}>🗑</button></>} />
    {out && <pre className="pf-pre">{out}</pre>}
  </>;
}

// ------------------------------------------------------------------------------------------------
function KnowledgeTab({ run, busy }: P) {
  const [kbs, load] = useLoad<Item[]>("/platform/kb");
  const [f, setF] = useState({ name: "", urls: "", max_pages: 15, sync_hours: 24 });
  const [q, setQ] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [results, setResults] = useState<Json>(null);
  const [graph, setGraph] = useState<Json>(null);
  const [pages, setPages] = useState<Json[]>([]);
  const [vectors] = useLoad("/platform/vectors");
  useEffect(() => { const t = setInterval(load, 8000); return () => clearInterval(t); }, [load]);
  return <>
    <h3>Knowledge base builder + website crawler</h3>
    <div className="ag-form">
      <input placeholder="name, e.g. product_docs" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <textarea rows={2} placeholder="Start URLs, one per line" value={f.urls} onChange={(e) => setF({ ...f, urls: e.target.value })} />
      <div className="ag-row"><label>Max pages <input type="number" value={f.max_pages} onChange={(e) => setF({ ...f, max_pages: Number(e.target.value) })} /></label>
        <label>Auto-sync every (hours, 0 = off) <input type="number" value={f.sync_hours} onChange={(e) => setF({ ...f, sync_hours: Number(e.target.value) })} /></label></div>
      <button disabled={busy || !f.name || !f.urls} onClick={() => run(async () => { await call("/platform/kb", "POST", { ...f, urls: f.urls.split(/\s+/).filter(Boolean) }); load(); }, "Crawling started.")}>Create and crawl</button>
    </div>
    <Table rows={(kbs ?? []).map((k) => ({ id: k.id, name: k.name, status: k.data.status, pages: k.data.pages ?? 0, changed: k.data.changed ?? 0, last_sync: k.data.last_sync ?? "", every_h: k.data.sync_hours }))}
      actions={(k) => <><button className="ag-secondary" onClick={() => run(async () => { await call(`/platform/kb/${k.id}/sync`, "POST"); load(); }, "Sync started.")}>Sync now</button>
        <button className="ag-secondary" onClick={() => run(async () => setPages(await call(`/platform/kb/${k.id}/pages`)))}>Pages</button>
        <button className="ag-icon" aria-label="Delete" onClick={() => run(async () => { await call(`/platform/kb/${k.id}`, "DELETE"); load(); })}>🗑</button></>} />
    {pages.length > 0 && <Table rows={pages} cols={["title", "url", "chars", "updated_at"]} />}
    <h3>Search: keyword, fuzzy, hybrid or Graph RAG</h3>
    <div className="ag-row"><input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask the knowledge bases" />
      <select value={mode} onChange={(e) => setMode(e.target.value)}>{["hybrid", "keyword", "fuzzy", "graph"].map((m) => <option key={m}>{m}</option>)}</select>
      <button disabled={!q} onClick={() => run(async () => setResults(await call(`/platform/search?q=${encodeURIComponent(q)}&mode=${mode}`)))}>Search</button></div>
    {results && <>{results.expanded_entities && <p className="ag-muted">Graph expanded to: {results.expanded_entities.join(", ")}</p>}
      {results.results.map((r: Json, i: number) => <div key={i} className="ag-card"><strong>{r.title || r.source}</strong><span className="ag-muted">{r.url}</span><span>{String(r.text).slice(0, 400)}</span></div>)}</>}
    <h3>Knowledge graph explorer</h3>
    <div className="ag-row"><button className="ag-secondary" onClick={() => run(async () => setGraph(await call(`/platform/graph?q=${encodeURIComponent(q)}`)))}>Draw graph{q ? ` around “${q}”` : ""}</button></div>
    {graph && <Graph nodes={graph.nodes} edges={graph.edges} />}
    <h3>Vector database (Qdrant)</h3>
    {vectors?.available ? <Table rows={vectors.collections} cols={["name", "points", "status"]} /> : <p className="ag-muted">{vectors?.detail ?? "Loading…"}</p>}
  </>;
}

// ------------------------------------------------------------------------------------------------
function MemoryTab({ run, agents }: P) {
  const [agentId, setAgentId] = useState(0);
  const [mem, load] = useLoad<Json[]>(`/platform/memory${agentId ? `?agent_id=${agentId}` : ""}`, [agentId]);
  const [graph, loadGraph] = useLoad("/platform/memory/graph");
  const [fact, setFact] = useState("");
  return <>
    <h3>Long-term memory</h3>
    <div className="ag-row"><AgentPick agents={agents} value={agentId} onChange={setAgentId} />
      <input placeholder="Add a fact the agent should remember" value={fact} onChange={(e) => setFact(e.target.value)} />
      <button disabled={!fact} onClick={() => run(async () => { await call("/platform/memory", "POST", { agent_id: agentId || null, fact }); setFact(""); load(); loadGraph(); }, "Saved.")}>Remember</button></div>
    <p className="ag-muted">No agent chosen = shared memory for all agents. Agents also save notes after each task and can call the <code>remember</code> tool.</p>
    <Table rows={mem ?? []} cols={["fact", "source", "agent", "created_at"]} actions={(m) =>
      <button className="ag-icon" aria-label="Forget" onClick={() => run(async () => { await call(`/platform/memory/${m.id}`, "DELETE"); load(); loadGraph(); })}>🗑</button>} />
    <h3>Memory visualization</h3>
    {graph && <Graph nodes={graph.nodes} edges={graph.edges} />}
  </>;
}

// ------------------------------------------------------------------------------------------------
function ModelsTab({ run, busy }: P) {
  const [providers, loadP] = useLoad<Item[]>("/platform/providers");
  const [routes, loadR] = useLoad<Item[]>("/platform/routes");
  const [cache, loadC] = useLoad("/platform/cache");
  const [prompts, loadPr] = useLoad<Json[]>("/platform/prompts");
  const [p, setP] = useState({ name: "", base_url: "", api_key_env: "", default_model: "" });
  const [r, setR] = useState({ name: "", kind: "", keyword: "", provider: "", model: "", priority: 100 });
  const [preview, setPreview] = useState("");
  const [planOut, setPlanOut] = useState<Json>(null);
  const [pr, setPr] = useState({ name: "", text: "", note: "" });
  const [ab, setAb] = useState({ name: "", version_a: 1, version_b: 2, inputs: "" });
  const [abOut, setAbOut] = useState<Json>(null);
  return <>
    <h3>Custom LLM providers (any OpenAI-compatible API)</h3>
    <div className="ag-row pf-wrap">
      {(["name", "base_url", "api_key_env", "default_model"] as const).map((k) => <input key={k} placeholder={k} value={p[k]} onChange={(e) => setP({ ...p, [k]: e.target.value })} />)}
      <button disabled={busy || !p.name || !p.base_url} onClick={() => run(async () => { await call("/platform/providers", "POST", p); loadP(); }, "Provider added.")}>Add</button></div>
    <Table rows={(providers ?? []).map((x) => ({ id: x.id, name: x.name, ...x.data }))} cols={["name", "base_url", "api_key_env", "default_model"]}
      actions={(x) => <button className="ag-icon" onClick={() => run(async () => { await call(`/platform/providers/${x.id}`, "DELETE"); loadP(); })}>🗑</button>} />
    <h3>LLM routing engine</h3>
    <div className="ag-row pf-wrap">
      <input placeholder="rule name" value={r.name} onChange={(e) => setR({ ...r, name: e.target.value })} />
      <select value={r.kind} onChange={(e) => setR({ ...r, kind: e.target.value })}><option value="">any kind</option>{["chat", "code", "reasoning", "vision"].map((k) => <option key={k}>{k}</option>)}</select>
      <input placeholder="keyword (optional)" value={r.keyword} onChange={(e) => setR({ ...r, keyword: e.target.value })} />
      <select value={r.provider} onChange={(e) => setR({ ...r, provider: e.target.value })}><option value="">provider…</option><option value="default">default</option>{(providers ?? []).map((x) => <option key={x.id}>{x.name}</option>)}</select>
      <input placeholder="model" value={r.model} onChange={(e) => setR({ ...r, model: e.target.value })} />
      <input type="number" title="priority (lower first)" value={r.priority} onChange={(e) => setR({ ...r, priority: Number(e.target.value) })} style={{ maxWidth: 90 }} />
      <button disabled={busy || !r.provider} onClick={() => run(async () => { await call("/platform/routes", "POST", r); loadR(); }, "Rule added.")}>Add rule</button></div>
    <Table rows={(routes ?? []).map((x) => ({ id: x.id, name: x.name, ...x.data }))} cols={["name", "priority", "kind", "keyword", "provider", "model"]}
      actions={(x) => <button className="ag-icon" onClick={() => run(async () => { await call(`/platform/routes/${x.id}`, "DELETE"); loadR(); })}>🗑</button>} />
    <div className="ag-row"><input placeholder="Try a prompt to see where it routes" value={preview} onChange={(e) => setPreview(e.target.value)} />
      <button className="ag-secondary" onClick={() => run(async () => setPlanOut(await call("/platform/routes/preview", "POST", { prompt: preview })))}>Preview</button></div>
    {planOut && <pre className="pf-pre">{JSON.stringify(planOut, null, 2)}</pre>}
    <h3>Semantic cache</h3>
    <p>{cache ? `${cache.entries} entries · ${cache.hits} hits · ${cache.misses} misses · hit rate ${cache.hit_rate}%` : "…"} <button className="ag-secondary" onClick={() => run(async () => { await call("/platform/cache", "DELETE"); loadC(); }, "Cache cleared.")}>Clear</button></p>
    <h3>Prompt versioning</h3>
    <div className="ag-form"><input placeholder="prompt name" value={pr.name} onChange={(e) => setPr({ ...pr, name: e.target.value })} />
      <textarea rows={3} placeholder="prompt text" value={pr.text} onChange={(e) => setPr({ ...pr, text: e.target.value })} />
      <input placeholder="change note" value={pr.note} onChange={(e) => setPr({ ...pr, note: e.target.value })} />
      <button disabled={!pr.name || !pr.text} onClick={() => run(async () => { await call("/platform/prompts", "POST", pr); loadPr(); }, "New version saved.")}>Save version</button></div>
    {(prompts ?? []).map((x) => <details key={x.name} className="ag-card"><summary><strong>{x.name}</strong> · v{x.latest}</summary>
      {x.versions.map((v: Json) => <div key={v.id}><b>v{v.version}</b> <span className="ag-muted">{v.note}</span><pre className="pf-pre">{v.text}</pre></div>)}</details>)}
    <h3>A/B prompt testing</h3>
    <div className="ag-form"><div className="ag-row"><select value={ab.name} onChange={(e) => setAb({ ...ab, name: e.target.value })}><option value="">prompt…</option>{(prompts ?? []).map((x) => <option key={x.name}>{x.name}</option>)}</select>
      <input type="number" value={ab.version_a} onChange={(e) => setAb({ ...ab, version_a: Number(e.target.value) })} /><input type="number" value={ab.version_b} onChange={(e) => setAb({ ...ab, version_b: Number(e.target.value) })} /></div>
      <textarea rows={3} placeholder="Test inputs, one per line" value={ab.inputs} onChange={(e) => setAb({ ...ab, inputs: e.target.value })} />
      <button disabled={busy || !ab.name || !ab.inputs} onClick={() => run(async () => setAbOut(await call("/platform/prompts/ab-test", "POST", { ...ab, inputs: ab.inputs.split("\n").filter(Boolean) })))}>Run A/B test</button></div>
    {abOut && <p className="pf-note">Winner: <b>{abOut.winner}</b> — A {abOut.tally.A} · B {abOut.tally.B} · tie {abOut.tally.tie ?? 0}</p>}
  </>;
}

// ------------------------------------------------------------------------------------------------
function EvaluateTab({ run, busy, agents }: P) {
  const [sets, load] = useLoad<Item[]>("/platform/evals");
  const [exps, loadE] = useLoad<Item[]>("/platform/experiments");
  const [board, loadB] = useLoad<Json[]>("/platform/leaderboard");
  const [f, setF] = useState({ name: "", method: "contains", cases: "What is the capital of France? | Paris" });
  const [targets, setTargets] = useState("model:default");
  const [out, setOut] = useState<Json>(null);
  const [ft, setFt] = useState(0);
  return <>
    <h3>Model evaluation framework</h3>
    <div className="ag-form"><div className="ag-row"><input placeholder="eval set name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      <select value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}><option value="contains">contains (a|b)</option><option value="exact">exact</option><option value="judge">LLM judge</option></select></div>
      <textarea rows={4} placeholder="input | expected — one per line" value={f.cases} onChange={(e) => setF({ ...f, cases: e.target.value })} />
      <button disabled={busy || !f.name} onClick={() => run(async () => { await call("/platform/evals", "POST", { name: f.name, method: f.method, cases: f.cases.split("\n").filter(Boolean).map((l) => { const [input, expected = ""] = l.split(" | "); return { input, expected }; }) }); load(); }, "Eval set saved.")}>Save eval set</button></div>
    <label>Targets (comma separated: model:&lt;name&gt; or agent:&lt;id&gt;) <input value={targets} onChange={(e) => setTargets(e.target.value)} /></label>
    <p className="ag-muted">Agents: {agents.map((a) => `agent:${a.id} = ${a.name}`).join(" · ")}</p>
    <Table rows={(sets ?? []).map((s) => ({ id: s.id, name: s.name, method: s.data.method, cases: s.data.cases.length }))} actions={(s) =>
      <button disabled={busy} onClick={() => run(async () => {
        const t = targets.split(",").map((x) => x.trim()).filter(Boolean).map((x) => { const [type, ...rest] = x.split(":"); const id = rest.join(":"); return { type, id: id === "default" ? null : id }; });
        setOut(await call(`/platform/evals/${s.id}/run`, "POST", { targets: t })); loadE(); loadB();
      })}>Run</button>} />
    {out && <Table rows={out.results.map((r: Json) => ({ target: r.target.label, score: r.score, p50_ms: r.p50_ms, tokens: r.tokens_in + r.tokens_out, cost: r.cost }))} />}
    <h3>Benchmark leaderboard</h3><Table rows={board ?? []} />
    <h3>Experiment tracking</h3>
    <Table rows={(exps ?? []).map((e) => ({ id: e.id, name: e.name, kind: e.data.kind, target: e.data.target?.label, score: e.data.score, at: e.created_at }))} />
    <h3>Agent fine-tuning</h3>
    <div className="ag-row"><AgentPick agents={agents} value={ft} onChange={setFt} />
      <button disabled={!ft} onClick={() => run(async () => { const r = await call(`/platform/agents/${ft}/fine-tune`, "POST", { mode: "few_shot" }); throw new Error(`Learned from ${r.examples_used} of ${r.examples_available} good runs (prompt updated, new version).`); })}>Few-shot tune</button>
      <button className="ag-secondary" disabled={!ft} onClick={() => run(async () => download(`agent-${ft}.jsonl`, await call<string>(`/platform/agents/${ft}/fine-tune`, "POST", { mode: "export" })))}>Export JSONL</button></div>
    <p className="ag-muted">Rate runs ★4+ on the Agents tab to choose training examples. Provider fine-tuning: set FINE_TUNE_BASE_URL and FINE_TUNE_MODEL.</p>
  </>;
}

// ------------------------------------------------------------------------------------------------
function MultiModalTab({ run, busy }: P) {
  const [vision, setVision] = useState<Json>(null);
  const [img, setImg] = useState<Json>(null);
  const [audio, setAudio] = useState<Json>(null);
  const [prompt, setPrompt] = useState("");
  const [transcript, setTranscript] = useState("");
  const imgRef = useRef<HTMLInputElement>(null);
  const audRef = useRef<HTMLInputElement>(null);
  return <>
    <h3>Image understanding</h3>
    <div className="ag-row"><input type="file" accept="image/*" ref={imgRef} />
      <button disabled={busy} onClick={() => run(async () => { const fd = new FormData(); const file = imgRef.current?.files?.[0]; if (!file) throw new Error("Choose an image."); fd.append("image", file); fd.append("prompt", "Describe this image in detail."); setVision(await call("/platform/vision", "POST", undefined, fd)); })}>Describe</button></div>
    {vision && <pre className="pf-pre">{vision.answer}</pre>}
    <h3>Image generation</h3>
    <div className="ag-row"><input placeholder="A watercolor fox reading a book" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
      <button disabled={busy || !prompt} onClick={() => run(async () => setImg(await call("/platform/images/generate", "POST", { prompt })))}>Generate</button></div>
    {img && <div className="pf-image">{/* eslint-disable-next-line @next/next/no-img-element */}<img src={img.data_url} alt={prompt} /><span className="ag-muted">{img.model ?? "built-in illustration (set IMAGE_MODEL for an image model)"}</span></div>}
    <h3>Audio intelligence</h3>
    <div className="ag-form"><input type="file" accept="audio/*" ref={audRef} />
      <textarea rows={3} placeholder="…or paste a transcript" value={transcript} onChange={(e) => setTranscript(e.target.value)} />
      <button disabled={busy} onClick={() => run(async () => { const fd = new FormData(); const file = audRef.current?.files?.[0]; if (file) fd.append("audio", file); fd.append("transcript", transcript); setAudio(await call("/platform/audio/analyze", "POST", undefined, fd)); })}>Analyze</button></div>
    {audio && <div className="ag-card"><span className="ag-muted">{audio.words} words</span><pre className="pf-pre">{audio.analysis}</pre></div>}
  </>;
}

// ------------------------------------------------------------------------------------------------
function AutonomousTab({ run, busy, agents }: P) {
  const [mode, setMode] = useState("research");
  const [a, setA] = useState(""); const [b, setB] = useState("");
  const [out, setOut] = useState<Json>(null);
  const [picked, setPicked] = useState<number[]>([]);
  const [datasets] = useLoad<Json[]>("/datasets");
  const [ds, setDs] = useState(0);
  const go = () => run(async () => {
    if (mode === "research") setOut(await call("/agents/research", "POST", { question: a }));
    if (mode === "review") setOut(await call("/platform/autonomous/code-review", "POST", a.includes("#") && !a.includes("\n") ? { github_pr: a } : { diff: a }));
    if (mode === "debug") setOut(await call("/platform/autonomous/debug", "POST", { error: a, code: b }));
    if (mode === "data") setOut(await call("/platform/autonomous/data-analysis", "POST", { dataset_id: ds, question: a }));
    if (mode === "negotiate") setOut(await call("/platform/negotiate", "POST", { agent_ids: picked, topic: a, rounds: 3 }));
  });
  const labels: Record<string, string> = { research: "Research question", review: "Paste a diff, or owner/repo#123", debug: "Error message / stack trace", data: "Question about the dataset", negotiate: "What should the agents agree on?" };
  return <>
    <div className="ag-tabs">{[["research", "Research mode"], ["review", "Code review"], ["debug", "Debugging"], ["data", "Data analysis"], ["negotiate", "Multi-agent negotiation"]].map(([k, l]) =>
      <button key={k} className={mode === k ? "on" : ""} onClick={() => { setMode(k); setOut(null); }}>{l}</button>)}</div>
    <div className="ag-form">
      <label>{labels[mode]}<textarea rows={mode === "review" || mode === "debug" ? 8 : 2} value={a} onChange={(e) => setA(e.target.value)} /></label>
      {mode === "debug" && <label>Related code (optional)<textarea rows={5} value={b} onChange={(e) => setB(e.target.value)} /></label>}
      {mode === "data" && <select value={ds} onChange={(e) => setDs(Number(e.target.value))}><option value={0}>Choose a dataset (upload on the Data tab)…</option>{(datasets ?? []).map((d) => <option key={d.dataset_id} value={d.dataset_id}>{d.filename}</option>)}</select>}
      {mode === "negotiate" && <fieldset><legend>Agents (2–4)</legend>{agents.map((x) => <label key={x.id} className="ag-check"><input type="checkbox" checked={picked.includes(x.id)} onChange={(e) => setPicked((p) => e.target.checked ? [...p, x.id] : p.filter((i) => i !== x.id))} />{x.name}</label>)}</fieldset>}
      <button disabled={busy || !a} onClick={go}>{busy ? "Working…" : "Start"}</button>
    </div>
    {out && <div className="ag-card">
      {out.summary && <><strong>Summary</strong><span>{out.summary}</span></>}
      {out.report && <pre className="pf-pre">{out.report}</pre>}
      {out.output && <pre className="pf-pre">{out.output}</pre>}
      {out.verdict && <strong>Verdict: {out.verdict}</strong>}
      {out.review && <pre className="pf-pre">{out.review}</pre>}
      {out.diagnosis && <pre className="pf-pre">{out.diagnosis}</pre>}
      {out.note && <span className="ag-muted">{out.note}</span>}
      {out.result && <pre className="pf-pre">{typeof out.result === "string" ? out.result : JSON.stringify(out.result, null, 2).slice(0, 4000)}</pre>}
      {out.plan && typeof out.plan === "string" && <details><summary>Code</summary><pre className="pf-pre">{out.plan}</pre></details>}
      {out.transcript && out.transcript.map((t: Json, i: number) => <div key={i}><b>Round {t.round} · {t.agent}:</b> {t.message}</div>)}
      {out.agreed !== undefined && <strong>{out.agreed ? "✓ Agreement reached" : "No full agreement"}</strong>}
    </div>}
  </>;
}

// ------------------------------------------------------------------------------------------------
function ObservabilityTab({ run }: P) {
  const [days, setDays] = useState(14);
  const [obs] = useLoad(`/platform/observability?days=${days}`, [days]);
  const [errs] = useLoad<Json[]>("/platform/errors");
  const [usage] = useLoad("/platform/api-usage");
  const [fc] = useLoad("/platform/forecast");
  const [wa] = useLoad<Json[]>("/platform/workflow-analytics");
  const [ci] = useLoad("/platform/conversation-insights");
  const [jobs] = useLoad<Json[]>("/platform/jobs");
  const [runs] = useLoad<Json[]>("/agents/runs");
  const [trace, setTrace] = useState<Json>(null);
  return <>
    <div className="ag-row"><label>Window <select value={days} onChange={(e) => setDays(Number(e.target.value))}>{[1, 7, 14, 30, 90].map((d) => <option key={d} value={d}>{d} days</option>)}</select></label></div>
    {obs && <>
      <div className="ag-kpis"><Kpi label="Runs" value={obs.summary.runs} /><Kpi label="Errors" value={`${obs.summary.error_rate}%`} /><Kpi label="p50" value={`${obs.summary.p50_ms} ms`} />
        <Kpi label="p95" value={`${obs.summary.p95_ms} ms`} /><Kpi label="Tokens" value={obs.summary.tokens.toLocaleString()} /><Kpi label="Cost" value={`$${obs.summary.cost}`} /></div>
      <div className="ag-two"><div><h3>Token analytics (per day)</h3><Bars data={obs.daily.map((d: Json) => ({ ...d, tokens: d.tokens_in + d.tokens_out }))} x="day" y="tokens" /></div>
        <div><h3>Cost analytics (per day)</h3><Bars data={obs.daily} x="day" y="cost" /></div></div>
      <h3>Performance per agent</h3><Table rows={obs.agents} cols={["agent", "runs", "error_rate", "avg_ms", "p95_ms", "tokens", "cost"]} />
    </>}
    <h3>Agent tracing</h3>
    <Table rows={(runs ?? []).slice(0, 10)} cols={["kind", "goal", "status", "duration_ms"]} actions={(r) => <button className="ag-secondary" onClick={() => run(async () => setTrace(await call(`/platform/traces/${r.id}`)))}>Trace</button>} />
    {trace && <div className="pf-trace">{trace.spans.map((s: Json, i: number) => {
      const total = Math.max(1, trace.run.duration_ms);
      return <div key={i}><div className="pf-span" style={{ marginLeft: `${(100 * s.start_ms) / total}%`, width: `${Math.max(2, (100 * s.duration_ms) / total)}%` }}>{s.name} · {s.duration_ms} ms · {s.tokens} tok</div>
        {s.children.map((c: Json, j: number) => <div key={j} className="pf-child">↳ {c.name}: {String(c.output ?? "").slice(0, 140)}</div>)}</div>;
    })}</div>}
    <h3>Error tracking</h3><Table rows={errs ?? []} cols={["signature", "count", "last_seen", "example"]} />
    <h3>API usage</h3>{usage && <><p>{usage.total} requests · {usage.error_rate}% errors</p><Bars data={usage.daily} x="day" y="requests" />
      <div className="ag-two"><Table rows={usage.endpoints} /><Table rows={usage.callers} /></div></>}
    <h3>Usage forecast (next 30 days)</h3>{fc && <p>≈ {fc.projection.runs} runs · {fc.projection.tokens.toLocaleString()} tokens · ${fc.projection.cost} (trend {fc.projection.daily_tokens_trend >= 0 ? "+" : ""}{fc.projection.daily_tokens_trend} tokens/day)</p>}
    <h3>Workflow analytics</h3><Table rows={wa ?? []} cols={["name", "runs", "success_rate", "avg_ms", "avg_steps_completed", "approvals_waiting"]} />
    <h3>Conversation insights</h3>{ci && <><p>{ci.questions} questions in {ci.sessions} chats · avg {ci.avg_question_words} words in, {ci.avg_answer_words} out · satisfaction {ci.satisfaction ?? "—"}%</p>
      <div className="pf-tags">{ci.topics.map((t: Json) => <span key={t.topic}>{t.topic} <b>{t.count}</b></span>)}</div></>}
    <h3>Scheduled jobs</h3><Table rows={jobs ?? []} cols={["type", "name", "every", "enabled", "next_run_at", "last_status"]} />
  </>;
}

// ------------------------------------------------------------------------------------------------
function GovernanceTab({ run, busy }: P) {
  const [pol, loadPol] = useLoad("/platform/governance");
  const [comp, loadComp] = useLoad("/platform/compliance");
  const [scan, setScan] = useState<Json>(null);
  const [secrets] = useLoad<Json[]>("/platform/secrets");
  const [approvals, loadA] = useLoad("/platform/approvals");
  const [draft, setDraft] = useState<Json>(null);
  useEffect(() => { if (pol) setDraft({ ...pol, blocked_tools: pol.blocked_tools.join(", "), approval_tools: pol.approval_tools.join(", ") }); }, [pol]);
  return <>
    <h3>Compliance dashboard {comp && <span className="pf-score">{comp.score}%</span>}</h3>
    <Table rows={comp?.controls ?? []} cols={["control", "status", "detail"]} />
    <h3>Agent governance policy</h3>
    {draft && <div className="ag-form">
      <label>Blocked tools<input value={draft.blocked_tools} onChange={(e) => setDraft({ ...draft, blocked_tools: e.target.value })} /></label>
      <label>Tools that need human approval<input value={draft.approval_tools} onChange={(e) => setDraft({ ...draft, approval_tools: e.target.value })} /></label>
      <label className="ag-check"><input type="checkbox" checked={draft.pii_redaction} onChange={(e) => setDraft({ ...draft, pii_redaction: e.target.checked })} /> Redact PII in tool results</label>
      <label className="ag-check"><input type="checkbox" checked={draft.block_prompt_injection} onChange={(e) => setDraft({ ...draft, block_prompt_injection: e.target.checked })} /> Block prompt-injection in tool inputs</label>
      <button disabled={busy} onClick={() => run(async () => { const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean); await call("/platform/governance", "PUT", { ...draft, blocked_tools: split(draft.blocked_tools), approval_tools: split(draft.approval_tools) }); loadPol(); loadComp(); }, "Policy saved.")}>Save policy</button></div>}
    <h3>Human approvals</h3>
    <Table rows={approvals?.tool_calls ?? []} cols={["name", "data.input", "data.agent", "created_at"]} actions={(x) => <>
      <button onClick={() => run(async () => { await call(`/platform/approvals/${x.id}`, "POST", { approved: true }); loadA(); }, "Approved and sent.")}>Approve</button>
      <button className="ag-secondary" onClick={() => run(async () => { await call(`/platform/approvals/${x.id}`, "POST", { approved: false }); loadA(); }, "Rejected.")}>Reject</button></>} />
    {(approvals?.runs ?? []).length > 0 && <p className="ag-muted">{approvals.runs.length} workflow run(s) are waiting: approve them on the Agents page → Runs.</p>}
    <h3>Security scanning</h3>
    <button disabled={busy} onClick={() => run(async () => setScan(await call("/platform/security/scan", "POST")))}>Scan now</button>
    {scan && <><p>{JSON.stringify(scan.summary)}</p><Table rows={scan.findings} cols={["severity", "target", "issue", "fix"]} /></>}
    <h3>Secrets management</h3>
    <p className="ag-muted">Values are never shown or stored here. Set them in the server&apos;s environment.</p>
    <Table rows={secrets ?? []} cols={["name", "set", "used_by"]} />
  </>;
}

// ------------------------------------------------------------------------------------------------
function AutomationTab({ run, busy, agents }: P) {
  const [rules, loadR] = useLoad("/platform/event-rules");
  const [hooks, loadH] = useLoad("/platform/webhooks");
  const [flags, loadF] = useLoad<Record<string, Json>>("/platform/flags");
  const [workflows] = useLoad<Json[]>("/agents/workflows");
  const [r, setR] = useState<Json>({ name: "", event: "run.failed", action: "notify", agent_id: 0, workflow_id: 0, input: "Investigate: {payload}" });
  const [h, setH] = useState({ name: "", url: "", events: "*", secret_env: "" });
  const [flag, setFlag] = useState("");
  return <>
    <h3>Event-driven automation</h3>
    <div className="ag-row pf-wrap">
      <input placeholder="rule name" value={r.name} onChange={(e) => setR({ ...r, name: e.target.value })} />
      <select value={r.event} onChange={(e) => setR({ ...r, event: e.target.value })}>{(rules?.events ?? []).map((e: string) => <option key={e}>{e}</option>)}</select>
      <select value={r.action} onChange={(e) => setR({ ...r, action: e.target.value })}><option value="notify">notify</option><option value="run_agent">run agent</option><option value="run_workflow">run workflow</option></select>
      {r.action === "run_agent" && <AgentPick agents={agents} value={r.agent_id} onChange={(v) => setR({ ...r, agent_id: v })} />}
      {r.action === "run_workflow" && <select value={r.workflow_id} onChange={(e) => setR({ ...r, workflow_id: Number(e.target.value) })}><option value={0}>workflow…</option>{(workflows ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}</select>}
      {r.action !== "notify" && <input placeholder="input ({payload} = event data)" value={r.input} onChange={(e) => setR({ ...r, input: e.target.value })} />}
      <button disabled={busy} onClick={() => run(async () => { await call("/platform/event-rules", "POST", r); loadR(); }, "Rule added.")}>Add rule</button></div>
    <Table rows={(rules?.rules ?? []).map((x: Item) => ({ id: x.id, name: x.name, ...x.data }))} cols={["name", "event", "action", "fired", "last_result"]}
      actions={(x) => <button className="ag-icon" onClick={() => run(async () => { await call(`/platform/event-rules/${x.id}`, "DELETE"); loadR(); })}>🗑</button>} />
    <button className="ag-secondary" onClick={() => run(() => call("/platform/events/emit", "POST", { name: "manual test", payload: { hello: "world" } }), "Custom event sent.")}>Send a test event</button>
    <h3>Webhook management (outgoing, signed)</h3>
    <div className="ag-row pf-wrap">{(["name", "url", "events", "secret_env"] as const).map((k) => <input key={k} placeholder={k === "secret_env" ? "env var with signing secret" : k} value={h[k]} onChange={(e) => setH({ ...h, [k]: e.target.value })} />)}
      <button disabled={busy || !h.url} onClick={() => run(async () => { await call("/platform/webhooks", "POST", { ...h, events: h.events.split(",").map((s) => s.trim()) }); loadH(); }, "Webhook added.")}>Add</button></div>
    <Table rows={(hooks?.webhooks ?? []).map((x: Item) => ({ id: x.id, name: x.name, url: x.data.url, events: x.data.events.join(","), signed: !!x.data.secret_env, last: x.data.deliveries?.slice(-1)[0]?.status ?? "" }))}
      actions={(x) => <><button className="ag-secondary" onClick={() => run(async () => { const o = await call(`/platform/webhooks/${x.id}/test`, "POST"); loadH(); throw new Error(`Delivery status ${o.status}${o.error ? ` ${o.error}` : ""}`); })}>Test</button>
        <button className="ag-icon" onClick={() => run(async () => { await call(`/platform/webhooks/${x.id}`, "DELETE"); loadH(); })}>🗑</button></>} />
    <h3>Feature flags</h3>
    <Table rows={Object.entries(flags ?? {}).map(([k, v]) => ({ key: k, ...v }))} cols={["key", "enabled", "description"]} actions={(x) =>
      <button className="ag-secondary" onClick={() => run(async () => { await call(`/platform/flags/${x.key}`, "PUT", { enabled: !x.enabled }); loadF(); })}>{x.enabled ? "Turn off" : "Turn on"}</button>} />
    <div className="ag-row"><input placeholder="new_flag_key" value={flag} onChange={(e) => setFlag(e.target.value)} /><button disabled={!flag} onClick={() => run(async () => { await call(`/platform/flags/${flag}`, "PUT", { enabled: true }); setFlag(""); loadF(); })}>Add flag</button></div>
  </>;
}

// ------------------------------------------------------------------------------------------------
function InboxTab({ run, busy, agents }: P) {
  const [notes, loadN] = useLoad<Item[]>("/platform/notifications");
  const [inbox, loadI] = useLoad<Item[]>("/platform/inbox");
  const [hub] = useLoad<Item[]>("/platform/hub");
  const [agentId, setAgentId] = useState(0);
  const [msg, setMsg] = useState("");
  useEffect(() => { const t = setInterval(loadI, 5000); return () => clearInterval(t); }, [loadI]);
  return <>
    <h3>Notification center <button className="ag-secondary" onClick={() => run(async () => { await call("/platform/notifications/read", "POST", {}); loadN(); })}>Mark all read</button></h3>
    <div className="pf-live">{(notes ?? []).map((n) => <div key={n.id} className={n.data.read ? "ag-muted" : ""}><b className={`pf-${n.data.level}`}>●</b> {n.name} <span className="ag-muted">{n.data.body?.slice(0, 120)} · {new Date(n.created_at).toLocaleString()}</span></div>)}</div>
    <h3>Agent inbox</h3>
    <div className="ag-row"><AgentPick agents={agents} value={agentId} onChange={setAgentId} /><input placeholder="Message to the agent" value={msg} onChange={(e) => setMsg(e.target.value)} />
      <button disabled={busy || !agentId || !msg} onClick={() => run(async () => { await call("/platform/inbox", "POST", { agent_id: agentId, message: msg }); setMsg(""); loadI(); }, "Sent; the agent replies in the background.")}>Send</button></div>
    {(inbox ?? []).map((i) => <div key={i.id} className="ag-card"><span className="ag-cat">To {i.name} · {i.data.status}</span><span>{i.data.message}</span>{i.data.reply && <pre className="pf-pre">{i.data.reply}</pre>}</div>)}
    <h3>Cross-agent communication hub</h3>
    <Table rows={(hub ?? []).map((x) => ({ from: x.data.from, to: x.data.to, message: x.data.message, reply: x.data.reply, at: x.created_at }))} />
  </>;
}

// ------------------------------------------------------------------------------------------------
function AdminTab({ run, busy }: P) {
  const [brand, loadB] = useLoad("/platform/branding");
  const [dr] = useLoad("/platform/disaster-recovery");
  const [audit] = useLoad<Json[]>("/platform/audit?limit=100");
  const [sso] = useLoad("/auth/sso/status");
  const [b, setB] = useState<Json>(null);
  const [mode, setMode] = useState("merge");
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (brand) setB(brand); }, [brand]);
  return <>
    <h3>Backup & restore</h3>
    <div className="ag-row"><button disabled={busy} onClick={() => run(async () => download("little-agent-lab-backup.json", JSON.stringify(await call("/platform/backup"), null, 1), "application/json"), "Backup downloaded.")}>Download backup</button>
      <input type="file" accept="application/json" ref={fileRef} /><select value={mode} onChange={(e) => setMode(e.target.value)}><option value="merge">merge</option><option value="replace">replace</option></select>
      <button className="ag-secondary" disabled={busy} onClick={() => run(async () => { const f = fileRef.current?.files?.[0]; if (!f) throw new Error("Choose a backup file."); if (mode === "replace" && !confirm("Replace all agents, workflows and platform settings with the backup?")) return; const fd = new FormData(); fd.append("file", f); fd.append("mode", mode); const r = await call("/platform/restore", "POST", undefined, fd); throw new Error(`Restored: ${JSON.stringify(r.restored)}`); })}>Restore</button></div>
    <h3>Disaster recovery</h3>{dr && <div className="ag-card"><span>Database: {dr.database} · RPO {dr.rpo} · RTO {dr.rto} · last backup {dr.last_backup?.created_at ?? "never"}</span><ol>{dr.runbook.map((s: string) => <li key={s}>{s.replace(/^\d+\. /, "")}</li>)}</ol></div>}
    <h3>White-label</h3>
    {b && <div className="ag-form"><div className="ag-row"><input value={b.product_name} onChange={(e) => setB({ ...b, product_name: e.target.value })} />
      <input type="color" value={b.primary_color} onChange={(e) => setB({ ...b, primary_color: e.target.value })} /><input type="color" value={b.accent_color} onChange={(e) => setB({ ...b, accent_color: e.target.value })} /></div>
      <input placeholder="https:// logo URL" value={b.logo_url} onChange={(e) => setB({ ...b, logo_url: e.target.value })} />
      <label className="ag-check"><input type="checkbox" checked={b.hide_powered_by} onChange={(e) => setB({ ...b, hide_powered_by: e.target.checked })} /> Hide “powered by”</label>
      <button onClick={() => run(async () => { await call("/platform/branding", "PUT", b); loadB(); }, "Branding saved.")}>Save branding</button></div>}
    <h3>Single sign-on</h3>
    <p>{sso?.enabled ? <>SSO is on ({sso.issuer}). <a href="/api/auth/sso/login">Sign in with SSO</a></> : "SSO is off. Set SSO_ISSUER, SSO_CLIENT_ID and SSO_CLIENT_SECRET (any OIDC provider: Google, Microsoft Entra, Okta, Auth0)."}</p>
    <h3>Developer access</h3>
    <div className="ag-card"><span>OpenAI-compatible API: <code>POST {API}/v1/chat/completions</code> with <code>model: &quot;agent:&lt;id&gt;&quot;</code> and <code>Authorization: Bearer &lt;API key&gt;</code>.</span>
      <span>MCP server: <code>{API}/platform/mcp</code> (agents become MCP tools).</span>
      <span>TypeScript SDK, CLI and Kubernetes manifests are in the repository (<code>sdk/</code>, <code>k8s/</code>).</span></div>
    <h3>Audit log</h3><Table rows={audit ?? []} cols={["at", "actor", "action", "status"]} />
  </>;
}
