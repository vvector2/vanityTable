import type { SearchCriteria } from "../types";
import { apiClient } from "./client";

// Limits from docs/feature/AiSearch.Feature.md, section 7. The API enforces them; the UI
// only keeps the user from hitting them by accident.
export const MAX_MESSAGE_CHARS = 500;
export const MAX_CHAT_MESSAGES = 5;

// Criteria as the model returns them: any field may still be missing or null.
export type ChatCriteria = Partial<Omit<SearchCriteria, "keywords">> & { keywords?: string[] };

// Response of POST /chat/search (docs/feature/AiSearch.Feature.md, section 4).
export interface ChatSearchResult {
  status: "Complete" | "Incomplete";
  title: string;
  criteria: ChatCriteria;
  question?: string | null;
}

// The API keeps no conversation state, so every call sends all user messages so far.
export async function chatSearch(messages: string[]): Promise<ChatSearchResult> {
  const { data } = await apiClient.post<ChatSearchResult>(
    "/chat/search",
    { messages },
    { timeout: 30_000 },
  );
  return data;
}
