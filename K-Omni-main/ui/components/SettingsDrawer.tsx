"use client";

import { useState } from "react";
import { formatBytes, pullModel, type Health, type ModelInfo, type Settings } from "@/lib/api";

export function SettingsDrawer({ settings, models, health, onSave, onClose, onModelsChanged }: {
  settings: Settings;
  models: ModelInfo[];
  health: Health | null;
  onSave: (s: Settings) => Promise<void>;
  onClose: () => void;
  onModelsChanged: () => Promise<void>;
}) {
  const [draft, setDraft] = useState<Settings>(settings);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [pullName, setPullName] = useState("");
  const [pull, setPull] = useState<{ status: string; pct: number } | null>(null);

  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setDraft((d) => ({ ...d, [k]: v }));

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

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-label="Settings">
        <h2>Settings<span className="spacer" /><button className="iconbtn" onClick={onClose} aria-label="Close">✕</button></h2>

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
            <input className="input" placeholder="Download a model, e.g. qwen3.5:4b" value={pullName}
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
          <div className="help">Any model your local Ollama has works. Models with tool support give the best results.</div>
        </div>

        <div className="field">
          <label>Project folder</label>
          <input className="input" value={draft.workspace} placeholder={"C:\\Users\\you\\code\\my-project"}
            onChange={(e) => set("workspace", e.target.value)} spellCheck={false} />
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
            {draft.mode === "ask" && "Reading is free; every edit and command waits for your approval."}
            {draft.mode === "auto" && "Edits and allowed commands run without asking. Dangerous commands stay blocked."}
            {draft.mode === "readonly" && "The agent can look but never change files or run non-test commands."}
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
        <div className="row" style={{ gap: 12 }}>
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
          On 8 GB RAM / 4 GB GPU keep context at 4096 so the model stays on the GPU. A token cap per step keeps
          one step from running away; OMNI re-runs the project tests before accepting &quot;done&quot;.
        </div>

        {error && <div className="notice err">{error}</div>}
        <div className="row">
          <span className="spacer" />
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save"}</button>
        </div>
      </aside>
    </div>
  );
}
