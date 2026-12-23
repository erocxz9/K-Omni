"use client";

import { useEffect, useState } from "react";
import { api, type WorktreeReview as Review } from "@/lib/api";
import { Diff } from "@/components/Transcript";

/** An isolated task's changes. Nothing is in the user's folder yet; Merge writes exactly the diff shown here. */
export function WorktreeReview({ taskId, onDone, onClose }: {
  taskId: string;
  onDone: (message: string) => void;
  onClose: () => void;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.worktree(taskId).then(setReview).catch((e) => setError((e as Error).message));
  }, [taskId]);

  useEffect(() => {  // Escape closes the dialog
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  async function act(run: () => Promise<string>) {
    setBusy(true);
    setError("");
    try { onDone(await run()); } catch (e) { setError((e as Error).message); setBusy(false); }
  }

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="drawer wide" role="dialog" aria-label="Review the task's changes">
        <h2>Review changes<span className="spacer" /><button className="iconbtn" onClick={onClose} aria-label="Close">✕</button></h2>
        {!review && !error && <div className="help">Loading…</div>}
        {review && (<>
          <div className="scope">
            <div><b>Your folder:</b> <code>{review.repo}</code> (unchanged so far)</div>
            <div><b>Files:</b> {review.files.length ? review.files.map((f) => <code key={f}>{f} </code>) : "the task changed nothing"}</div>
          </div>
          {review.flagged.length > 0 && (
            <div className="notice warn">Look closely: git, GitHub or your editor act on {review.flagged.join(", ")}.</div>
          )}
          {review.files.length > 0 && <Diff text={review.diff} />}
        </>)}
        {error && <div className="notice err" role="alert">{error}</div>}
        <div className="row">
          <button className="btn danger" disabled={busy} onClick={() => {
            if (window.confirm("Delete this task's own copy? Its changes are lost.")) act(async () => { await api.discardWorktree(taskId); return "The task's copy was deleted"; });
          }}>Discard</button>
          <span className="spacer" />
          <button className="btn" onClick={onClose}>Close</button>
          <button className="btn primary" disabled={busy || !review?.files.length}
            onClick={() => act(async () => `Merged ${(await api.mergeWorktree(taskId, review!.review)).merged.length} file(s) into your folder`)}>
            Merge into my folder
          </button>
        </div>
      </aside>
    </div>
  );
}
