"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type Diagnostics } from "@/lib/api";

/** Health checks on one screen (v0.6). The restore button appears only after a failed history upgrade. */
export function DiagnosticsDrawer({ onClose }: { onClose: () => void }) {
  const [diag, setDiag] = useState<Diagnostics | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");

  const load = useCallback(async () => {
    setError("");
    try { setDiag(await api.diagnostics()); } catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  useEffect(() => {  // Escape closes the dialog
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function restore() {
    if (!window.confirm("Restore the copy of your history saved before the failed upgrade? The current file is kept.")) return;
    try { setNote((await api.restoreBackup()).previous_file_kept_as); await load(); }
    catch (e) { setError((e as Error).message); }
  }

  function copyReport() {
    if (!diag) return;
    const text = [`OMNI diagnostics: ${diag.system.os}, Python ${diag.system.python}, ${diag.system.packaged ? "packaged app" : "from source"}`,
      ...diag.checks.map((c) => `${c.status.toUpperCase()} ${c.name}: ${c.detail}`)].join("\n");
    navigator.clipboard?.writeText(text).then(() => setNote("Report copied (it contains no keys or file contents)"));
  }

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer" role="dialog" aria-label="Diagnostics">
        <h2>Diagnostics<span className="spacer" /><button className="iconbtn" onClick={onClose} aria-label="Close">✕</button></h2>
        {error && <div className="notice err">{error}</div>}
        {note && <div className="notice">{note}</div>}
        {!diag ? <div className="help">Checking…</div> : (
          <>
            {diag.checks.map((c) => (
              <div key={c.name} className="field">
                <div><span className={`dot ${c.status === "ok" ? "ok" : c.status === "warn" ? "waiting" : "bad"}`} /> <b>{c.name}</b>: {c.detail}</div>
                {c.can_restore && <button className="btn" onClick={restore}>Restore history from backup</button>}
              </div>
            ))}
            <div className="help">{diag.system.os} · Python {diag.system.python} · {diag.system.packaged ? "packaged app" : "running from source"}</div>
          </>
        )}
        <div className="row">
          <span className="spacer" />
          <button className="btn" onClick={copyReport} disabled={!diag}>Copy report</button>
          <button className="btn" onClick={load}>Check again</button>
        </div>
      </aside>
    </div>
  );
}
