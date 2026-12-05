"use client";

import { useEffect, useState } from "react";
import type { TaskDraft } from "@/lib/api";

const MODES: Record<string, string> = {
  ask: "Ask first: every edit and command waits for your approval",
  auto: "Auto: allowed actions run without asking; dangerous ones stay blocked",
  readonly: "Read-only: reads files only; changes nothing",
};

/** Explicit promotion of a chat to a task (OMNI-CHAT-004): the user reviews and edits the brief; nothing runs until Start. */
export function PromoteDialog({ draft, onStart, onClose }: {
  draft: TaskDraft;
  onStart: (task: string) => Promise<void>;
  onClose: () => void;
}) {
  const [task, setTask] = useState(draft.task);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState("");

  async function start() {
    setStarting(true);
    setError("");
    try {
      await onStart(task.trim());
    } catch (e) {
      setError((e as Error).message);
      setStarting(false);
    }
  }

  useEffect(() => {  // Escape closes the dialog
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-label="Turn chat into task">
        <h2>Review task<span className="spacer" /><button className="iconbtn" onClick={onClose} aria-label="Close">✕</button></h2>
        <div className="field">
          <label>Task</label>
          <textarea className="input" rows={10} value={task} onChange={(e) => setTask(e.target.value)} />
          <div className="help">Edit this so it says exactly what you want done. The chat notes are for reference.</div>
        </div>
        <div className="field">
          <label>What the task can access</label>
          <div className="scope">
            <div><b>Project folder:</b> {draft.workspace ? <code>{draft.workspace}</code> : <span className="warnline">not set — choose one in Settings</span>}</div>
            <div><b>Approvals:</b> {MODES[draft.mode] ?? draft.mode}</div>
            <div><b>Model:</b> {draft.provider !== "ollama" ? `${draft.provider} · ` : ""}{draft.model || "not set"}</div>
            <div className="help">Files outside the folder, shells, deleting files, the network and git push are always blocked.</div>
          </div>
        </div>
        {error && <div className="notice err">{error}</div>}
        <div className="row">
          <span className="spacer" />
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary" onClick={start} disabled={starting || !task.trim() || !draft.workspace}>
            {starting ? "Starting…" : "Start task"}
          </button>
        </div>
      </aside>
    </div>
  );
}
