import { useEffect, useState } from "react";
import { api } from "../services/api";
import type { DocumentInfo } from "../types";

export default function Documents() {
  const [docs, setDocs] = useState<DocumentInfo[]>([]); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  const load = () => api("/documents").then(setDocs).catch((e) => setErr(e.message));
  useEffect(() => { load(); const t = setInterval(load, 4000); return () => clearInterval(t); }, []);
  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0]; if (!f) return; setErr(""); setBusy(true);
    const fd = new FormData(); fd.append("file", f);
    try { await api("/documents/upload", { method: "POST", body: fd }); await load(); } catch (x: any) { setErr(x.message); } finally { setBusy(false); e.target.value = ""; }
  }
  async function del(d: DocumentInfo) { if (confirm(`Delete ${d.filename}?`)) { await api(`/documents/${d.id}`, { method: "DELETE" }); load(); } }
  return (
    <div className="p-6 max-w-3xl mx-auto space-y-4">
      <h2 className="text-xl font-semibold">Documents</h2>
      <p className="text-sm text-slate-600">PDF, TXT, DOCX or Markdown. Files are stored in PostgreSQL and indexed for retrieval.</p>
      <label className="inline-block bg-indigo-600 text-white rounded px-4 py-2 cursor-pointer">{busy ? "Uploading…" : "Upload document"}
        <input type="file" className="sr-only" accept=".pdf,.txt,.docx,.md,.markdown" onChange={upload} disabled={busy} /></label>
      {err && <p role="alert" className="text-red-600 text-sm">{err}</p>}
      {docs.length === 0 ? <p className="text-slate-500">No documents uploaded yet.</p> :
        <ul className="divide-y bg-white rounded border">{docs.map((d) => (
          <li key={d.id} className="p-3 flex items-center gap-3">
            <div className="flex-1 min-w-0"><div className="truncate font-medium">{d.filename} <span className="text-xs text-slate-500">v{d.version}</span></div>
              <div className="text-xs text-slate-500">{(d.size_bytes / 1024).toFixed(1)} KB · {d.status}{d.error ? ` — ${d.error}` : ""}</div></div>
            <button className="text-red-600 text-sm" onClick={() => del(d)}>Delete</button></li>))}</ul>}
    </div>
  );
}
