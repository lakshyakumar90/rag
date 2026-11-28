import type { DisplayMessage } from "../components/chat/chat-types";

export type ChatSessionSnapshot = {
  conversationId: string | null;
  messages: DisplayMessage[];
  streaming: boolean;
  abortController: AbortController | null;
};

type Listener = (snapshot: ChatSessionSnapshot) => void;

const store = new Map<string, ChatSessionSnapshot>();
const listeners = new Map<string, Set<Listener>>();

function storageKey(workspaceId: string): string {
  return `rag:active-chat:${workspaceId}`;
}

export function getSavedConversationId(workspaceId: string): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(storageKey(workspaceId));
  } catch {
    return null;
  }
}

export function saveConversationId(
  workspaceId: string,
  conversationId: string | null,
): void {
  if (typeof window === "undefined") return;
  try {
    if (conversationId) {
      window.sessionStorage.setItem(storageKey(workspaceId), conversationId);
    } else {
      window.sessionStorage.removeItem(storageKey(workspaceId));
    }
  } catch {
    // Ignore storage quota errors.
  }
}

export function getChatSession(workspaceId: string): ChatSessionSnapshot {
  const existing = store.get(workspaceId);
  if (existing) return existing;
  const initial: ChatSessionSnapshot = {
    conversationId: getSavedConversationId(workspaceId),
    messages: [],
    streaming: false,
    abortController: null,
  };
  store.set(workspaceId, initial);
  return initial;
}

export function updateChatSession(
  workspaceId: string,
  updater: (prev: ChatSessionSnapshot) => ChatSessionSnapshot,
): ChatSessionSnapshot {
  const prev = getChatSession(workspaceId);
  const next = updater(prev);
  store.set(workspaceId, next);
  if (next.conversationId !== prev.conversationId) {
    saveConversationId(workspaceId, next.conversationId);
  }
  listeners.get(workspaceId)?.forEach((fn) => fn(next));
  return next;
}

export function subscribeChatSession(
  workspaceId: string,
  listener: Listener,
): () => void {
  let set = listeners.get(workspaceId);
  if (!set) {
    set = new Set();
    listeners.set(workspaceId, set);
  }
  set.add(listener);
  return () => {
    set?.delete(listener);
  };
}
