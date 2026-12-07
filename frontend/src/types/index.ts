export interface Citation { index?: number; filename: string; page?: number | null; heading?: string | null; snippet: string; consulted_only?: boolean }
export interface AgentRef { id: string; name: string }
export interface ChatMessage { id?: string; role: "user" | "assistant"; content: string; citations?: Citation[]; agents?: AgentRef[]; gaps?: string[]; streaming?: boolean }
export interface Conversation { id: string; title: string; updated_at: string }
export interface DocumentInfo { id: string; filename: string; size_bytes: number; version: number; status: string; error?: string | null; created_at: string }
export interface MemoryItem { id: string; content: string; category?: string | null; expires_at?: string | null }
export interface UserSettings {
  display_name?: string | null; country?: string | null; allow_cloud_llm: boolean; allow_memory: boolean;
  llm_provider?: string | null; llm_model?: string | null; embed_provider?: string | null; embed_model?: string | null;
}
export interface ProviderHealth { provider: string; configured: boolean; reachable: boolean; detail?: string; models?: string[] }
