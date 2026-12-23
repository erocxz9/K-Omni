"use client";

import { useEffect, useRef, useState } from "react";
import { api, type ChatMessage, type Conversation } from "@/lib/api";

/** Chat (OMNI-CHAT-001): questions and planning. No tools, no project access, nothing runs. */
export function ChatView({ conversation, onChanged, onPromote, onError }: {
  conversation: Conversation;
  onChanged: () => void;
  onPromote: () => void;
  onError: (msg: string) => void;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [tasks, setTasks] = useState<{ id: string; task: string; status: string }[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [title, setTitle] = useState(conversation.title);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setTitle(conversation.title);
    api.conversation(conversation.id).then((c) => { setMessages(c.messages); setTasks(c.tasks); })
      .catch((e) => onError((e as Error).message));
  }, [conversation.id, conversation.title, conversation.updated]);   // not onError: it is new on every render, and each one would load the chat again

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages.length, busy]);

  async function send() {
    const t = text.trim();
    if (!t || busy) return;
    setBusy(true);
    setText("");
    setMessages((m) => [...m, { seq: m.length, role: "user", content: t, time: Date.now() / 1000 }]);
    try {
      const r = await api.sendMessage(conversation.id, t);
      setMessages((m) => [...m, { seq: m.length, role: "assistant", content: r.reply.content, time: Date.now() / 1000 }]);
      onChanged();
    } catch (e) {
      onError((e as Error).message);
      setText(t);
      setMessages((m) => m.slice(0, -1));
    } finally {
      setBusy(false);
    }
  }

  async function rename() {
    const t = title.trim();
    if (!t || t === conversation.title) return;
    try { await api.renameConversation(conversation.id, t); onChanged(); } catch (e) { onError((e as Error).message); }
  }

  return (
    <>
      <div className="chat-head">
        <input className="chat-title" value={title} onChange={(e) => setTitle(e.target.value)} onBlur={rename}
          onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} aria-label="Chat title"
          placeholder="New chat" />
        <span className="badge" title="Chat cannot read your files, run commands or change anything">No project access</span>
        <span className="spacer" />
        <button className="btn" onClick={onPromote} disabled={!messages.some((m) => m.role === "user")}>Turn into task</button>
      </div>
      <div className="scroll" ref={scrollRef}>
        {messages.length === 0 ? (
          <div className="empty">
            <h1>Ask anything</h1>
            <div className="hint">Chat is for questions, explanations and planning. It cannot see or change your project.
              When you want OMNI to work on files, use <b>Turn into task</b>.</div>
          </div>
        ) : (
          <div className="thread">
            {messages.map((m) => (
              m.role === "task_context" ? (
                <details key={m.seq} className="line"><summary>Task record this chat is about (read-only)</summary><pre>{m.content}</pre></details>
              ) : (
                <div key={m.seq} className={m.role === "user" ? "user-msg" : "assistant"}>{m.content}</div>
              )
            ))}
            {busy && <div className="line"><span className="dot running" /> thinking…</div>}
            {tasks.length > 0 && (
              <div className="line">Tasks from this chat: {tasks.map((t) => <code key={t.id}>{t.task.slice(0, 40)} ({t.status})</code>)}</div>
            )}
          </div>
        )}
      </div>
      <div className="composer-wrap">
        <div className="composer">
          <textarea placeholder="Ask a question…" value={text} rows={2} disabled={busy}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
          <div className="bar">
            <span className="hint-small">Chat · no tools</span>
            <span className="spacer" />
            <button className="send" onClick={send} disabled={!text.trim() || busy} aria-label="Send">↑</button>
          </div>
        </div>
      </div>
    </>
  );
}
