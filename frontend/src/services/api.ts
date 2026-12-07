import type { Citation, AgentRef } from "../types";

const BASE = "/api/v1";
let access = localStorage.getItem("access") || "";
let refresh = localStorage.getItem("refresh") || "";
export const isLoggedIn = () => !!access;

function setTokens(a: string, r: string) {
  access = a; refresh = r;
  localStorage.setItem("access", a); localStorage.setItem("refresh", r);
}
export function clearTokens() { access = ""; refresh = ""; localStorage.removeItem("access"); localStorage.removeItem("refresh"); }

export class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }

async function tryRefresh(): Promise<boolean> {
  if (!refresh) return false;
  const r = await fetch(`${BASE}/auth/refresh`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh_token: refresh }) });
  if (!r.ok) return false;
  const d = await r.json(); setTokens(d.access_token, d.refresh_token); return true;
}

export async function api<T = any>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as any) };
  if (!(init.body instanceof FormData) && init.body) headers["Content-Type"] = "application/json";
  if (access) headers["Authorization"] = `Bearer ${access}`;
  const r = await fetch(BASE + path, { ...init, headers });
  if (r.status === 401 && retry && (await tryRefresh())) return api<T>(path, init, false);
  if (r.status === 204) return undefined as T;
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { /* non-json */ }
  if (!r.ok) throw new ApiError(r.status, data?.error?.message || data?.detail || `Request failed (${r.status})`);
  return data as T;
}

export async function login(email: string, password: string, register: boolean) {
  const d = await api(register ? "/auth/register" : "/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }, false);
  setTokens(d.access_token, d.refresh_token);
}
export async function logout() {
  try { await api("/auth/logout", { method: "POST", body: JSON.stringify({ refresh_token: refresh }) }, false); } catch { /* ignore */ }
  clearTokens();
}

export interface StreamHandlers {
  onRoute?: (agents: AgentRef[], mode: string) => void;
  onAgent?: (id: string, status: "start" | "done" | "failed") => void;
  onToken?: (t: string) => void;
  onFinal?: (d: { conversation_id: string; message_id: string; answer: string; citations: Citation[]; agents: AgentRef[]; gaps: string[] }) => void;
  onError?: (m: string) => void;
}

/** POST + SSE over fetch so the Authorization header can be sent. */
export async function streamChat(message: string, conversationId: string | undefined, h: StreamHandlers, signal?: AbortSignal) {
  const r = await fetch(`${BASE}/chat`, {
    method: "POST", signal,
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${access}` },
    body: JSON.stringify({ message, conversation_id: conversationId ?? null, stream: true }),
  });
  if (!r.ok || !r.body) {
    let m = `Request failed (${r.status})`;
    try { m = (await r.json())?.error?.message || m; } catch { /* ignore */ }
    throw new ApiError(r.status, m);
  }
  const reader = r.body.getReader(); const dec = new TextDecoder(); let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i); buf = buf.slice(i + 2);
      let ev = "message", data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) ev = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      if (!data) continue;
      const d = JSON.parse(data);
      if (ev === "route") h.onRoute?.(d.agents, d.mode);
      else if (ev === "agent_start") h.onAgent?.(d.id, "start");
      else if (ev === "agent_done") h.onAgent?.(d.id, d.ok ? "done" : "failed");
      else if (ev === "token") h.onToken?.(d.text);
      else if (ev === "final") h.onFinal?.(d);
      else if (ev === "error") h.onError?.(d.message);
    }
  }
}
