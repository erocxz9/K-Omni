"use client";

import type { AgentEvent, SessionSummary } from "@/lib/api";

function Diff({ text }: { text: string }) {
  return (
    <div className="diff">
      {text.split("\n").map((l, i) => {
        const cls = l.startsWith("+++") || l.startsWith("---") ? "" : l.startsWith("+") ? "add"
          : l.startsWith("-") ? "del" : l.startsWith("@@") ? "hunk" : "";
        return <div key={i} className={cls}>{l || " "}</div>;
      })}
    </div>
  );
}

function shortArgs(args: unknown): string {
  if (!args || typeof args !== "object") return "";
  const a = args as Record<string, unknown>;
  const key = a.path ?? a.command ?? a.pattern ?? a.message;
  return typeof key === "string" ? key : JSON.stringify(a);
}

interface Item { call: AgentEvent; result?: AgentEvent }

/** Pair each tool_call with the tool_result that follows it, keep other events as-is. */
function group(events: AgentEvent[]): (AgentEvent | Item)[] {
  const out: (AgentEvent | Item)[] = [];
  for (const e of events) {
    if (e.kind === "tool_call") out.push({ call: e });
    else if (e.kind === "tool_result") {
      const last = [...out].reverse().find((x) => "call" in x && !x.result) as Item | undefined;
      if (last) last.result = e; else out.push(e);
    } else out.push(e);
  }
  return out;
}

export function Transcript({ session, events, onAnswer, onUndo, onRerun, onAsk }: {
  session: SessionSummary;
  events: AgentEvent[];
  onAnswer: (a: "yes" | "no" | "always", approvalId: string) => void;
  onUndo: () => void;
  onRerun?: () => void;
  onAsk?: () => void;
}) {
  const lastApproval = [...events].reverse().find((e) => e.kind === "approval");
  const pending = session.status === "waiting" && lastApproval &&
    !events.some((e) => e.kind === "approval_result" && e.seq > lastApproval.seq);

  return (
    <div className="thread">
      <div className="user-msg">{session.task}</div>
      {group(events).map((item) => {
        if ("call" in item) {
          const { call, result } = item;
          const ok = result?.data.ok !== false;
          return (
            <details key={call.seq} className="tool">
              <summary>
                <span className={`dot ${result ? (ok ? "ok" : "bad") : "running"}`} />
                <b>{String(call.data.tool ?? "")}</b>
                <span className="args">{shortArgs(call.data.args)}</span>
              </summary>
              {result && <pre>{result.message}</pre>}
            </details>
          );
        }
        const e = item;
        switch (e.kind) {
          case "assistant": return <div key={e.seq} className="assistant">{e.message}</div>;
          case "final": return <div key={e.seq} className="final">{e.message}</div>;
          case "warn": return <div key={e.seq} className="line warn">! {e.message}</div>;
          case "error": return <div key={e.seq} className="line error">✕ {e.message}</div>;
          case "approval": {
            const isPending = pending && e.seq === lastApproval!.seq;
            const preview = String(e.data.preview ?? "");
            return (
              <div key={e.seq} className="approval">
                <header>
                  <span className="dot waiting" />
                  <span>{isPending ? "Approve" : "Requested"} <b>{String(e.data.tool)}</b></span>
                  <span className="spacer" />
                  <span style={{ color: "var(--muted)", fontFamily: "var(--mono)", fontSize: 12 }}>
                    {shortArgs(e.data.args)}
                  </span>
                </header>
                {preview && <Diff text={preview} />}
                {isPending && (
                  <div className="actions">
                    <button className="btn primary" onClick={() => onAnswer("yes", String(e.data.approval_id ?? ""))}>Approve</button>
                    <button className="btn" onClick={() => onAnswer("always", String(e.data.approval_id ?? ""))}>Approve all for this task</button>
                    <span className="spacer" />
                    <button className="btn danger" onClick={() => onAnswer("no", String(e.data.approval_id ?? ""))}>Deny</button>
                  </div>
                )}
              </div>
            );
          }
          case "approval_result":
            return (
              <div key={e.seq} className="line" style={{ color: e.data.approved ? "var(--ok)" : "var(--err)" }}>
                {e.data.approved ? "✓ approved" : "✕ denied"}{e.message === "always" ? " (auto-approve on)" : ""}
              </div>
            );
          case "end": {
            const files = (e.data.changed_files as string[] | undefined) ?? [];
            return (
              <div key={e.seq} className="summary-card">
                <span className={`dot ${e.data.status === "done" ? "done" : e.data.status === "interrupted" ? "waiting" : "error"}`} />
                <span>{e.data.status === "done" ? "Finished" : e.data.status === "interrupted" ? "Interrupted"
                  : `Ended: ${String(e.data.status)}`}</span>
                {e.data.steps !== undefined && <span>· {String(e.data.steps)} steps</span>}
                {files.length > 0 && <span>· changed {files.map((f) => <code key={f}>{f}</code>)}</span>}
                <span className="spacer" />
                {files.length > 0 && <button className="btn" onClick={onUndo}>Undo changes</button>}
                {e.data.status === "interrupted" && onRerun && (
                  <button className="btn" onClick={onRerun} title="Starts a new task with the same request; nothing from the interrupted run is replayed">
                    Run again
                  </button>
                )}
                {onAsk && (
                  <button className="btn" onClick={onAsk} title="Opens a chat about this task. The chat cannot read files or run anything">
                    Ask about this task
                  </button>
                )}
                {e.data.status !== "done" && <span style={{ width: "100%" }}>{e.message}</span>}
              </div>
            );
          }
          case "info":
            return e.message.startsWith("undid") ? <div key={e.seq} className="line">↺ {e.message}</div> : null;
          default: return null;
        }
      })}
      {session.status === "running" && <div className="line"><span className="dot running" /> working…</div>}
      {session.status === "queued" && (
        <div className="line"><span className="dot queued" /> waiting for the model: another task is using it. Stop cancels this one.</div>
      )}
    </div>
  );
}
