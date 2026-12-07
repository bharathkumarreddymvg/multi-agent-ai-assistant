import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { MemoryItem, ProviderHealth, UserSettings } from "../types";

export default function Settings() {
  const [s, setS] = useState<UserSettings | null>(null); const [prov, setProv] = useState<any>(null);
  const [mem, setMem] = useState<MemoryItem[]>([]); const [note, setNote] = useState(""); const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  const loadMem = () => api("/memory").then(setMem).catch(() => setMem([]));
  useEffect(() => { api("/settings").then(setS).catch((e) => setErr(e.message)); api("/settings/providers").then(setProv).catch(() => {}); loadMem(); }, []);
  if (!s) return <p className="p-6">{err || "Loading…"}</p>;
  const llm: ProviderHealth[] = prov ? Object.values(prov.llm) : [];
  const available = llm.filter((p) => p.configured && p.reachable);
  const models = (name?: string | null) => available.find((p) => p.provider === name)?.models ?? [];
  const set = (k: keyof UserSettings, v: any) => setS({ ...s, [k]: v });
  async function save() { setErr(""); setMsg(""); try { await api("/settings", { method: "PUT", body: JSON.stringify(s) }); setMsg("Saved"); } catch (e: any) { setErr(e.message); } }
  async function addMem() { try { await api("/memory", { method: "POST", body: JSON.stringify({ content: note }) }); setNote(""); loadMem(); } catch (e: any) { setErr(e.message); } }
  return (
    <div className="p-6 max-w-3xl mx-auto space-y-6">
      <h2 className="text-xl font-semibold">Settings</h2>
      <section className="bg-white border rounded p-4 space-y-3"><h3 className="font-medium">Privacy</h3>
        <label className="flex gap-2 items-start text-sm"><input type="checkbox" checked={s.allow_cloud_llm} onChange={(e) => set("allow_cloud_llm", e.target.checked)} />
          <span>Allow cloud processing (Gemini). Your messages and document text may be sent to Google when a cloud model is selected. Off by default.</span></label>
        <label className="flex gap-2 items-start text-sm"><input type="checkbox" checked={s.allow_memory} onChange={(e) => set("allow_memory", e.target.checked)} />
          <span>Allow memory. Only items you add below are remembered.</span></label></section>
      <section className="bg-white border rounded p-4 space-y-3"><h3 className="font-medium">Model provider</h3>
        <ul className="text-sm space-y-1">{llm.map((p) => <li key={p.provider}><strong>{p.provider}</strong>: {!p.configured ? "not configured" : p.reachable ? "connected" : `unreachable${p.detail ? ` (${p.detail})` : ""}`}</li>)}</ul>
        <label className="block text-sm">LLM provider
          <select className="block border rounded px-2 py-1 mt-1" value={s.llm_provider ?? ""} onChange={(e) => { set("llm_provider", e.target.value || null); set("llm_model", null); }}>
            <option value="">Server default</option>{available.map((p) => <option key={p.provider} value={p.provider}>{p.provider}</option>)}</select></label>
        {s.llm_provider && <label className="block text-sm">LLM model
          <select className="block border rounded px-2 py-1 mt-1" value={s.llm_model ?? ""} onChange={(e) => set("llm_model", e.target.value || null)}>
            <option value="">Provider default</option>{models(s.llm_provider).map((m) => <option key={m}>{m}</option>)}</select></label>}
        <div className="text-sm text-slate-600">Embeddings: {prov?.active_embedding_space ? `${prov.active_embedding_space.provider} / ${prov.active_embedding_space.model} (${prov.active_embedding_space.dimensions}d, v${prov.active_embedding_space.version})` : "no space yet (created on first upload)"}.
          Changing the embedding model requires an admin re-embedding migration.</div></section>
      <div className="flex items-center gap-3"><button className="bg-indigo-600 text-white rounded px-4 py-2" onClick={save}>Save settings</button>
        {msg && <span className="text-green-700 text-sm" role="status">{msg}</span>}{err && <span className="text-red-600 text-sm" role="alert">{err}</span>}</div>
      <section className="bg-white border rounded p-4 space-y-3"><h3 className="font-medium">Memory</h3>
        <div className="flex gap-2"><input className="flex-1 border rounded px-2 py-1" placeholder="e.g. I am vegetarian" aria-label="New memory" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="border rounded px-3" disabled={!note.trim()} onClick={addMem}>Add</button></div>
        {mem.length === 0 ? <p className="text-sm text-slate-500">Nothing remembered.</p> : <ul className="text-sm divide-y">{mem.map((m) => (
          <li key={m.id} className="py-1 flex justify-between"><span>{m.content}</span><button className="text-red-600" onClick={async () => { await api(`/memory/${m.id}`, { method: "DELETE" }); loadMem(); }}>Forget</button></li>))}</ul>}</section>
    </div>
  );
}
