"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import "./agents.css";

const BUILD_API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const API = typeof window !== "undefined" && window.location.protocol === "https:" ? "/api" : BUILD_API;

type Agent = { id: number; name: string; role: string; system_prompt: string; model: string | null; tools: string[];
  temperature: number; reflect: boolean; version: number; template_key: string | null };
type Template = { key: string; name: string; category: string; role: string; tools: string[]; preview: string };
type Plugin = { name: string; description: string; category: string; risk: string; available: boolean };
type ToolCall = { tool: string; input: string; output: string };
type Step = { agent: string; task: string; output: string; tool_calls?: ToolCall[]; ms?: number;
  reflection?: { critique: string; revised: boolean } | null; tokens_in?: number; tokens_out?: number;
  winner?: string; input?: string; a?: string; b?: string; reason?: string; passed?: boolean };
type PlanEntry = { agent: string; task: string; require_approval?: boolean; approved?: boolean };
type Run = { id: string; kind: string; goal: string; status: string; output: string | null; error: string | null;
  tokens_in: number; tokens_out: number; estimated_cost: number; duration_ms: number; created_at: string;
  plan?: PlanEntry[]; steps?: Step[]; sources?: { id: string; tool: string; query: string; text: string }[] };
type WorkflowStep = { agent_id: number; instruction: string; require_approval: boolean };
type Workflow = { id: number; name: string; description: string; steps: WorkflowStep[] };
type Analytics = { runs: number; success_rate: number; tokens_in: number; tokens_out: number; estimated_cost: number;
  avg_duration_ms: number; by_kind: Record<string, number>; runs_per_day: Record<string, number>;
  top_agents: { agent_id: number; name: string; runs: number }[]; awaiting_approval: number };
type Scorecard = { name: string; score: number | null; grade: string | null; success_rate: number; avg_duration_ms: number;
  benchmark_pass_rate: number | null; self_corrections: number; runs: number };
type Graph = { nodes: { id: string; label: string; type: string }[]; edges: { source: string; target: string; relation: string }[];
  stats: { documents: number; entities: number; edges: number } };
type ApiKey = { id: number; name: string; role: string; prefix: string; revoked: boolean; last_used_at: string | null };

const TABS = ["Overview", "Agents", "Playground", "Team", "Workflows", "Research", "A/B test", "Runs", "Knowledge graph", "API keys"] as const;
type Tab = (typeof TABS)[number];

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await fetch(`${API}${path}`, {
    method, headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  // Signed out on the hosted demo or the phone gateway: go to the login page.
  if (response.status === 401 && window.location.protocol === "https:") {
    window.location.href = "/login?next=/agents";
    throw new Error("Please sign in.");
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    throw new Error(typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map((d: { msg: string }) => d.msg).join("; ") : `Request failed (${response.status})`);
  }
  return data as T;
}

function RunView({ run, onApprove }: { run: Run; onApprove?: (approved: boolean) => void }) {
  return (
    <div className="ag-run">
      <div className="ag-run-head">
        <span className={`ag-badge ${run.status}`}>{run.status.replace("_", " ")}</span>
        <span>{run.kind}</span>
        <span>{run.tokens_in + run.tokens_out} tokens</span>
        <span>{(run.duration_ms / 1000).toFixed(1)} s</span>
        {run.estimated_cost > 0 && <span>${run.estimated_cost.toFixed(4)}</span>}
      </div>
      {run.plan && run.plan.length > 0 && (
        <ol className="ag-plan">
          {run.plan.map((p, i) => <li key={i}><b>{p.agent}</b>: {p.task}{p.require_approval && <em>{p.approved ? " ✓ approved" : " ⏸ needs approval"}</em>}</li>)}
        </ol>
      )}
      {run.status === "awaiting_approval" && onApprove && (
        <div className="ag-approve">
          <span>Human approval required before the next step.</span>
          <button onClick={() => onApprove(true)}>Approve</button>
          <button className="ag-secondary" onClick={() => onApprove(false)}>Reject</button>
        </div>
      )}
      {(run.steps ?? []).map((s, i) => (
        <details className="ag-step" key={i} open={i === (run.steps?.length ?? 0) - 1}>
          <summary><b>{s.agent ?? (s.winner ? `Winner ${s.winner}` : s.passed !== undefined ? (s.passed ? "✓ passed" : "✗ failed") : "Step")}</b> {s.task ?? s.input}
            {s.ms ? <small> · {(s.ms / 1000).toFixed(1)} s</small> : null}</summary>
          {(s.tool_calls ?? []).map((t, j) => (
            <div className="ag-tool" key={j}><code>TOOL {t.tool}</code> {t.input}<pre>{t.output}</pre></div>
          ))}
          {s.reflection && <p className="ag-reflect">{s.reflection.revised ? "🔁 Self-corrected after review: " : "✓ Review: "}{s.reflection.critique}</p>}
          {s.a !== undefined && <div className="ag-ab"><div><b>A</b><p>{s.a}</p></div><div><b>B</b><p>{s.b}</p></div><small>{s.reason}</small></div>}
          {s.output && <p className="ag-output">{s.output}</p>}
        </details>
      ))}
      {run.sources && run.sources.length > 0 && (
        <details className="ag-step"><summary><b>Sources</b> ({run.sources.length})</summary>
          {run.sources.map((s) => <div className="ag-tool" key={s.id}><code>{s.id}</code> {s.tool}: {s.query}<pre>{s.text}</pre></div>)}
        </details>
      )}
      {run.output && <div className="ag-final"><h4>Result</h4><p>{run.output}</p></div>}
      {run.error && <p className="ag-error">{run.error}</p>}
    </div>
  );
}

export default function AgentsPage() {
  const [tab, setTab] = useState<Tab>("Overview");
  const [agents, setAgents] = useState<Agent[]>([]);
  const [templates, setTemplates] = useState<Template[]>([]);
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [runs, setRuns] = useState<Run[]>([]);
  const [stats, setStats] = useState<Analytics | null>(null);
  const [cards, setCards] = useState<Scorecard[]>([]);
  const [graph, setGraph] = useState<Graph | null>(null);
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [current, setCurrent] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refresh = useCallback(async () => {
    try {
      const [a, t, p, w, r, s] = await Promise.all([
        call<Agent[]>("/agents"), call<Template[]>("/agents/marketplace"), call<Plugin[]>("/agents/plugins"),
        call<Workflow[]>("/agents/workflows"), call<Run[]>("/agents/runs?limit=30"), call<Analytics>("/agents/analytics")]);
      setAgents(a); setTemplates(t); setPlugins(p); setWorkflows(w); setRuns(r); setStats(s);
      setCards(await Promise.all(a.slice(0, 12).map((x) => call<Scorecard>(`/agents/${x.id}/scorecard`))));
    } catch (e) { setError((e as Error).message); }
  }, []);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (tab === "Knowledge graph") void call<Graph>("/agents/knowledge-graph").then(setGraph).catch((e) => setError(e.message));
    if (tab === "API keys") void call<ApiKey[]>("/agents/api-keys").then(setKeys).catch((e) => setError(e.message));
  }, [tab]);

  const act = async (fn: () => Promise<Run | void>) => {
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await fn();
      if (result) setCurrent(result);
      await refresh();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  };
  const approve = (run: Run) => (approved: boolean) => act(() => call<Run>(`/agents/runs/${run.id}/approve`, "POST", { approved }));
  const nameOf = useMemo(() => Object.fromEntries(agents.map((a) => [a.id, a.name])), [agents]);

  return (
    <div className="ag">
      <header className="ag-top">
        <a href="/" className="ag-brand"><span>L</span> little agent lab</a>
        <h1>Agents</h1>
        <a href="/" className="ag-back">← Chat</a>
      </header>
      <nav className="ag-tabs">{TABS.map((t) => <button key={t} className={t === tab ? "on" : ""} onClick={() => { setTab(t); setCurrent(null); }}>{t}</button>)}</nav>
      {error && <p className="ag-error" role="alert">{error}</p>}
      {notice && <p className="ag-notice">{notice}</p>}
      {busy && <p className="ag-busy">Working… local models can take a minute.</p>}

      {tab === "Overview" && stats && (
        <section>
          <div className="ag-kpis">
            <div><b>{stats.runs}</b><span>Runs (14 days)</span></div>
            <div><b>{stats.success_rate}%</b><span>Success rate</span></div>
            <div><b>{(stats.tokens_in + stats.tokens_out).toLocaleString()}</b><span>Tokens</span></div>
            <div><b>${stats.estimated_cost.toFixed(4)}</b><span>Estimated cost</span></div>
            <div><b>{(stats.avg_duration_ms / 1000).toFixed(1)} s</b><span>Avg run time</span></div>
            <div><b>{stats.awaiting_approval}</b><span>Awaiting approval</span></div>
          </div>
          <h3>Agent scorecards</h3>
          <div className="ag-grid">
            {cards.map((c) => (
              <div className="ag-card" key={c.name}>
                <div className="ag-grade">{c.grade ?? "–"}</div>
                <b>{c.name}</b>
                <small>{c.runs} runs · {c.success_rate}% success · {(c.avg_duration_ms / 1000).toFixed(1)} s
                  {c.benchmark_pass_rate !== null && ` · benchmark ${c.benchmark_pass_rate}%`} · {c.self_corrections} self-corrections</small>
              </div>
            ))}
            {!cards.length && <p className="ag-muted">No agents yet. Install one from the marketplace in the Agents tab.</p>}
          </div>
          <h3>Runs per day</h3>
          <div className="ag-bars">{Object.entries(stats.runs_per_day).map(([d, n]) => (
            <div key={d} title={`${d}: ${n}`}><i style={{ height: `${Math.max(4, (n / Math.max(...Object.values(stats.runs_per_day))) * 100)}%` }} /><small>{d.slice(5)}</small></div>
          ))}</div>
        </section>
      )}

      {tab === "Agents" && <AgentsTab agents={agents} templates={templates} plugins={plugins} act={act} setNotice={setNotice} />}
      {tab === "Playground" && <PlaygroundTab agents={agents} plugins={plugins} act={act} />}
      {tab === "Team" && <TeamTab agents={agents} act={act} />}
      {tab === "Workflows" && <WorkflowsTab agents={agents} workflows={workflows} nameOf={nameOf} act={act} />}
      {tab === "Research" && <ResearchTab act={act} />}
      {tab === "A/B test" && <ABTab act={act} />}
      {tab === "Runs" && (
        <section>
          <table className="ag-table"><thead><tr><th>When</th><th>Kind</th><th>Goal</th><th>Status</th><th>Tokens</th><th /></tr></thead>
            <tbody>{runs.map((r) => (
              <tr key={r.id}><td>{new Date(r.created_at).toLocaleString()}</td><td>{r.kind}</td><td>{r.goal.slice(0, 70)}</td>
                <td><span className={`ag-badge ${r.status}`}>{r.status.replace("_", " ")}</span></td><td>{r.tokens_in + r.tokens_out}</td>
                <td><button className="ag-secondary" onClick={() => act(() => call<Run>(`/agents/runs/${r.id}`))}>Debug</button></td></tr>
            ))}</tbody></table>
        </section>
      )}
      {tab === "Knowledge graph" && graph && <GraphView graph={graph} />}
      {tab === "API keys" && <KeysTab keys={keys} setKeys={setKeys} setError={setError} />}

      {current && <RunView run={current} onApprove={approve(current)} />}
    </div>
  );
}

type Act = (fn: () => Promise<Run | void>) => Promise<void>;

function AgentsTab({ agents, templates, plugins, act, setNotice }: { agents: Agent[]; templates: Template[]; plugins: Plugin[]; act: Act; setNotice: (s: string) => void }) {
  const [draft, setDraft] = useState({ name: "", role: "", system_prompt: "", model: "", tools: [] as string[], temperature: 0.3, reflect: true });
  const toggle = (name: string) => setDraft((d) => ({ ...d, tools: d.tools.includes(name) ? d.tools.filter((t) => t !== name) : [...d.tools, name] }));
  return (
    <section className="ag-two">
      <div>
        <h3>Agent marketplace</h3>
        <div className="ag-grid">{templates.map((t) => (
          <div className="ag-card" key={t.key}>
            <small className="ag-cat">{t.category}</small><b>{t.name}</b><small>{t.role}</small>
            <small className="ag-muted">Tools: {t.tools.join(", ") || "none"}</small>
            <button onClick={() => act(async () => { await call(`/agents/marketplace/${t.key}/install`, "POST"); setNotice(`${t.name} installed.`); })}>Install</button>
          </div>
        ))}</div>
        <h3>Your agents (registry)</h3>
        <table className="ag-table"><thead><tr><th>Name</th><th>Role</th><th>Tools</th><th>Version</th><th /></tr></thead>
          <tbody>{agents.map((a) => (
            <tr key={a.id}><td>{a.name}</td><td>{a.role}</td><td>{a.tools.join(", ")}</td><td>v{a.version}</td>
              <td><button className="ag-secondary" onClick={() => act(async () => {
                const d = await call<{ endpoint: string }>(`/agents/${a.id}/deploy`, "POST"); setNotice(`Deployed: POST ${d.endpoint} with an X-API-Key.`);
              })}>Deploy</button></td></tr>
          ))}</tbody></table>
      </div>
      <div>
        <h3>Agent builder</h3>
        <form className="ag-form" onSubmit={(e) => { e.preventDefault(); void act(async () => {
          await call("/agents", "POST", { ...draft, model: draft.model || null });
          setNotice(`${draft.name} created.`);
          setDraft({ name: "", role: "", system_prompt: "", model: "", tools: [], temperature: 0.3, reflect: true });
        }); }}>
          <label>Name<input required maxLength={80} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></label>
          <label>Role<input maxLength={200} value={draft.role} onChange={(e) => setDraft({ ...draft, role: e.target.value })} /></label>
          <label>Instructions<textarea required rows={5} value={draft.system_prompt} onChange={(e) => setDraft({ ...draft, system_prompt: e.target.value })} /></label>
          <label>Model (empty = default)<input value={draft.model} onChange={(e) => setDraft({ ...draft, model: e.target.value })} placeholder="e.g. llama3.2:3b" /></label>
          <fieldset><legend>Tools (plugins)</legend>{plugins.map((p) => (
            <label key={p.name} className="ag-check" title={p.description}><input type="checkbox" checked={draft.tools.includes(p.name)} onChange={() => toggle(p.name)} />
              {p.name}{!p.available && <small> (unavailable)</small>}</label>
          ))}</fieldset>
          <label>Temperature {draft.temperature}<input type="range" min={0} max={1.5} step={0.1} value={draft.temperature} onChange={(e) => setDraft({ ...draft, temperature: Number(e.target.value) })} /></label>
          <label className="ag-check"><input type="checkbox" checked={draft.reflect} onChange={(e) => setDraft({ ...draft, reflect: e.target.checked })} /> Reflection: review and self-correct answers</label>
          <button type="submit">Create agent</button>
        </form>
      </div>
    </section>
  );
}

function PlaygroundTab({ agents, plugins, act }: { agents: Agent[]; plugins: Plugin[]; act: Act }) {
  const [agentId, setAgentId] = useState<number | "">("");
  const [message, setMessage] = useState("");
  const [prompt, setPrompt] = useState("");
  const [tools, setTools] = useState<string[] | null>(null);
  const agent = agents.find((a) => a.id === agentId);
  return (
    <section className="ag-form">
      <h3>Playground and debugger</h3>
      <label>Agent<select value={agentId} onChange={(e) => { setAgentId(e.target.value ? Number(e.target.value) : ""); setTools(null); setPrompt(""); }}>
        <option value="">Blank assistant</option>{agents.map((a) => <option key={a.id} value={a.id}>{a.name} (v{a.version})</option>)}</select></label>
      <label>Instructions override (not saved)<textarea rows={3} value={prompt} placeholder={agent?.system_prompt ?? "You are a helpful assistant."} onChange={(e) => setPrompt(e.target.value)} /></label>
      <fieldset><legend>Tools</legend>{plugins.map((p) => (
        <label key={p.name} className="ag-check"><input type="checkbox" checked={(tools ?? agent?.tools ?? []).includes(p.name)}
          onChange={() => { const now = tools ?? agent?.tools ?? []; setTools(now.includes(p.name) ? now.filter((t) => t !== p.name) : [...now, p.name]); }} />{p.name}</label>
      ))}</fieldset>
      <label>Message<textarea required rows={3} value={message} onChange={(e) => setMessage(e.target.value)} /></label>
      <button disabled={!message.trim()} onClick={() => act(() => call<Run>("/agents/playground", "POST", {
        message, agent_id: agentId || null, system_prompt: prompt || null, tools })) }>Run</button>
    </section>
  );
}

function TeamTab({ agents, act }: { agents: Agent[]; act: Act }) {
  const [ids, setIds] = useState<number[]>([]);
  const [goal, setGoal] = useState("");
  const [approval, setApproval] = useState(true);
  const toggle = (id: number) => setIds((now) => now.includes(id) ? now.filter((x) => x !== id) : [...now, id].slice(0, 6));
  return (
    <section className="ag-form">
      <h3>Multi-agent team</h3>
      <p className="ag-muted">The orchestrator plans the goal, assigns steps to agents, and each agent builds on the previous ones. Swarm runs every agent in parallel and merges their answers.</p>
      <fieldset><legend>Agents ({ids.length}/6)</legend>{agents.map((a) => (
        <label key={a.id} className="ag-check"><input type="checkbox" checked={ids.includes(a.id)} onChange={() => toggle(a.id)} />{a.name}</label>))}</fieldset>
      <label>Goal<textarea rows={3} value={goal} onChange={(e) => setGoal(e.target.value)} /></label>
      <label className="ag-check"><input type="checkbox" checked={approval} onChange={(e) => setApproval(e.target.checked)} /> Human in the loop: approve the plan first</label>
      <div className="ag-row">
        <button disabled={!ids.length || !goal.trim()} onClick={() => act(() => call<Run>("/agents/team", "POST", { goal, agent_ids: ids, require_approval: approval }))}>Run team</button>
        <button className="ag-secondary" disabled={ids.length < 2 || !goal.trim()} onClick={() => act(() => call<Run>("/agents/swarm", "POST", { task: goal, agent_ids: ids }))}>Run as swarm</button>
      </div>
    </section>
  );
}

function WorkflowsTab({ agents, workflows, nameOf, act }: { agents: Agent[]; workflows: Workflow[]; nameOf: Record<number, string>; act: Act }) {
  const [name, setName] = useState("");
  const [steps, setSteps] = useState<WorkflowStep[]>([]);
  const [input, setInput] = useState<Record<number, string>>({});
  const update = (i: number, patch: Partial<WorkflowStep>) => setSteps((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const move = (i: number, by: number) => setSteps((s) => { const n = [...s]; const [x] = n.splice(i, 1); n.splice(Math.max(0, Math.min(n.length, i + by)), 0, x); return n; });
  return (
    <section className="ag-two">
      <div>
        <h3>Visual workflow builder</h3>
        <label className="ag-form">Name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <div className="ag-flow">
          {steps.map((s, i) => (
            <div className="ag-node" key={i}>
              <div className="ag-node-head"><b>Step {i + 1}</b>
                <span><button className="ag-icon" onClick={() => move(i, -1)} aria-label="Move up">↑</button>
                  <button className="ag-icon" onClick={() => move(i, 1)} aria-label="Move down">↓</button>
                  <button className="ag-icon" onClick={() => setSteps((x) => x.filter((_, j) => j !== i))} aria-label="Remove">✕</button></span></div>
              <select value={s.agent_id} onChange={(e) => update(i, { agent_id: Number(e.target.value) })}>{agents.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select>
              <textarea rows={2} value={s.instruction} onChange={(e) => update(i, { instruction: e.target.value })} placeholder="Use {input} and {previous}" />
              <label className="ag-check"><input type="checkbox" checked={s.require_approval} onChange={(e) => update(i, { require_approval: e.target.checked })} /> Needs human approval</label>
              {i < steps.length - 1 && <div className="ag-arrow">↓</div>}
            </div>
          ))}
          <button className="ag-secondary" disabled={!agents.length} onClick={() => setSteps((s) => [...s, { agent_id: agents[0].id, instruction: s.length ? "Improve this: {previous}" : "Work on: {input}", require_approval: false }])}>+ Add step</button>
        </div>
        <button disabled={!name.trim() || !steps.length} onClick={() => act(async () => { await call("/agents/workflows", "POST", { name, steps }); setName(""); setSteps([]); })}>Save workflow</button>
      </div>
      <div>
        <h3>Workflows</h3>
        {workflows.map((w) => (
          <div className="ag-card" key={w.id}>
            <b>{w.name}</b>
            <small>{w.steps.map((s) => `${nameOf[s.agent_id] ?? "?"}${s.require_approval ? " ⏸" : ""}`).join(" → ")}</small>
            <div className="ag-row"><input placeholder="Input" value={input[w.id] ?? ""} onChange={(e) => setInput({ ...input, [w.id]: e.target.value })} />
              <button disabled={!(input[w.id] ?? "").trim()} onClick={() => act(() => call<Run>(`/agents/workflows/${w.id}/run`, "POST", { input: input[w.id] }))}>Run</button></div>
          </div>
        ))}
        {!workflows.length && <p className="ag-muted">No workflows yet.</p>}
      </div>
    </section>
  );
}

function ResearchTab({ act }: { act: Act }) {
  const [question, setQuestion] = useState("");
  const [web, setWeb] = useState(true);
  return (
    <section className="ag-form">
      <h3>Autonomous research mode</h3>
      <p className="ag-muted">Plans sub-questions, gathers sources from your documents and the web, writes a cited report, then reviews and corrects it.</p>
      <label>Question<textarea rows={3} value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
      <label className="ag-check"><input type="checkbox" checked={web} onChange={(e) => setWeb(e.target.checked)} /> Use web search (if enabled)</label>
      <button disabled={question.trim().length < 3} onClick={() => act(() => call<Run>("/agents/research", "POST", { question, use_web: web }))}>Research</button>
    </section>
  );
}

function ABTab({ act }: { act: Act }) {
  const [a, setA] = useState("Answer in three short bullet points.");
  const [b, setB] = useState("Answer in one clear paragraph.");
  const [inputs, setInputs] = useState("What is RAG?\nWhy use multiple agents?");
  return (
    <section className="ag-form">
      <h3>A/B prompt testing</h3>
      <div className="ag-two"><label>Prompt A<textarea rows={4} value={a} onChange={(e) => setA(e.target.value)} /></label>
        <label>Prompt B<textarea rows={4} value={b} onChange={(e) => setB(e.target.value)} /></label></div>
      <label>Test inputs (one per line, up to 5)<textarea rows={4} value={inputs} onChange={(e) => setInputs(e.target.value)} /></label>
      <button onClick={() => act(() => call<Run>("/agents/ab-test", "POST", { prompt_a: a, prompt_b: b,
        inputs: inputs.split("\n").map((s) => s.trim()).filter(Boolean).slice(0, 5) }))}>Run A/B test</button>
    </section>
  );
}

function GraphView({ graph }: { graph: Graph }) {
  const size = 520;
  const positions = useMemo(() => {
    const docs = graph.nodes.filter((n) => n.type === "document");
    const ents = graph.nodes.filter((n) => n.type !== "document");
    const place = (list: typeof graph.nodes, r: number) => list.map((n, i) => [n.id, {
      x: size / 2 + r * Math.cos((2 * Math.PI * i) / Math.max(1, list.length)), y: size / 2 + r * Math.sin((2 * Math.PI * i) / Math.max(1, list.length)) }] as const);
    return Object.fromEntries([...place(docs, 90), ...place(ents, 220)]);
  }, [graph]);
  if (!graph.nodes.length) return <p className="ag-muted">The graph fills in from document insights. Upload PDFs and open their insights first.</p>;
  return (
    <section>
      <p className="ag-muted">{graph.stats.documents} documents · {graph.stats.entities} entities · {graph.stats.edges} links</p>
      <svg viewBox={`0 0 ${size} ${size}`} className="ag-graph" role="img" aria-label="Knowledge graph">
        {graph.edges.map((e, i) => { const a = positions[e.source]; const b = positions[e.target]; return a && b ? <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={e.relation} /> : null; })}
        {graph.nodes.map((n) => { const p = positions[n.id]; return p ? <g key={n.id}><circle cx={p.x} cy={p.y} r={n.type === "document" ? 9 : 6} className={n.type} /><text x={p.x + 10} y={p.y + 4}>{n.label.slice(0, 22)}</text></g> : null; })}
      </svg>
    </section>
  );
}

function KeysTab({ keys, setKeys, setError }: { keys: ApiKey[]; setKeys: (k: ApiKey[]) => void; setError: (s: string) => void }) {
  const [name, setName] = useState("");
  const [role, setRole] = useState("viewer");
  const [created, setCreated] = useState("");
  const reload = () => call<ApiKey[]>("/agents/api-keys").then(setKeys);
  return (
    <section className="ag-form">
      <h3>Team access: API keys with roles</h3>
      <p className="ag-muted">viewer = read only · editor = build and run agents · admin = also delete and manage keys. Use a key with the SDK or as the X-API-Key header.</p>
      <div className="ag-row"><input placeholder="Who is it for?" value={name} onChange={(e) => setName(e.target.value)} />
        <select value={role} onChange={(e) => setRole(e.target.value)}><option>viewer</option><option>editor</option><option>admin</option></select>
        <button disabled={!name.trim()} onClick={() => call<{ key: string }>("/agents/api-keys", "POST", { name, role })
          .then((k) => { setCreated(k.key); setName(""); return reload(); }).catch((e) => setError(e.message))}>Create key</button></div>
      {created && <p className="ag-notice">Copy this key now, it is shown only once: <code>{created}</code></p>}
      <table className="ag-table"><thead><tr><th>Name</th><th>Role</th><th>Key</th><th>Last used</th><th /></tr></thead>
        <tbody>{keys.map((k) => <tr key={k.id} className={k.revoked ? "ag-revoked" : ""}><td>{k.name}</td><td>{k.role}</td><td><code>{k.prefix}…</code></td>
          <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "never"}</td>
          <td>{!k.revoked && <button className="ag-secondary" onClick={() => call(`/agents/api-keys/${k.id}`, "DELETE").then(reload).catch((e) => setError(e.message))}>Revoke</button>}</td></tr>)}</tbody></table>
    </section>
  );
}
