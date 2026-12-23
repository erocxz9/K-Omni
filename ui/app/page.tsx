"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  api, askForAttention, streamEvents,
  type AgentEvent, type Conversation, type Health, type Mode, type ModelInfo, type SessionSummary, type Settings,
  type SetupInfo, type TaskDraft, type Workflow,
} from "@/lib/api";
import { ChatView } from "@/components/ChatView";
import { PromoteDialog } from "@/components/PromoteDialog";
import { Transcript } from "@/components/Transcript";
import { SettingsDrawer } from "@/components/SettingsDrawer";
import { DiagnosticsDrawer } from "@/components/DiagnosticsDrawer";
import { SetupWizard } from "@/components/SetupWizard";
import { ChangesDrawer } from "@/components/ChangesDrawer";
import { WorktreeReview } from "@/components/WorktreeReview";
import { MetricsBar } from "@/components/MetricsBar";

const ACTIVE = new Set(["queued", "running", "waiting"]);

export default function Home() {
  const [health, setHealth] = useState<Health | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [current, setCurrent] = useState<SessionSummary | null>(null);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [task, setTask] = useState("");
  const [showSettings, setShowSettings] = useState(false);
  const [showDiag, setShowDiag] = useState(false);
  const [setupInfo, setSetupInfo] = useState<SetupInfo | null>(null);
  const [toast, setToast] = useState("");
  const [backendDown, setBackendDown] = useState(false);
  const [noSession, setNoSession] = useState(false);   // page opened without the launcher's code (SEC-02)
  const [view, setView] = useState<"tasks" | "chat">("tasks");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [currentChat, setCurrentChat] = useState<Conversation | null>(null);
  const [chatSearch, setChatSearch] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const archivedRef = useRef(false);   // read by the refresh callbacks without changing their identity
  const [draft, setDraft] = useState<TaskDraft | null>(null);
  const [isolated, setIsolated] = useState(false);
  const [workflow, setWorkflow] = useState("");
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [reviewing, setReviewing] = useState(false);
  const [showChanges, setShowChanges] = useState(false);
  const [taskSearch, setTaskSearch] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const streamAbort = useRef<AbortController | null>(null);
  const starting = useRef(false);      // a second Enter while a task is being started must not start another one
  const wanted = useRef("");           // the task clicked last: a slower answer for an earlier click is dropped

  const flash = (msg: string) => { setToast(msg); setTimeout(() => setToast(""), 3500); };

  const refreshModels = useCallback(async () => {
    try { setModels(await api.models()); } catch { setModels([]); }
  }, []);

  const refreshConversations = useCallback(async (q = "") => {
    try {
      const list = await api.conversations(q, archivedRef.current);
      setConversations(list);
      setCurrentChat((c) => (c ? list.find((x) => x.id === c.id) ?? c : c));
    } catch { /* history unavailable */ }
  }, []);

  async function newChat() {
    try {
      const c = await api.newConversation();
      setCurrentChat(c);
      setView("chat");
      refreshConversations(chatSearch);
    } catch (e) { flash((e as Error).message); }
  }

  async function archiveChat(c: Conversation, archived = true) {
    try {
      await api.archiveConversation(c.id, archived);
      if (currentChat?.id === c.id) setCurrentChat(null);
      refreshConversations(chatSearch);
    } catch (e) { flash((e as Error).message); }
  }

  async function deleteChat(c: Conversation) {
    if (!window.confirm(`Delete the chat "${c.title || "New chat"}" and its messages? This cannot be undone. ` +
      "Tasks started from it are kept.")) return;
    try {
      await api.deleteConversation(c.id);
      if (currentChat?.id === c.id) setCurrentChat(null);
      refreshConversations(chatSearch);
    } catch (e) { flash((e as Error).message); }
  }

  async function archiveTask(s: SessionSummary, archived = true) {
    try {
      await api.archiveTask(s.id, archived);
      if (current?.id === s.id) setCurrent(null);
      refreshSessions();
    } catch (e) { flash((e as Error).message); }
  }

  async function renameTask(s: SessionSummary) {
    const title = window.prompt("Name for this task (leave empty to show the request again):", s.title || s.task);
    if (title === null) return;
    try {
      await api.renameTask(s.id, title.slice(0, 120));
      refreshSessions();
    } catch (e) { flash((e as Error).message); }
  }

  async function deleteTask(s: SessionSummary) {
    if (!window.confirm(`Delete the task "${s.task.slice(0, 80)}" and its transcript? This cannot be undone. ` +
      "Your files are not touched, and the audit log keeps a record of the task.")) return;
    try {
      await api.deleteTask(s.id);
      if (current?.id === s.id) setCurrent(null);
      refreshSessions();
    } catch (e) { flash((e as Error).message); }
  }

  function toggleArchived() {
    archivedRef.current = !archivedRef.current;
    setShowArchived(archivedRef.current);
    refreshSessions();
    refreshConversations(chatSearch);
  }

  async function promote() {
    if (!currentChat) return;
    try { setDraft(await api.promote(currentChat.id)); } catch (e) { flash((e as Error).message); }
  }

  async function startFromDraft(text: string) {
    if (!draft) return;
    const s = await api.start(text, draft.conversation_id);
    setDraft(null);
    setView("tasks");
    wanted.current = s.id;
    setCurrent(s);
    setEvents([]);
    follow(s, []);
    refreshSessions();
  }

  const refreshSessions = useCallback(async () => {
    try { setSessions(await api.sessions(archivedRef.current)); } catch { /* backend down handled by health */ }
  }, []);

  // initial load
  useEffect(() => {
    (async () => {
      // history needs no model: show it at once instead of after the Ollama checks (2 s each when Ollama is off)
      const lists = Promise.all([refreshSessions(), refreshConversations()]);
      try {
        const h = await api.health();
        setHealth(h);
        setSettings(h.settings);
        setBackendDown(false);
        const su = await api.setup().catch(() => null);
        if (su?.needed) setSetupInfo(su);   // first run: the wizard (OMNI-DESK-010)
        else if ((!h.settings.model && h.settings.provider !== "anthropic") || !h.settings.workspace) setShowSettings(true);
      } catch (e) {
        if (/session/i.test((e as Error).message)) setNoSession(true);
        setBackendDown(true);
        return;
      }
      api.workflows().then(setWorkflows).catch(() => {});
      await Promise.all([refreshModels(), lists]);
    })();
  }, [refreshModels, refreshSessions, refreshConversations]);

  // follow the selected session's live events
  const follow = useCallback((s: SessionSummary, from: AgentEvent[]) => {
    streamAbort.current?.abort();
    const ctrl = new AbortController();
    streamAbort.current = ctrl;
    const after = from.length;
    streamEvents(s.id, after, (e) => {
      setEvents((prev) => (prev.some((p) => p.seq === e.seq) ? prev : [...prev, e]));
      setCurrent((c) => {
        if (!c || c.id !== s.id) return c;
        if (e.kind === "approval") return { ...c, status: "waiting" };
        if (e.kind === "approval_result") return { ...c, status: "running" };
        if (e.kind === "end") return { ...c, status: e.data.status as SessionSummary["status"] };
        // the server says "waiting for ..." only when the model or the folder is busy; any other event means it runs
        if (e.kind === "info" && e.message.startsWith("waiting for")) return { ...c, status: "queued" };
        if (c.status === "queued") return { ...c, status: "running" };
        return c;
      });
      if (e.kind === "approval_result" || e.kind === "end")   // "Approve all" changes what the task can do
        api.session(s.id).then((f) => setCurrent((c) => (c && c.id === s.id ? { ...c, access: f.access, kept_copy: f.kept_copy } : c))).catch(() => {});
      if (e.kind === "end") refreshSessions();
      if (e.kind === "approval" || e.kind === "end") askForAttention();
    }, ctrl.signal).catch(() => { /* aborted or backend gone */ });
  }, [refreshSessions]);

  useEffect(() => () => streamAbort.current?.abort(), []);

  // tells the core this window is still open: approvals stay with it, and move to a new window only when it is gone
  useEffect(() => {
    const timer = setInterval(() => { api.keepAlive().catch(() => {}); }, 30_000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [events.length]);

  async function open(id: string) {
    wanted.current = id;
    let s;
    try { s = await api.session(id); } catch (e) { flash((e as Error).message); refreshSessions(); return; }
    if (wanted.current !== id) return;
    setCurrent(s);
    setEvents(s.events);
    if (ACTIVE.has(s.status)) follow(s, s.events);
    else streamAbort.current?.abort();
  }

  function newTask() {
    wanted.current = "";
    streamAbort.current?.abort();
    setCurrent(null);
    setEvents([]);
  }

  async function send() {
    const text = task.trim();
    if (!text || starting.current) return;
    starting.current = true;
    try {
      const s = await api.start(text, "", isolated, workflow);
      wanted.current = s.id;
      setTask("");
      setCurrent(s);
      setEvents([]);
      follow(s, []);
      refreshSessions();
    } catch (e) {
      flash((e as Error).message);
      if (/model|folder/i.test((e as Error).message)) setShowSettings(true);
    } finally { starting.current = false; }
  }

  async function stop() {
    if (!current) return;
    try { await api.stop(current.id); } catch (e) { flash((e as Error).message); }
  }

  async function answer(a: "yes" | "no" | "always", approvalId: string) {
    if (!current) return;
    try { await api.answer(current.id, a, approvalId); } catch (e) {
      if ((e as { status?: number }).status !== 403) { flash((e as Error).message); return; }
      if (!window.confirm("This task was started in another OMNI window. If that window is closed, approve its actions from this one?")) return;
      try { await api.takeOver(current.id); await api.answer(current.id, a, approvalId); } catch (err) { flash((err as Error).message); }
    }
  }

  async function saveSettings(s: Settings) {
    const saved = await api.saveSettings(s);
    setSettings(saved);
  }

  async function quickSet(patch: Partial<Settings>) {
    // from what is stored now: this window's copy may be older than a change made in another window
    try { await saveSettings({ ...(await api.getSettings()), ...patch }); } catch (e) { flash((e as Error).message); }
  }

  async function openSettings() {
    setShowSettings(true);   // at once: the checks below take seconds while Ollama is off
    api.health().then(setHealth).catch(() => { /* keep last */ });
    refreshModels();
  }

  async function changeFolder() {
    try {
      if (!(await api.capabilities()).folder_picker) { await openSettings(); return; }
      const folder = await api.pickFolder(settings?.workspace);
      if (folder) await quickSet({ workspace: folder });
    } catch (e) { flash((e as Error).message); }
  }

  // Ctrl+N new, Ctrl+K search, Ctrl+, settings (Cmd on a Mac keyboard)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || document.querySelector(".overlay")) return;
      const act = { n: view === "chat" ? newChat : newTask, k: () => searchRef.current?.focus(), ",": openSettings }[e.key.toLowerCase()];
      if (act) { e.preventDefault(); if (!e.repeat) act(); }   // held down: once, not a new chat per repeat
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const shownTasks = sessions.filter((s) => `${s.title ?? ""} ${s.task}`.toLowerCase().includes(taskSearch.trim().toLowerCase()));
  const running = current && ACTIVE.has(current.status);
  const folderName = settings?.workspace ? settings.workspace.split(/[\\/]/).filter(Boolean).pop() : "";

  return (
    <div className="app">
      <aside className="side">
        <div className="brand"><b>OMNI</b><span className="spacer" />
          {(settings?.provider ?? "ollama") === "ollama" ? (
            <span className={`dot ${health?.ollama.ok ? "ok" : "bad"}`} title={health?.ollama.ok ? "Ollama connected" : "Ollama not reachable"} />
          ) : (
            <span className="dot" title={`Model source: ${settings?.provider}`} />
          )}
        </div>
        <div className="seg side-tabs" role="tablist">
          <button role="tab" aria-selected={view === "chat"} className={view === "chat" ? "on" : ""} onClick={() => setView("chat")}>Chats</button>
          <button role="tab" aria-selected={view === "tasks"} className={view === "tasks" ? "on" : ""} onClick={() => setView("tasks")}>Tasks</button>
        </div>
        {view === "tasks" ? (
          <>
            <button className="newbtn" onClick={newTask} title="Ctrl+N">+ New task</button>
            <input ref={searchRef} className="input side-search" placeholder="Search tasks (Ctrl+K)" aria-label="Search tasks"
              value={taskSearch} onChange={(e) => setTaskSearch(e.target.value)} />
            <div className="sessions">
              {shownTasks.map((s) => (
                <div key={s.id} className={`sess ${current?.id === s.id ? "active" : ""}`}>
                  <span className={`dot ${s.status}`} />
                  <button className="label linklike" onClick={() => open(s.id)} title={s.task}>{s.title || s.task}</button>
                  {s.kept_copy && <span className="badge" title="This task's own copy was not merged or discarded yet">review</span>}
                  {showArchived ? (
                    <>
                      <button className="iconbtn small" onClick={() => archiveTask(s, false)} title="Restore task" aria-label="Restore task">↺</button>
                      <button className="iconbtn small" onClick={() => deleteTask(s)} title="Delete task" aria-label="Delete task">🗑</button>
                    </>
                  ) : !ACTIVE.has(s.status) && (
                    <>
                      <button className="iconbtn small" onClick={() => renameTask(s)} title="Rename task" aria-label="Rename task">✎</button>
                      <button className="iconbtn small" onClick={() => archiveTask(s)} title="Archive task" aria-label="Archive task">×</button>
                    </>
                  )}
                </div>
              ))}
              {shownTasks.length === 0 && (taskSearch || showArchived) && (
                <div className="hint-small" style={{ padding: "8px 12px" }}>{taskSearch ? "No task matches." : "No archived tasks."}</div>)}
            </div>
            <button className="linkbtn" onClick={toggleArchived}>{showArchived ? "← Back to tasks" : "Archived tasks"}</button>
          </>
        ) : (
          <>
            <button className="newbtn" onClick={newChat} title="Ctrl+N">+ New chat</button>
            <input ref={searchRef} className="input side-search" placeholder="Search chats (Ctrl+K)" aria-label="Search chats" value={chatSearch}
              onChange={(e) => { setChatSearch(e.target.value); refreshConversations(e.target.value); }} />
            <div className="sessions">
              {conversations.map((c) => (
                <div key={c.id} className={`sess ${currentChat?.id === c.id ? "active" : ""}`}>
                  <button className="label linklike" onClick={() => { setCurrentChat(c); setView("chat"); }} title={c.title}>
                    {c.title || "New chat"}
                  </button>
                  {showArchived ? (
                    <>
                      <button className="iconbtn small" onClick={() => archiveChat(c, false)} title="Restore chat" aria-label="Restore chat">↺</button>
                      <button className="iconbtn small" onClick={() => deleteChat(c)} title="Delete chat" aria-label="Delete chat">🗑</button>
                    </>
                  ) : (
                    <button className="iconbtn small" onClick={() => archiveChat(c)} title="Archive chat" aria-label="Archive chat">×</button>
                  )}
                </div>
              ))}
              {conversations.length === 0 && <div className="hint-small" style={{ padding: "8px 12px" }}>{showArchived ? "No archived chats." : "No chats yet."}</div>}
            </div>
            <button className="linkbtn" onClick={toggleArchived}>{showArchived ? "← Back to chats" : "Archived chats"}</button>
          </>
        )}
        <div className="side-foot">
          <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
            {settings?.provider && settings.provider !== "ollama" ? `${settings.provider} · ` : ""}{settings?.model || "no model"}
          </span>
          <span className="spacer" />
          <button className="iconbtn" onClick={() => setShowDiag(true)} aria-label="Diagnostics" title="Diagnostics">🩺</button>
          <button className="iconbtn" onClick={openSettings} aria-label="Settings" title="Settings (Ctrl+,)">⚙</button>
        </div>
      </aside>

      <main className="main">
        <div className="topbar">
          <button className="folderbtn" onClick={changeFolder} disabled={!settings} title="Change the project folder">
            {folderName || "Choose a project folder"} ▾</button>
          {settings?.workspace && <span className="path" title={settings.workspace}>{settings.workspace}</span>}
          <span className="spacer" />
          {current && <span>{current.model}</span>}
        </div>

        {view === "chat" ? (
          currentChat ? (
            <ChatView key={currentChat.id} conversation={currentChat} onChanged={() => refreshConversations(chatSearch)}
              onPromote={promote} onError={flash} />
          ) : (
            <div className="scroll">
              <div className="empty">
                <h1>Chat with OMNI</h1>
                <div className="hint">Ask questions and plan work. Chat cannot see or change your project; turn a chat into
                  a task when you want OMNI to work on files.</div>
                <div style={{ marginTop: 12 }}><button className="btn primary" onClick={newChat}>New chat</button></div>
              </div>
            </div>
          )
        ) : (<>
        <div className="scroll" ref={scrollRef}>
          {backendDown ? (
            <div className="empty">
              {noSession ? (<>
                <h1>This window is not signed in to OMNI</h1>
                <div className="hint">For your safety OMNI only answers the window its launcher opened. Close this
                  page and start OMNI again (the OMNI app, or <code>python scripts/start.py</code>).</div>
              </>) : (<>
                <h1>OMNI backend is not running</h1>
                <div className="hint">Start OMNI with <code>python scripts/start.py</code>.</div>
              </>)}
            </div>
          ) : current ? (
            <Transcript session={current} events={events}
              onAnswer={answer}
              onChanges={() => setShowChanges(true)}
              onReview={current.kept_copy && !running ? () => setReviewing(true) : undefined}
              onRerun={() => { setTask(current.task); flash("Review the request, then press Enter to run it again"); }}
              onAsk={async () => {
                try { const c = await api.askAboutTask(current.id); setCurrentChat(c); setView("chat"); refreshConversations(chatSearch); }
                catch (e) { flash((e as Error).message); }
              }}
              onUndo={async () => {
                try { const r = await api.undo(current.id); flash(`Restored ${r.restored.length} file(s)`); await open(current.id); }
                catch (e) { flash((e as Error).message); }
              }} />
          ) : (
            <div className="empty">
              <h1>What should we build?</h1>
              <div className="hint">OMNI reads your project and proposes edits, using a model on this computer unless you choose another.</div>
              {settings && (!settings.model || !settings.workspace || !health?.ollama.ok) && (
                <div className="setup">
                  <div><span className={`dot ${health?.ollama.ok ? "ok" : "bad"}`} /> Ollama {health?.ollama.ok ? "running" : "not reachable"}</div>
                  <div><span className={`dot ${settings.model ? "ok" : "bad"}`} /> {settings.model ? `Model: ${settings.model}` : "Choose a base model"}</div>
                  <div><span className={`dot ${settings.workspace ? "ok" : "bad"}`} /> {settings.workspace ? "Project folder set" : "Choose a project folder"}</div>
                  <div><button className="btn" onClick={openSettings}>Open settings</button></div>
                </div>
              )}
            </div>
          )}
        </div>

        {current && <MetricsBar events={events} active={!!running} model={current.model} />}
        <div className="composer-wrap">
          <div className="composer">
            <textarea
              placeholder={running ? "The agent is working…" : "Describe a task, e.g. “add input checks to parse() in src/parser.py”"}
              value={task}
              rows={2}
              disabled={!!running || backendDown}
              onChange={(e) => setTask(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }}
            />
            <div className="bar">
              <select className="pill" value={settings?.model ?? ""} disabled={!settings || (settings.provider ?? "ollama") !== "ollama"}
                onChange={(e) => quickSet({ model: e.target.value })} title="Base model">
                {!settings?.model && <option value="">Choose model…</option>}
                {settings?.model && !models.some((m) => m.name === settings.model) && <option value={settings.model}>{settings.model}</option>}
                {models.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}
              </select>
              <select className="pill" value={settings?.mode ?? "ask"} disabled={!settings}
                onChange={(e) => quickSet({ mode: e.target.value as Mode })} title="Approvals">
                <option value="ask">Ask first</option>
                <option value="auto">Auto</option>
                <option value="readonly">Read-only</option>
              </select>
              <select className="pill" value={workflow} onChange={(e) => setWorkflow(e.target.value)} title="Workflow">
                <option value="">No workflow</option>
                {workflows.map((w) => <option key={w.id} value={w.id} title={w.use_when}>{w.name}</option>)}
              </select>
              <label className="pill" title="The task works in its own copy of your last commit. Your folder changes only when you merge.">
                <input type="checkbox" checked={isolated} onChange={(e) => setIsolated(e.target.checked)} /> Own copy
              </label>
              <span className="spacer" />
              {running ? (
                <button className="send stop" onClick={stop} title="Stop" aria-label="Stop">■</button>
              ) : (
                <button className="send" onClick={send} disabled={!task.trim() || backendDown} title="Send" aria-label="Send">↑</button>
              )}
            </div>
          </div>
        </div>
        </>)}
      </main>

      {setupInfo && !showSettings && (
        <SetupWizard info={setupInfo}
          onDone={async (s) => { await saveSettings(s); setSetupInfo(null); }}
          onOpenSettings={openSettings} />
      )}
      {showDiag && <DiagnosticsDrawer onClose={() => setShowDiag(false)} />}
      {showSettings && settings && (
        <SettingsDrawer settings={settings} models={models} health={health}
          onSave={saveSettings} onClose={() => setShowSettings(false)} onModelsChanged={refreshModels} />
      )}
      {draft && <PromoteDialog draft={draft} onStart={startFromDraft} onClose={() => setDraft(null)} />}
      {showChanges && current && <ChangesDrawer taskId={current.id} onClose={() => setShowChanges(false)} />}
      {reviewing && current && (
        <WorktreeReview taskId={current.id} onClose={() => setReviewing(false)}
          onDone={async (message) => { setReviewing(false); flash(message); await open(current.id); refreshSessions(); }} />
      )}
      {toast && <div className="toast">{toast}</div>}
    </div>
  );
}
