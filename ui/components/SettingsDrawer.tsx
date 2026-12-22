"use client";

import { useEffect, useState } from "react";
import {
  api, formatBytes, pullModel,
  type GpuPlan, type Health, type ModelInfo, type Provider, type Settings,
} from "@/lib/api";

const LABELS: Record<string, string> = {
  ollama: "Ollama (this PC)", "ollama-openai": "Ollama, OpenAI API", lmstudio: "LM Studio", llamacpp: "llama.cpp server",
  vllm: "vLLM", jan: "Jan", localai: "LocalAI", koboldcpp: "KoboldCpp", tabbyapi: "TabbyAPI",
  openai: "OpenAI", gemini: "Google Gemini", mistral: "Mistral", groq: "Groq", openrouter: "OpenRouter",
  deepseek: "DeepSeek", anthropic: "Anthropic Claude",
};

export function SettingsDrawer({ settings, models, health, onSave, onClose, onModelsChanged }: {
  settings: Settings;
  models: ModelInfo[];
  health: Health | null;
  onSave: (s: Settings) => Promise<void>;
  onClose: () => void;
  onModelsChanged: () => Promise<void>;
}) {
  const [draft, setDraft] = useState<Settings>({ provider: "ollama", base_url: "", allow_remote: false, ...settings });
  const [error, setError] = useState("");

  async function quit() {   // R3: stops the core; the server answers 409 while a task is unfinished
    setError("");
    try {
      await api.quit();
      document.body.innerHTML = "<p style='font-family:sans-serif;padding:2em'>OMNI has stopped. You can close this window.</p>";
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const [saving, setSaving] = useState(false);
  const [pullName, setPullName] = useState("");
  const [pull, setPull] = useState<{ status: string; pct: number } | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [remoteModels, setRemoteModels] = useState<string[]>([]);
  const [remoteNote, setRemoteNote] = useState("");
  const [canPick, setCanPick] = useState(false);
  const [plan, setPlan] = useState<GpuPlan | null>(null);

  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setDraft((d) => ({ ...d, [k]: v }));
  const provider = draft.provider ?? "ollama";
  const preset = providers.find((p) => p.name === provider);
  const isOllama = provider === "ollama";

  useEffect(() => {
    api.providers().then(setProviders).catch(() => setProviders([]));
    api.capabilities().then((c) => setCanPick(c.folder_picker)).catch(() => setCanPick(false));
  }, []);

  // model names offered by a non-Ollama provider (best effort; typing a name always works)
  useEffect(() => {
    setRemoteModels([]);
    setRemoteNote("");
    if (isOllama || !preset || (preset.remote && !draft.allow_remote)) return;
    if (preset.key_env && !preset.key_set) return;
    let current = true; // ignore replies for a provider the user has already switched away from
    api.providerModels(provider, draft.base_url ?? "")
      .then((m) => current && setRemoteModels(m))
      .catch((e) => current && setRemoteNote((e as Error).message));
    return () => { current = false; };
  }, [provider, isOllama, preset, draft.allow_remote, draft.base_url]);

  // GPU-fit recommendation for the chosen Ollama model (E7)
  useEffect(() => {
    setPlan(null);
    if (!isOllama || !draft.model) return;
    const t = setTimeout(() => {
      api.gpuPlan(draft.model, draft.num_ctx).then(setPlan).catch(() => setPlan(null));
    }, 300);
    return () => clearTimeout(t);
  }, [isOllama, draft.model, draft.num_ctx]);

  function chooseProvider(name: string) {
    setDraft((d) => ({ ...d, provider: name, base_url: "", model: name === settings.provider ? settings.model : "" }));
  }

  async function chooseFolder() {
    setError("");
    try {
      const folder = await api.pickFolder();
      if (folder) set("workspace", folder);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function save() {
    setSaving(true);
    setError("");
    try {
      await onSave(draft);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function doPull() {
    const name = pullName.trim();
    if (!name) return;
    setPull({ status: "starting", pct: 0 });
    setError("");
    try {
      await pullModel(name, (p) => {
        if (p.error) throw new Error(String(p.error));
        const total = Number(p.total ?? 0), done = Number(p.completed ?? 0);
        setPull({ status: String(p.status ?? ""), pct: total ? Math.round((done / total) * 100) : 0 });
      });
      await onModelsChanged();
      set("model", name.includes(":") ? name : `${name}:latest`);
      setPullName("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setPull(null);
    }
  }

  const ollamaOk = health?.ollama.ok;
  const local = providers.filter((p) => !p.remote);
  const remote = providers.filter((p) => p.remote);
  // the server decides what counts as another computer; here any typed address offers the choice
  const address = isOllama ? (health?.ollama.remote ? health.ollama.base_url : "") : preset?.remote ? "" : draft.base_url;
  const remoteBlocked = !!preset?.remote && !draft.allow_remote;

  useEffect(() => {  // Escape closes the dialog
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-label="Settings">
        <h2>Settings<span className="spacer" /><button className="iconbtn" onClick={onClose} aria-label="Close">✕</button></h2>

        <div className="field">
          <label>Model source</label>
          <select className="input" value={provider} onChange={(e) => chooseProvider(e.target.value)}>
            <optgroup label="On this PC (free, private)">
              {local.map((p) => <option key={p.name} value={p.name}>{LABELS[p.name] ?? p.name}</option>)}
            </optgroup>
            <optgroup label="Online (your own API key, paid by you)">
              {remote.map((p) => <option key={p.name} value={p.name}>{LABELS[p.name] ?? p.name}</option>)}
            </optgroup>
          </select>
          {!preset?.remote && !isOllama && (
            <input className="input" style={{ marginTop: 6 }} value={draft.base_url ?? ""} spellCheck={false}
              placeholder={`Server address (default ${preset?.base_url ?? ""})`}
              onChange={(e) => set("base_url", e.target.value)} />
          )}
          {(preset?.remote || address) && (
            <>
              <label className="check">
                <input type="checkbox" checked={!!draft.allow_remote} onChange={(e) => set("allow_remote", e.target.checked)} />
                Allow remote models: your task and project files are sent to {address || (LABELS[provider] ?? provider)}
                {address && " (needed only if that is another computer)"}
              </label>
              {preset?.key_env && (
                <div className={`help ${preset.key_set ? "" : "warnline"}`}>
                  {preset.key_set
                    ? <>API key found in <code>{preset.key_env}</code>.</>
                    : <>Set the <code>{preset.key_env}</code> environment variable to your API key, then restart OMNI.
                      Subscription logins (ChatGPT Plus, Claude Pro) cannot be used here.</>}
                </div>
              )}
            </>
          )}
        </div>

        {isOllama ? (
          <>
            <div className="field">
              <label>Ollama</label>
              <div className="row" style={{ fontSize: 13 }}>
                <span className={`dot ${ollamaOk ? "ok" : "bad"}`} />
                <span>{ollamaOk ? `Connected · v${health?.ollama.version} · ${health?.ollama.base_url}` : (health?.ollama.error ?? "checking…")}</span>
              </div>
              {!ollamaOk && <div className="help">Start Ollama (the tray app, or <code>ollama serve</code>) and reopen settings.</div>}
            </div>

            <div className="field">
              <label>Base model</label>
              {models.length === 0 ? (
                <div className="notice">No models installed yet. Download one below.</div>
              ) : (
                <div className="models" role="radiogroup">
                  {models.map((m) => (
                    <div key={m.name} role="radio" aria-checked={draft.model === m.name} tabIndex={0}
                      className={`model ${draft.model === m.name ? "sel" : ""}`}
                      onClick={() => set("model", m.name)}
                      onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && set("model", m.name)}>
                      <span className="radio" />
                      <span className="name">{m.name}</span>
                      <span className="meta">{[m.parameter_size, m.quantization, formatBytes(m.size_bytes)].filter(Boolean).join(" · ")}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="row" style={{ marginTop: 6 }}>
                <input className="input" placeholder="Download a model, e.g. qwen3:4b" value={pullName}
                  onChange={(e) => setPullName(e.target.value)} disabled={!!pull || !ollamaOk}
                  onKeyDown={(e) => e.key === "Enter" && doPull()} />
                <button className="btn" onClick={doPull} disabled={!!pull || !pullName.trim() || !ollamaOk}>Pull</button>
              </div>
              {pull && (
                <>
                  <div className="help">{pull.status} {pull.pct ? `${pull.pct}%` : ""}</div>
                  <div className="progress"><div style={{ width: `${pull.pct}%` }} /></div>
                </>
              )}
            </div>
          </>
        ) : (
          <div className="field">
            <label>Model</label>
            <input className="input" list="provider-models" value={draft.model} spellCheck={false} disabled={remoteBlocked}
              placeholder={provider === "anthropic" ? "claude-opus-5-5" : "Model name"}
              onChange={(e) => set("model", e.target.value)} />
            <datalist id="provider-models">
              {remoteModels.map((m) => <option key={m} value={m} />)}
            </datalist>
            {remoteNote && <div className="help warnline">{remoteNote}</div>}
            {!remoteNote && remoteModels.length > 0 && <div className="help">{remoteModels.length} models available; start typing to filter.</div>}
          </div>
        )}

        <div className="field">
          <label>Project folder</label>
          <div className="row">
            <input className="input" value={draft.workspace} placeholder={"C:\\Users\\you\\code\\my-project"}
              onChange={(e) => set("workspace", e.target.value)} spellCheck={false} />
            {canPick && <button className="btn" onClick={chooseFolder}>Choose…</button>}
          </div>
          <div className="help">The agent can only read and change files inside this folder.</div>
        </div>

        <div className="field">
          <label>Approvals</label>
          <div className="seg">
            {(["ask", "auto", "readonly"] as const).map((m) => (
              <button key={m} className={draft.mode === m ? "on" : ""} onClick={() => set("mode", m)}>
                {m === "ask" ? "Ask first" : m === "auto" ? "Auto" : "Read-only"}
              </button>
            ))}
          </div>
          <div className="help">
            {draft.mode === "ask" && "Reading is free; every edit and command waits for your approval. Running the project tests is approved once per task."}
            {draft.mode === "auto" && "Edits and allowed commands run without asking. Dangerous commands stay blocked."}
            {draft.mode === "readonly" && "The agent can read files and git history; it never changes files or runs commands, including tests."}
          </div>
        </div>

        <div className="row" style={{ gap: 12 }}>
          <div className="field" style={{ flex: 1 }}>
            <label>Context (tokens)</label>
            <input className="input" type="number" min={512} step={512} value={draft.num_ctx}
              onChange={(e) => set("num_ctx", Number(e.target.value))} />
          </div>
          <div className="field" style={{ flex: 1 }}>
            <label>Temperature</label>
            <input className="input" type="number" min={0} max={2} step={0.1} value={draft.temperature}
              onChange={(e) => set("temperature", Number(e.target.value))} />
          </div>
        </div>
        {plan && (
          <div className={`notice ${plan.current_fits === false ? "warn" : ""}`} style={{ marginTop: -8 }}>
            {plan.gpu ? <>{plan.gpu.name} · {formatBytes(plan.gpu.total_bytes)}. </> : <>No NVIDIA GPU detected. </>}
            {plan.current_fits === false
              ? <>Context {draft.num_ctx} needs about {formatBytes(plan.current_estimate_bytes ?? 0)} and will spill to the CPU (2–3× slower). </>
              : plan.current_fits ? <>Context {draft.num_ctx} fits on the GPU. </> : null}
            Recommended: <b>{plan.recommended_ctx}</b>.
            {plan.recommended_ctx !== draft.num_ctx && (
              <button className="btn" style={{ marginLeft: 8 }} onClick={() => set("num_ctx", plan.recommended_ctx)}>Use {plan.recommended_ctx}</button>
            )}
            {plan.fits === false && <div className="help">{plan.reason}</div>}
            {plan.ram_advice && <div className="help warnline">{plan.ram_advice}</div>}
          </div>
        )}
        <div className="row" style={{ gap: 12 }}>
          <div className="field" style={{ flex: 1 }}>
            <label>Time limit per task (min)</label>
            <input className="input" type="number" min={0} max={480} value={draft.max_minutes ?? 30}
              onChange={(e) => set("max_minutes", Number(e.target.value))} title="0 = no limit" />
          </div>
          <div className="field" style={{ flex: 1 }}>
            <label>Max steps</label>
            <input className="input" type="number" min={1} max={200} value={draft.max_steps}
              onChange={(e) => set("max_steps", Number(e.target.value))} />
          </div>
          <div className="field" style={{ flex: 1 }}>
            <label>Tool calling</label>
            <select className="input" value={draft.tool_mode}
              onChange={(e) => set("tool_mode", e.target.value as Settings["tool_mode"])}>
              <option value="auto">Auto</option>
              <option value="native">Native</option>
              <option value="json">JSON fallback</option>
            </select>
          </div>
        </div>
        <div className="row" style={{ display: "flex", gap: 12 }}>
          <div className="field" style={{ flex: 1 }}>
            <label>Thinking</label>
            <select className="input" value={draft.think ?? "default"}
              onChange={(e) => set("think", e.target.value as Settings["think"])}>
              <option value="default">Model default (recommended)</option>
              <option value="on">On</option>
              <option value="low">Low</option>
              <option value="medium">Medium</option>
              <option value="high">High</option>
              <option value="off">Off (some models ramble instead)</option>
            </select>
          </div>
          <div className="field" style={{ flex: 1 }}>
            <label>Max tokens per step</label>
            <input className="input" type="number" min={64} max={32768} value={draft.num_predict ?? 4096}
              onChange={(e) => set("num_predict", Number(e.target.value))} />
          </div>
        </div>
        <div className="help" style={{ marginTop: -10 }}>
          A token cap per step keeps one step from running away; OMNI re-runs the project tests before accepting &quot;done&quot;.
        </div>

        {error && <div className="notice err">{error}</div>}
        <div className="row">
          <button className="btn" onClick={quit}
            title="Stop OMNI's background core. Refused while a task is still running.">Quit OMNI</button>
          <span className="spacer" />
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" onClick={save} disabled={saving || remoteBlocked}>{saving ? "Saving…" : "Save"}</button>
        </div>
      </aside>
    </div>
  );
}
