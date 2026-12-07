import { useState } from "react";
import Chat from "./components/Chat";
import Login from "./components/Login";
import Settings from "./components/Settings";
import { isLoggedIn, logout } from "./services/api";

type Tab = "chat" | "settings";

export default function App() {
  const [authed, setAuthed] = useState(isLoggedIn());
  const [tab, setTab] = useState<Tab>("chat");
  if (!authed) return <Login onDone={() => setAuthed(true)} />;
  return (
    <div className="h-screen flex flex-col">
      <header className="flex items-center gap-4 px-4 py-2 bg-white border-b">
        <strong>Multi-Agent AI Assistant</strong>
        <nav className="flex gap-2 flex-1" aria-label="Main">
          {(["chat", "settings"] as Tab[]).map((t) => (
            <button key={t} onClick={() => setTab(t)} aria-current={tab === t} className={`px-3 py-1 rounded capitalize ${tab === t ? "bg-indigo-100 text-indigo-700" : "hover:bg-slate-100"}`}>{t}</button>))}
        </nav>
        <button className="text-sm text-slate-600" onClick={async () => { await logout(); setAuthed(false); }}>Sign out</button>
      </header>
      <main className="flex-1 min-h-0 overflow-auto">{tab === "chat" ? <Chat /> : <Settings />}</main>
    </div>
  );
}