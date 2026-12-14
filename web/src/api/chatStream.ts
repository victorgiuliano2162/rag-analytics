import type { ChatDoneEvent, DiagramItem, PromptProfile, SourceItem } from "../types/api";
import { ApiError } from "./http";

export interface ParsedSseEvent {
  event: string;
  data: string;
}

/**
 * Acumula chunks de rede fragmentados e devolve eventos SSE completos + restante do buffer.
 */
export function parseSseBuffer(buffer: string): {
  events: ParsedSseEvent[];
  remainder: string;
} {
  const normalized = buffer.replace(/\r\n/g, "\n");
  const blocks = normalized.split("\n\n");
  const remainder = blocks.pop() ?? "";
  const events: ParsedSseEvent[] = [];

  for (const block of blocks) {
    if (!block.trim()) continue;
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length > 0) {
      events.push({ event: eventName, data: dataLines.join("\n") });
    }
  }
  return { events, remainder };
}

export interface StreamChatCallbacks {
  onSources: (sources: SourceItem[]) => void;
  onToken: (text: string) => void;
  onDiagram: (diagram: DiagramItem) => void;
  onDone: (done: ChatDoneEvent) => void;
  onError: (code: string, message: string) => void;
}

export interface ChatHistoryTurn {
  role: "user" | "assistant";
  content: string;
}

export async function streamChat(
  params: {
    projectSlug: string;
    question: string;
    promptProfile?: PromptProfile;
    history?: ChatHistoryTurn[];
    signal?: AbortSignal;
  },
  callbacks: StreamChatCallbacks,
): Promise<void> {
  const resp = await fetch("/api/chat", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-Requested-With": "fetch",
    },
    body: JSON.stringify({
      project_slug: params.projectSlug,
      question: params.question,
      prompt_profile: params.promptProfile ?? null,
      history: params.history ?? [],
    }),
    signal: params.signal,
  });

  if (!resp.ok) {
    let msg = `Erro HTTP ${resp.status}`;
    try {
      const errBody = (await resp.json()) as { detail?: string };
      if (errBody.detail) msg = errBody.detail;
    } catch {
      // ignore
    }
    if (resp.status === 429) {
      callbacks.onError("busy", msg || "Servidor ocupado. Tente novamente em instantes.");
      return;
    }
    throw new ApiError(resp.status, msg);
  }

  if (!resp.body) {
    callbacks.onError("internal", "Stream indisponível na resposta.");
    return;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parsed = parseSseBuffer(buffer);
    buffer = parsed.remainder;

    for (const evt of parsed.events) {
      if (evt.event === "sources") {
        const payload = JSON.parse(evt.data) as { sources: SourceItem[] };
        callbacks.onSources(payload.sources);
      } else if (evt.event === "token") {
        const payload = JSON.parse(evt.data) as { text: string };
        callbacks.onToken(payload.text);
      } else if (evt.event === "diagram") {
        const payload = JSON.parse(evt.data) as DiagramItem;
        callbacks.onDiagram(payload);
      } else if (evt.event === "done") {
        const payload = JSON.parse(evt.data) as ChatDoneEvent;
        callbacks.onDone(payload);
      } else if (evt.event === "error") {
        const payload = JSON.parse(evt.data) as { code: string; message: string };
        callbacks.onError(payload.code, payload.message);
      }
    }
  }
}
