// Typed client for the OMNI backend (via the same-origin proxy at /api/*).

export type Mode = "ask" | "auto" | "readonly";

export interface Settings {
  model: string;
  workspace: string;
  mode: Mode;
  num_ctx: number;
  temperature: number;
  tool_mode: "auto" | "native" | "json";
  max_steps: number;
  output_language?: string;
  think?: "off" | "on" | "low" | "medium" | "high" | "default";
  num_predict?: number;
}

export interface ModelInfo {
  name: string;
  size_bytes: number;
  parameter_size: string;
  quantization: string;
  family: string;
}

export interface AgentEvent {
  seq: number;
  kind: string; // info | warn | error | assistant | tool_call | tool_result | approval | approval_result | final | end
  message: string;
  data: Record<string, unknown>;
  time: number;
}

export interface SessionSummary {
  id: string;
  task: string;
  model: string;
  workspace: string;
  status: "running" | "waiting" | "done" | "error" | "max_steps" | "stopped";
  result: { status: string; summary: string; changed_files: string[] } | null;
  created: number;
}

export interface Health {
  ollama: { ok: boolean; base_url: string; version?: string; error?: string };
  settings: Settings;
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`);
  return body as T;
}

export const api = {
  health: () => call<Health>("health"),
  models: () => call<{ models: ModelInfo[] }>("models").then((r) => r.models),
  getSettings: () => call<Settings>("settings"),
  saveSettings: (s: Settings) => call<Settings>("settings", { method: "PUT", body: JSON.stringify(s) }),
  sessions: () => call<{ sessions: SessionSummary[] }>("sessions").then((r) => r.sessions),
  session: (id: string) => call<SessionSummary & { events: AgentEvent[] }>(`sessions/${id}`),
  start: (task: string) => call<SessionSummary>("sessions", { method: "POST", body: JSON.stringify({ task }) }),
  answer: (id: string, answer: "yes" | "no" | "always") =>
    call(`sessions/${id}/approval`, { method: "POST", body: JSON.stringify({ answer }) }),
  stop: (id: string) => call(`sessions/${id}/stop`, { method: "POST" }),
  undo: (id: string) => call<{ restored: string[] }>(`sessions/${id}/undo`, { method: "POST" }),
};

/** Read a server-sent-event stream from a fetch response, calling onData for each JSON payload. */
export async function readSSE(res: Response, onData: (data: unknown) => void, signal?: AbortSignal) {
  if (!res.body) return;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (!signal?.aborted) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buffer.indexOf("\n\n")) >= 0) {
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (!line.startsWith("data: ")) continue;
        let parsed: unknown;
        try {
          parsed = JSON.parse(line.slice(6));
        } catch {
          continue; // ignore malformed line
        }
        onData(parsed); // errors thrown by the callback propagate to the caller
      }
    }
  }
}

export function streamEvents(id: string, after: number, onEvent: (e: AgentEvent) => void, signal: AbortSignal) {
  return fetch(`/api/sessions/${id}/events?after=${after}`, { signal, cache: "no-store" }).then((res) =>
    readSSE(res, (d) => onEvent(d as AgentEvent), signal),
  );
}

export function pullModel(name: string, onProgress: (p: Record<string, unknown>) => void, signal?: AbortSignal) {
  return fetch("/api/models/pull", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
    signal,
  }).then(async (res) => {
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail ?? `HTTP ${res.status}`);
    }
    return readSSE(res, (d) => onProgress(d as Record<string, unknown>), signal);
  });
}

export function formatBytes(n: number): string {
  if (!n) return "";
  const gb = n / 1024 ** 3;
  return gb >= 1 ? `${gb.toFixed(1)} GB` : `${(n / 1024 ** 2).toFixed(0)} MB`;
}
