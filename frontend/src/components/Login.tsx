import { useState } from "react";
import { login } from "../services/api";

export default function Login({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [register, setRegister] = useState(false); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setErr(""); setBusy(true);
    try { await login(email, password, register); onDone(); } catch (x: any) { setErr(x.message); } finally { setBusy(false); }
  }
  return (
    <main className="min-h-screen grid place-items-center p-4">
      <form onSubmit={submit} className="w-full max-w-sm bg-white rounded-xl shadow p-6 space-y-4" aria-labelledby="t">
        <h1 id="t" className="text-2xl font-semibold">Multi-Agent AI Assistant</h1>
        <label className="block text-sm">Email
          <input className="mt-1 w-full border rounded px-3 py-2" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label className="block text-sm">Password {register && <span className="text-slate-500">(min 10 characters)</span>}
          <input className="mt-1 w-full border rounded px-3 py-2" type="password" required minLength={register ? 10 : 1} value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {err && <p role="alert" className="text-sm text-red-600">{err}</p>}
        <button disabled={busy} className="w-full bg-indigo-600 text-white rounded py-2 disabled:opacity-50">{busy ? "Please wait…" : register ? "Create account" : "Sign in"}</button>
        <button type="button" onClick={() => setRegister(!register)} className="text-sm text-indigo-600 underline">{register ? "Have an account? Sign in" : "New here? Create an account"}</button>
      </form>
    </main>
  );
}
