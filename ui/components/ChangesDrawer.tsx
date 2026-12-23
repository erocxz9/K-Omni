"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Diff } from "@/components/Transcript";

/** What a finished task changed in the project folder, compared with how each file was before it. Read-only. */
export function ChangesDrawer({ taskId, onClose }: { taskId: string; onClose: () => void }) {
  const [files, setFiles] = useState<{ path: string; diff: string }[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => { api.changes(taskId).then(setFiles).catch((e) => setError((e as Error).message)); }, [taskId]);

  useEffect(() => {  // Escape closes the dialog
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer wide" role="dialog" aria-label="Changes made by the task">
        <h2>Changes<span className="spacer" /><button className="iconbtn" onClick={onClose} aria-label="Close">✕</button></h2>
        {error && <div className="notice err" role="alert">{error}</div>}
        {!files && !error && <div className="help">Loading…</div>}
        {files?.length === 0 && <div className="help">This task changed no files.</div>}
        {files?.map((f) => (
          <section key={f.path} className="field">
            <b><code>{f.path}</code></b>
            <Diff text={f.diff} />
          </section>
        ))}
      </aside>
    </div>
  );
}
