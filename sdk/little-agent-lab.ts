/**
 * Little Agent Lab TypeScript SDK (no dependencies; works in Node 18+, Deno, Bun and browsers).
 *
 *   import { LittleAgentLab } from "./little-agent-lab";
 *   const lab = new LittleAgentLab({ baseUrl: "https://your-host/api", apiKey: process.env.LAL_API_KEY });
 *   const agents = await lab.agents.list();
 *   const run = await lab.agents.run(agents[0].id, "Summarise our refund policy");
 *   for await (const ev of lab.agents.stream(agents[0].id, "Plan a launch")) console.log(ev.type, ev.data);
 *   const reply = await lab.chat("agent:1", [{ role: "user", content: "hi" }]);   // OpenAI-compatible
 */

export type Message = { role: "system" | "user" | "assistant"; content: string };
export type Agent = { id: number; name: string; role: string; system_prompt: string; model: string | null;
  tools: string[]; temperature: number; reflect: boolean; version: number };
export type Run = { id: string; kind: string; status: string; output: string | null; error: string | null;
  tokens_in: number; tokens_out: number; duration_ms: number };
export type StreamEvent = { type: string; data: Record<string, unknown> };

export class LabError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export class LittleAgentLab {
  private baseUrl: string;
  private apiKey?: string;

  constructor(options: { baseUrl?: string; apiKey?: string } = {}) {
    this.baseUrl = (options.baseUrl ?? "http://localhost:8000").replace(/\/$/, "");
    this.apiKey = options.apiKey;
  }

  async request<T = unknown>(path: string, method = "GET", body?: unknown): Promise<T> {
    const response = await fetch(this.baseUrl + path, { method, headers: this.headers(body !== undefined),
      body: body === undefined ? undefined : JSON.stringify(body) });
    if (response.status === 204) return undefined as T;
    const text = await response.text();
    const data = text && (response.headers.get("content-type") ?? "").includes("json") ? JSON.parse(text) : text;
    if (!response.ok) throw new LabError(response.status, typeof data === "object" && data?.detail ? String(data.detail) : `HTTP ${response.status}`);
    return data as T;
  }

  private headers(json: boolean): Record<string, string> {
    const h: Record<string, string> = {};
    if (json) h["Content-Type"] = "application/json";
    if (this.apiKey) h["X-API-Key"] = this.apiKey;
    return h;
  }

  private async *sse(path: string, body: unknown): AsyncGenerator<StreamEvent> {
    const response = await fetch(this.baseUrl + path, { method: "POST", headers: this.headers(true), body: JSON.stringify(body) });
    if (!response.ok || !response.body) throw new LabError(response.status, `HTTP ${response.status}`);
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() ?? "";
      for (const part of parts) {
        const type = /^event: (.*)$/m.exec(part)?.[1] ?? "message";
        const data = /^data: (.*)$/m.exec(part)?.[1];
        if (data) yield { type, data: JSON.parse(data) };
      }
    }
  }

  /** OpenAI-compatible chat. model: "agent:<id>" runs an agent; anything else goes to the model router. */
  async chat(model: string, messages: Message[], options: { temperature?: number } = {}): Promise<string> {
    const r = await this.request<{ choices: { message: { content: string } }[] }>("/v1/chat/completions", "POST",
      { model, messages, ...options });
    return r.choices[0].message.content;
  }

  agents = {
    list: () => this.request<Agent[]>("/agents"),
    get: (id: number) => this.request<Agent>(`/agents/${id}`),
    create: (agent: Partial<Agent> & { name: string; system_prompt: string }) => this.request<Agent>("/agents", "POST", agent),
    update: (id: number, patch: Partial<Agent>) => this.request<Agent>(`/agents/${id}`, "PATCH", patch),
    delete: (id: number) => this.request<void>(`/agents/${id}`, "DELETE"),
    run: (id: number, task: string) => this.request<Run>(`/agents/${id}/invoke`, "POST", { task }),
    background: (id: number, task: string) => this.request<{ run_id: string }>(`/platform/agents/${id}/background`, "POST", { task }),
    stream: (id: number, task: string) => this.sse(`/platform/agents/${id}/stream`, { task }),
    clone: (id: number) => this.request<Agent>(`/platform/agents/${id}/clone`, "POST"),
    rate: (id: number, stars: number, comment = "") => this.request(`/platform/agents/${id}/rate`, "POST", { stars, comment }),
    share: (id: number) => this.request<{ url: string }>(`/platform/agents/${id}/share`, "POST"),
    lifecycle: (id: number, state: string) => this.request(`/platform/agents/${id}/lifecycle`, "POST", { state }),
    certify: (id: number, cases: { input: string; expect: string[] }[]) => this.request(`/platform/agents/${id}/certify`, "POST", { cases }),
  };

  runs = {
    list: () => this.request<Run[]>("/agents/runs"),
    get: (id: string) => this.request<Run>(`/agents/runs/${id}`),
    trace: (id: string) => this.request(`/platform/traces/${id}`),
    approve: (id: string, approved: boolean) => this.request(`/agents/runs/${id}/approve`, "POST", { approved }),
  };

  workflows = {
    list: () => this.request("/agents/workflows"),
    run: (id: number, input: string) => this.request<Run>(`/agents/workflows/${id}/run`, "POST", { input }),
    versions: (id: number) => this.request(`/platform/workflows/${id}/versions`),
    export: (id: number, framework: "langgraph" | "crewai") => this.request<string>(`/platform/workflows/${id}/export/${framework}`),
  };

  knowledge = {
    list: () => this.request("/platform/kb"),
    create: (name: string, urls: string[], options: { max_pages?: number; sync_hours?: number } = {}) =>
      this.request("/platform/kb", "POST", { name, urls, ...options }),
    search: (q: string, mode: "hybrid" | "keyword" | "fuzzy" | "graph" = "hybrid") =>
      this.request(`/platform/search?q=${encodeURIComponent(q)}&mode=${mode}`),
  };

  memory = {
    list: (agentId?: number) => this.request(`/platform/memory${agentId ? `?agent_id=${agentId}` : ""}`),
    add: (fact: string, agentId?: number) => this.request("/platform/memory", "POST", { fact, agent_id: agentId }),
  };

  platform = {
    overview: () => this.request("/platform/overview"),
    observability: (days = 14) => this.request(`/platform/observability?days=${days}`),
    flags: () => this.request("/platform/flags"),
    setFlag: (key: string, enabled: boolean) => this.request(`/platform/flags/${key}`, "PUT", { enabled }),
    emit: (name: string, payload: Record<string, unknown>) => this.request("/platform/events/emit", "POST", { name, payload }),
  };
}
