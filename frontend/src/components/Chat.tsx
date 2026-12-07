import { useEffect, useRef, useState } from "react";
import { api, streamChat } from "../services/api";
import type { AgentRef, ChatMessage, Conversation } from "../types";

interface Attachment { key: string; name: string; id?: string; status: string; error?: string }

export default function Chat() {
  const [convs, setConvs] = useState<Conversation[]>([]);
  const [active, setActive] = useState<string | undefined>();
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState(""); const [busy, setBusy] = useState(false);
  const [activity, setActivity] = useState<string>(""); const [err, setErr] = useState(""); const [q, setQ] = useState("");
  const [atts, setAtts] = useState<Attachment[]>([]);
  const abort = useRef<AbortController | null>(null); const end = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null); const timers = useRef<number[]>([]);

  const loadConvs = async () => setConvs(await api(`/conversations${q ? `?q=${encodeURIComponent(q)}` : ""}`));
  useEffect(() => { loadConvs().catch((e) => setErr(e.message)); }, [q]);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  useEffect(() => () => { timers.current.forEach((t) => window.clearInterval(t)); }, []);

  const inFlight = atts.some((a) => ["uploading", "pending", "processing"].includes(a.status));

  function pollDoc(key: string, id: string) {
    const t = window.setInterval(async () => {
      try {
        const d = await api(`/documents/${id}`);
        setAtts((list) => list.map((a) => (a.key === key ? { ...a, status: d.status, error: d.error || undefined } : a)));
        if (d.status === "ready" || d.status === "failed") window.clearInterval(t);
      } catch { window.clearInterval(t); }
    }, 2000);
    timers.current.push(t);
  }

  async function attach(e: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    e.target.value = "";
    for (const f of files) {
      const key = `${f.name}-${Date.now()}-${Math.random()}`;
      setAtts((list) => [...list, { key, name: f.name, status: "uploading" }]);
      try {
        const fd = new FormData(); fd.append("file", f);
        const d = await api("/documents/upload", { method: "POST", body: fd });
        setAtts((list) => list.map((a) => (a.key === key ? { ...a, id: d.id, status: d.status } : a)));
        if (d.status !== "ready" && d.status !== "failed") pollDoc(key, d.id);
      } catch (x: any) {
        setAtts((list) => list.map((a) => (a.key === key ? { ...a, status: "failed", error: x.message } : a)));
      }
    }
  }

  async function open(id: string) {
    setActive(id); setErr("");
    const d = await api(`/conversations/${id}`);
    setMsgs(d.messages.map((m: any) => ({ id: m.id, role: m.role, content: m.content, citations: m.citations, agents: m.agents_used })));
  }
  async function rename(c: Conversation) {
    const title = prompt("Rename conversation", c.title); if (!title) return;
    await api(`/conversations/${c.id}`, { method: "PATCH", body: JSON.stringify({ title }) }); loadConvs();
  }
  async function remove(c: Conversation) {
    if (!confirm("Delete this conversation?")) return;
    await api(`/conversations/${c.id}`, { method: "DELETE" });
    if (active === c.id) { setActive(undefined); setMsgs([]); } loadConvs();
  }
  async function send() {
    const text = input.trim(); if (!text || busy || inFlight) return;
    setInput(""); setErr(""); setBusy(true); setActivity("Routing…");
    setAtts([]);
    setMsgs((m) => [...m, { role: "user", content: text }, { role: "assistant", content: "", streaming: true }]);
    abort.current = new AbortController();
    const patchLast = (f: (m: ChatMessage) => ChatMessage) => setMsgs((ms) => ms.map((m, i) => (i === ms.length - 1 ? f(m) : m)));
    try {
      await streamChat(text, active, {
        onRoute: (a: AgentRef[], mode) => setActivity(a.length ? `Agents: ${a.map((x) => x.name).join(", ")} (${mode})` : "Answering directly"),
        onAgent: (id, s) => setActivity((p) => `${p} · ${id}: ${s}`),
        onToken: (t) => patchLast((m) => ({ ...m, content: m.content + t })),
        onFinal: (d) => { patchLast((m) => ({ ...m, id: d.message_id, content: d.answer, citations: d.citations, agents: d.agents, gaps: d.gaps, streaming: false })); setActive(d.conversation_id); loadConvs(); },
        onError: (m) => setErr(m),
      }, abort.current.signal);
    } catch (e: any) { if (e.name !== "AbortError") setErr(e.message); patchLast((m) => ({ ...m, streaming: false, content: m.content || "(no response)" })); }
    finally { setBusy(false); setActivity(""); }
  }
  async function rate(m: ChatMessage, rating: number) { if (m.id) await api("/feedback", { method: "POST", body: JSON.stringify({ message_id: m.id, rating }) }); }

  return (
    <div className="flex h-full">
      <aside className="w-64 border-r bg-white p-3 flex flex-col gap-2 hidden md:flex" aria-label="Conversations">
        <button className="bg-indigo-600 text-white rounded py-2" onClick={() => { setActive(undefined); setMsgs([]); }}>+ New chat</button>
        <input className="border rounded px-2 py-1 text-sm" placeholder="Search…" aria-label="Search conversations" value={q} onChange={(e) => setQ(e.target.value)} />
        <ul className="overflow-auto flex-1 space-y-1">
          {convs.length === 0 && <li className="text-sm text-slate-500 p-2">No conversations yet.</li>}
          {convs.map((c) => (
            <li key={c.id} className={`group flex items-center rounded px-2 py-1 ${active === c.id ? "bg-indigo-50" : "hover:bg-slate-100"}`}>
              <button className="flex-1 text-left text-sm truncate" onClick={() => open(c.id)}>{c.title}</button>
              <button aria-label="Rename" className="text-xs px-1" onClick={() => rename(c)}>✎</button>
              <button aria-label="Delete" className="text-xs px-1 text-red-600" onClick={() => remove(c)}>✕</button>
            </li>))}
        </ul>
      </aside>
      <section className="flex-1 flex flex-col min-w-0">
        <div className="flex-1 overflow-auto p-4 space-y-4" aria-live="polite">
          {msgs.length === 0 && <p className="text-slate-500 text-center mt-20">Ask anything — or press + to attach a document.</p>}
          {msgs.map((m, i) => (
            <div key={i} className={`max-w-3xl ${m.role === "user" ? "ml-auto" : ""}`}>
              <div className={`rounded-lg px-4 py-2 whitespace-pre-wrap ${m.role === "user" ? "bg-indigo-600 text-white" : "bg-white border"}`}>
                {m.content || (m.streaming ? "…" : "")}
              </div>
              {m.role === "assistant" && !m.streaming && (
                <div className="mt-1 text-xs text-slate-500 space-y-1">
                  {!!m.agents?.length && <div>Answered by: {m.agents.map((a) => a.name).join(", ")}</div>}
                  {!!m.gaps?.length && <details><summary>Notes ({m.gaps.length})</summary><ul className="list-disc ml-5">{m.gaps.map((g, k) => <li key={k}>{g}</li>)}</ul></details>}
                  {!!m.citations?.length && <details><summary>{m.citations[0].consulted_only ? "Sources consulted" : "Citations"} ({m.citations.length})</summary>
                    <ul className="ml-4 space-y-1">{m.citations.map((c, k) => <li key={k}>[{c.index ?? k + 1}] {c.url ? <a className="underline text-indigo-600" href={c.url} target="_blank" rel="noopener noreferrer">{c.filename}</a> : c.filename}{c.page ? ` p.${c.page}` : ""}{c.published ? ` (${c.published})` : ""} — <em>{c.snippet}</em></li>)}</ul></details>}
                  {m.id && <div><button aria-label="Helpful" onClick={() => rate(m, 1)}>👍</button> <button aria-label="Not helpful" onClick={() => rate(m, -1)}>👎</button></div>}
                </div>)}
            </div>))}
          <div ref={end} />
        </div>
        {activity && <div className="px-4 text-xs text-slate-500" role="status">{activity}</div>}
        {err && <div role="alert" className="mx-4 mb-1 text-sm text-red-600">{err}</div>}

        <form className="p-3 bg-white border-t" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <div className="max-w-3xl mx-auto border rounded-2xl px-3 py-2 bg-slate-50 focus-within:ring-2 focus-within:ring-indigo-300">
            {atts.length > 0 && (
              <ul className="flex flex-wrap gap-2 mb-2" aria-label="Attached documents">
                {atts.map((a) => (
                  <li key={a.key} className="flex items-center gap-2 bg-white border rounded-lg px-2 py-1 text-xs">
                    <span className="truncate max-w-[180px]">📄 {a.name}</span>
                    <span className={a.status === "ready" ? "text-green-700" : a.status === "failed" ? "text-red-600" : "text-amber-600"}>
                      {a.status === "ready" ? "ready" : a.status === "failed" ? `failed${a.error ? `: ${a.error}` : ""}` : "processing…"}
                    </span>
                    <button type="button" aria-label={`Remove ${a.name}`} onClick={() => setAtts((l) => l.filter((x) => x.key !== a.key))}>✕</button>
                  </li>))}
              </ul>)}
            <div className="flex items-end gap-2">
              <input ref={fileInput} type="file" className="sr-only" multiple accept=".pdf,.txt,.docx,.md,.markdown" onChange={attach} />
              <button type="button" aria-label="Attach document" title="Attach document (PDF, TXT, DOCX, MD)"
                className="w-9 h-9 rounded-full border bg-white text-xl leading-none hover:bg-slate-100 shrink-0"
                onClick={() => fileInput.current?.click()}>+</button>
              <textarea rows={1} className="flex-1 bg-transparent resize-none outline-none py-2 max-h-40"
                placeholder={inFlight ? "Wait for the document to finish processing…" : "Ask anything"} aria-label="Message" value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} />
              {busy ? <button type="button" className="bg-slate-600 text-white rounded-full px-4 h-9" onClick={() => abort.current?.abort()}>Stop</button>
                    : <button className="bg-indigo-600 text-white rounded-full px-4 h-9 disabled:opacity-50" disabled={!input.trim() || inFlight}>Send</button>}
            </div>
          </div>
        </form>
      </section>
    </div>
  );
}