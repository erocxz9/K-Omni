"use client";

import { useEffect, useState } from "react";
import { api, formatBytes, type ModelInfo, type Settings, type SetupInfo } from "@/lib/api";

const STEPS = ["Welcome", "Your PC", "Model", "Privacy", "Project folder"];

/** First-run wizard (OMNI-DESK-010). Every step can be skipped; nothing is downloaded or sent anywhere from here. */
export function SetupWizard({ info, onDone, onOpenSettings }: {
  info: SetupInfo;
  onDone: (s: Settings) => Promise<void>;
  onOpenSettings: () => void;
}) {
  const [step, setStep] = useState(0);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [model, setModel] = useState(info.settings.model);
  const [workspace, setWorkspace] = useState(info.settings.workspace);
  const [canPick, setCanPick] = useState(false);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const hw = info.hardware;

  useEffect(() => {
    if (info.ollama.ok) api.models().then(setModels).catch(() => setModels([]));
    api.capabilities().then((c) => setCanPick(c.folder_picker)).catch(() => setCanPick(false));
  }, [info.ollama.ok]);

  async function finish(skip = false) {
    setSaving(true);
    setError("");
    try {
      await onDone(skip ? { ...info.settings, setup_done: true }
        : { ...info.settings, model: model || info.settings.model, workspace: workspace.trim(), setup_done: true });
    } catch (e) {
      setError((e as Error).message);
      setSaving(false);
    }
  }

  return (
    <div className="overlay">
      <aside className="drawer" role="dialog" aria-label="Set up OMNI">
        <h2>Set up OMNI<span className="spacer" /><span className="help">Step {step + 1} of {STEPS.length}: {STEPS[step]}</span></h2>
        {step === 0 && (
          <div className="field">
            <p>OMNI is a coding assistant that runs on this PC. Your code stays here unless you turn on a remote model yourself.</p>
            <p>The next steps check your PC, pick a model and choose the project folder OMNI may work in. You can change all of it later in Settings.</p>
          </div>
        )}
        {step === 1 && (
          <div className="field">
            <div><b>System:</b> {hw.os}</div>
            <div><b>Memory:</b> {hw.ram ? `${formatBytes(hw.ram.total_bytes)} (${formatBytes(hw.ram.available_bytes)} free now)` : "unknown"}</div>
            <div><b>GPU:</b> {hw.gpu ? `${hw.gpu.name}, ${formatBytes(hw.gpu.total_bytes)}` : "no NVIDIA GPU found"}</div>
            <div><b>Free disk:</b> {hw.disk ? formatBytes(hw.disk.free_bytes) : "unknown"}</div>
            <div><span className={`dot ${info.ollama.ok ? "ok" : "bad"}`} /> Ollama {info.ollama.ok ? "is running" : "is not running"}</div>
            <div className="help">{info.recommendation}</div>
          </div>
        )}
        {step === 2 && (
          <div className="field">
            <label>Model</label>
            {models.length > 0 ? (
              <select className="input" value={model} onChange={(e) => setModel(e.target.value)}>
                <option value="">Choose a model…</option>
                {models.map((m) => <option key={m.name} value={m.name}>{m.name} ({formatBytes(m.size_bytes)})</option>)}
              </select>
            ) : (
              <div className="help">
                {info.ollama.ok ? "Ollama has no models yet." : "Ollama is not running, so no local models were found."}{" "}
                You can download a model or use another source (LM Studio, llama.cpp and others) in Settings.
              </div>
            )}
            <div className="help">{info.recommendation}</div>
            <button className="btn" onClick={onOpenSettings}>Open model settings</button>
          </div>
        )}
        {step === 3 && (
          <div className="field">
            <p><b>Stays on this PC:</b> your code, chats, task history and the audit log.</p>
            <p><b>Remote models are off.</b> If you turn them on in Settings, the files a task reads are sent to that provider. Keys are read only from environment variables.</p>
            <p><b>Always blocked:</b> files outside the project folder, shells, deleting files, network commands and git push. Edits and commands ask first by default.</p>
          </div>
        )}
        {step === 4 && (
          <div className="field">
            <label>Project folder</label>
            <div className="row">
              <input className="input" value={workspace} onChange={(e) => setWorkspace(e.target.value)} placeholder="Path to your project" />
              {canPick && (
                <button className="btn" onClick={async () => { const f = await api.pickFolder(); if (f) setWorkspace(f); }}>Browse…</button>
              )}
            </div>
            <div className="help">OMNI can read and (with your approval) change files only inside this folder.</div>
          </div>
        )}
        {error && <div className="notice err">{error}</div>}
        <div className="row">
          <button className="btn" onClick={() => finish(true)} disabled={saving}>Skip setup</button>
          <span className="spacer" />
          {step > 0 && <button className="btn" onClick={() => setStep(step - 1)}>Back</button>}
          {step < STEPS.length - 1
            ? <button className="btn primary" onClick={() => setStep(step + 1)}>Next</button>
            : <button className="btn primary" onClick={() => finish()} disabled={saving}>{saving ? "Saving…" : "Finish"}</button>}
        </div>
      </aside>
    </div>
  );
}
