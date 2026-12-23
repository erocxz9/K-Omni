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
  provider?: string;
  base_url?: string;
  allow_remote?: boolean;
  max_minutes?: number;
  setup_done?: boolean;
}

export interface Conversation { id: string; title: string; created: number; updated: number; archived: number }
export interface SetupInfo {
  needed: boolean;
  settings: Settings;
  hardware: {
    os: string;
    ram: { total_bytes: number; available_bytes: number } | null;
    gpu: { name: string; total_bytes: number; used_bytes: number } | null;
    disk: { total_bytes: number; free_bytes: number } | null;
  };
  ollama: { ok: boolean };
  recommendation: string;
}
export interface DiagnosticCheck { name: string; status: "ok" | "warn" | "error"; detail: string; can_restore?: boolean }
export interface Diagnostics { checks: DiagnosticCheck[]; system: { os: string; python: string; packaged: boolean } }
export interface ChatMessage { seq: number; role: "user" | "assistant" | "task_context"; content: string; model?: string; time: number }
export interface TaskDraft {
  task: string; conversation_id: string; workspace: string; mode: Mode; model: string; provider: string;
}

export interface Provider {
  name: string;
  kind: "ollama" | "openai" | "anthropic";
  base_url: string;
  remote: boolean;
  key_env: string;
  key_set: boolean;
}

export interface GpuInfo { name: string; total_bytes: number; used_bytes: number }

export interface Runtime {
  gpu: GpuInfo | null;
  ram?: { total_bytes: number; available_bytes: number } | null;
  disk?: { total_bytes: number; free_bytes: number } | null;
  loaded: { name: string; size_bytes: number; vram_bytes: number; gpu_percent: number; context_length?: number }[];
}

export interface GpuPlan {
  model: string;
  gpu: GpuInfo | null;
  recommended_ctx: number;
  fits: boolean | null;
  current_fits: boolean | null;
  estimate_bytes: number | null;
  current_estimate_bytes?: number;
  reason: string;
  ram_advice?: string;
}

export interface StepMetrics {
  step: number;
  seconds: number;
  prompt_tokens: number;
  gen_tokens: number;
  tokens_per_s: number;
  num_ctx: number;
  context_tokens_est?: number;
  truncated: boolean;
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
  title?: string;   // the user's name for the task; empty = show the request
  model: string;
  workspace: string;
  status: "queued" | "running" | "waiting" | "done" | "error" | "max_steps" | "stopped" | "interrupted" | "time_limit" | "needs_review";
  result: { status: string; summary: string; changed_files: string[] } | null;
  created: number;
  folder_gone?: boolean;       // merged, discarded or moved: there is nothing to compare or undo any more
  kept_copy?: boolean;         // an isolated task whose own copy is still there: review, merge or discard it
  access?: TaskAccess | null;  // captured when the task started (OMNI-CHAT-005); null for tasks from history
}

export interface WorktreeReview { repo: string; commit: string; files: string[]; flagged: string[]; diff: string; review: string }
export interface Workflow { id: string; name: string; use_when: string; stages: { id: string; role: string }[] }

export type AccessAction = "allow" | "ask" | "deny";

/** What a task can access, from its own settings at start. Mirrors agent/access.py. */
export interface TaskAccess {
  workspace: string;
  provider: string;
  model: string;
  remote: boolean;
  endpoint: string;
  mode: Mode;
  max_steps: number;
  max_minutes: number;
  tools: { read: string[]; write: string[]; command: string[] };
  rules: {
    read_files: AccessAction; change_files: AccessAction; commit: AccessAction; test_commands: AccessAction;
    readonly_git: AccessAction; other_commands: AccessAction; outside_folder: AccessAction;
  };
  always_denied: { programs: string[]; git: string[] };
}

export interface Health {
  ollama: { ok: boolean; base_url: string; remote?: boolean; version?: string; error?: string };
  settings: Settings;
}

// SEC-02: the launcher opens this page as /?launch=<single-use code>. Before any other API call the page trades the
// code for its session cookie (HttpOnly, SameSite=Strict: scripts cannot read it) and removes the code from the URL.
// Every request also carries X-OMNI-Request, which the backend requires on state-changing calls.
const OMNI_HEADERS = { "X-OMNI-Request": "1" };
let sessionReady: Promise<void> | null = null;

export function ensureSession(): Promise<void> {
  if (!sessionReady) {
    sessionReady = (async () => {
      if (typeof window === "undefined") return;
      const code = new URLSearchParams(window.location.search).get("launch");
      if (!code) return;   // reloads keep the cookie; the code was single-use anyway
      window.history.replaceState(null, "", window.location.pathname);
      await fetch("/api/session/start", {
        method: "POST",
        headers: { "Content-Type": "application/json", ...OMNI_HEADERS },
        body: JSON.stringify({ code }),
        cache: "no-store",
      }).catch(() => undefined);
    })();
  }
  return sessionReady;
}

/** The app window's own bridge (R3): the window, not the core, shows the folder dialog. Null in a plain browser. */
type NativeApi = { pick_folder: (start: string) => Promise<string | null>; attention?: () => Promise<void> };
let nativeReady: Promise<NativeApi | null> | null = null;
function nativeApi(): Promise<NativeApi | null> {
  if (!nativeReady) {
    nativeReady = new Promise((resolve) => {
      if (typeof window === "undefined") return resolve(null);
      const w = window as unknown as { pywebview?: { api?: NativeApi } };
      if (w.pywebview?.api?.pick_folder) return resolve(w.pywebview.api);
      const timer = setTimeout(() => resolve(null), 1500);   // a plain browser never sends pywebviewready
      window.addEventListener("pywebviewready", () => { clearTimeout(timer); resolve(w.pywebview?.api ?? null); }, { once: true });
    });
  }
  return nativeReady;
}

/** Flash OMNI's taskbar button; the window ignores it when it is already in front. */
export function askForAttention() {
  nativeApi().then((n) => n?.attention?.()).catch(() => undefined);
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  await ensureSession();
  const res = await fetch(`/api/${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...OMNI_HEADERS, ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`), { status: res.status });
  return body as T;
}

export const api = {
  health: () => call<Health>("health"),
  models: () => call<{ models: ModelInfo[] }>("models").then((r) => r.models),
  getSettings: () => call<Settings>("settings"),
  saveSettings: (s: Settings) => call<Settings>("settings", { method: "PUT", body: JSON.stringify(s) }),
  sessions: (archived = false) => call<{ sessions: SessionSummary[] }>(`sessions?archived=${archived}`).then((r) => r.sessions),
  session: (id: string) => call<SessionSummary & { events: AgentEvent[] }>(`sessions/${id}`),
  start: (task: string, conversationId = "", isolated = false, workflow = "") =>
    call<SessionSummary>("sessions", { method: "POST", body: JSON.stringify({ task, conversation_id: conversationId, isolated, workflow }) }),
  workflows: () => call<{ workflows: Workflow[] }>("workflows").then((r) => r.workflows),
  changes: (id: string) => call<{ files: { path: string; diff: string }[] }>(`sessions/${id}/changes`).then((r) => r.files),
  worktree: (id: string) => call<WorktreeReview>(`sessions/${id}/worktree`),
  mergeWorktree: (id: string, review: string) =>
    call<{ merged: string[] }>(`sessions/${id}/worktree/merge`, { method: "POST", body: JSON.stringify({ review }) }),
  discardWorktree: (id: string) => call<{ discarded: boolean }>(`sessions/${id}/worktree/discard`, { method: "POST" }),
  takeOver: (id: string) => call<{ ok: boolean }>(`sessions/${id}/take-over`, { method: "POST" }),
  keepAlive: () => call<{ ok: boolean }>("session"),
  conversations: (q = "", archived = false) =>
    call<{ conversations: Conversation[] }>(`conversations?q=${encodeURIComponent(q)}&archived=${archived}`).then((r) => r.conversations),
  newConversation: () => call<Conversation>("conversations", { method: "POST", body: JSON.stringify({}) }),
  conversation: (id: string) =>
    call<Conversation & { messages: ChatMessage[]; tasks: { id: string; task: string; status: string }[] }>(`conversations/${id}`),
  sendMessage: (id: string, text: string) =>
    call<{ conversation: Conversation; reply: { role: string; content: string } }>(`conversations/${id}/messages`,
      { method: "POST", body: JSON.stringify({ text }) }),
  renameConversation: (id: string, title: string) =>
    call<Conversation>(`conversations/${id}/rename`, { method: "POST", body: JSON.stringify({ title }) }),
  archiveConversation: (id: string, archived = true) =>
    call<Conversation>(`conversations/${id}/archive?archived=${archived}`, { method: "POST" }),
  deleteConversation: (id: string) => call<{ deleted: boolean }>(`conversations/${id}/delete`, { method: "POST" }),
  archiveTask: (id: string, archived = true) =>
    call<{ archived: boolean }>(`sessions/${id}/archive?archived=${archived}`, { method: "POST" }),
  renameTask: (id: string, title: string) =>
    call<SessionSummary>(`sessions/${id}/rename`, { method: "POST", body: JSON.stringify({ title }) }),
  deleteTask: (id: string) => call<{ deleted: boolean }>(`sessions/${id}/delete`, { method: "POST" }),
  askAboutTask: (id: string) => call<Conversation>(`sessions/${id}/ask`, { method: "POST" }),
  promote: (id: string) => call<TaskDraft>(`conversations/${id}/promote`, { method: "POST" }),
  answer: (id: string, answer: "yes" | "no" | "always", approvalId: string) =>
    call(`sessions/${id}/approval`, { method: "POST", body: JSON.stringify({ answer, approval_id: approvalId }) }),
  stop: (id: string) => call(`sessions/${id}/stop`, { method: "POST" }),
  undo: (id: string) => call<{ restored: string[] }>(`sessions/${id}/undo`, { method: "POST" }),
  providers: () => call<{ providers: Provider[] }>("providers").then((r) => r.providers),
  providerModels: (name: string, baseUrl = "") =>
    call<{ models: string[] }>(`providers/${encodeURIComponent(name)}/models?base_url=${encodeURIComponent(baseUrl)}`)
      .then((r) => r.models),
  runtime: () => call<Runtime>("runtime"),
  gpuPlan: (model: string, numCtx: number) =>
    call<GpuPlan>(`runtime/plan?model=${encodeURIComponent(model)}&num_ctx=${numCtx}`),
  setup: () => call<SetupInfo>("setup"),
  diagnostics: () => call<Diagnostics>("diagnostics"),
  quit: () => call<{ ok: boolean }>("quit", { method: "POST" }),
  restoreBackup: () => call<{ restored: boolean; previous_file_kept_as: string }>("recovery/restore-backup", { method: "POST" }),
  capabilities: async () =>
    (await nativeApi()) ? { folder_picker: true } : call<{ folder_picker: boolean }>("capabilities"),
  pickFolder: async (start = "") => {
    const native = await nativeApi();
    if (native) return (await native.pick_folder(start)) ?? null;
    return call<{ folder: string | null }>("pick-folder", { method: "POST" }).then((r) => r.folder);
  },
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
  return ensureSession().then(() => fetch(`/api/sessions/${id}/events?after=${after}`, { signal, cache: "no-store" })).then((res) =>
    readSSE(res, (d) => onEvent(d as AgentEvent), signal),
  );
}

export function pullModel(name: string, onProgress: (p: Record<string, unknown>) => void, signal?: AbortSignal) {
  return ensureSession().then(() => fetch("/api/models/pull", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...OMNI_HEADERS },
    body: JSON.stringify({ name }),
    signal,
  })).then(async (res) => {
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
