"use client";

import type { AccessAction, AgentEvent, SessionSummary, TaskAccess } from "@/lib/api";

const ACTION: Record<AccessAction, string> = { allow: "allowed", ask: "asks you first", deny: "blocked" };
const MODE_LABEL: Record<string, string> = { ask: "Ask before changes", auto: "Automatic", readonly: "Read-only" };

/** What this task can access, as captured when it started (OMNI-CHAT-005). Display only. */
function AccessPanel({ access }: { access: TaskAccess | null | undefined }) {
  if (!access) {
    return <details className="line"><summary>What this task can access</summary>
      <div className="help">Not recorded for this task (it was started before this OMNI session).</div></details>;
  }
  const r = access.rules;
  const rows: [string, AccessAction][] = [
    ["Read files in the project folder", r.read_files], ["Change files", r.change_files],
    ["Run the project's tests", r.test_commands], ["Read-only git commands", r.readonly_git],
    ["Other commands", r.other_commands], ["Git commit", r.commit], ["Anything outside the project folder", r.outside_folder],
  ];
  return (
    <details className="line">
      <summary>What this task can access</summary>
      <div className="scope">
        <div><b>Project folder:</b> <code>{access.workspace}</code></div>
        <div><b>Model:</b> {access.provider} · {access.model || "default"}{access.remote ? " (online: sends the task and files off this PC)" : " (on this PC)"}{access.endpoint && <> · <code>{access.endpoint}</code></>}</div>
        <div><b>Approvals:</b> {MODE_LABEL[access.mode] ?? access.mode} · up to {access.max_steps} steps{access.max_minutes ? `, ${access.max_minutes} min` : ""}</div>
        <div><b>Tools:</b> read {access.tools.read.join(", ")}; change {access.tools.write.join(", ")}; run {access.tools.command.join(", ") || "nothing"}</div>
        {rows.map(([label, action]) => <div key={label}>{label}: <b>{ACTION[action] ?? action}</b></div>)}
        <div className="help">Always blocked: {access.always_denied.programs.join(", ")}; git {access.always_denied.git.join(", ")}.
          These are the settings this task started with; changing Settings now does not change them.</div>
      </div>
    </details>
  );
}

export function Diff({ text }: { text: string }) {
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

export function Transcript({ session, events, onAnswer, onUndo, onRerun, onAsk, onReview, onChanges }: {
  session: SessionSummary;
  events: AgentEvent[];
  onAnswer: (a: "yes" | "no" | "always", approvalId: string) => void;
  onUndo: () => void;
  onRerun?: () => void;
  onAsk?: () => void;
  onChanges: () => void;
  onReview?: () => void;   // set while an isolated task still has its own copy
}) {
  const lastApproval = [...events].reverse().find((e) => e.kind === "approval");
  const waitingFor = [...events].reverse().find((e) => e.kind === "info" && e.message.startsWith("waiting for"));
  const pending = session.status === "waiting" && lastApproval &&
    !events.some((e) => e.kind === "approval_result" && e.seq > lastApproval.seq);

  return (
    <div className="thread">
      <div className="user-msg">{session.task}</div>
      <AccessPanel access={session.access} />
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
                {onReview ? <button className="btn primary" onClick={onReview}>Review and merge…</button>
                  : files.length > 0 && !session.folder_gone && (<>
                    <button className="btn" onClick={onChanges}>View changes</button>
                    <button className="btn" onClick={onUndo}>Undo changes</button>
                  </>)}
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
            return e.message.startsWith("undid") ? <div key={e.seq} className="line">↺ {e.message}</div>
              : e.message.startsWith("this task works in its own copy") ? <div key={e.seq} className="line">{e.message}</div> : null;
          default: return null;
        }
      })}
      {session.status === "running" && <div className="line"><span className="dot running" /> working…</div>}
      {session.status === "queued" && (
        <div className="line"><span className="dot queued" /> {waitingFor?.message ?? "starting"}. Stop cancels this one.</div>
      )}
    </div>
  );
}
