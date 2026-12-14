import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { type ChatHistoryTurn, streamChat } from "../api/chatStream";
import { apiFetch } from "../api/http";
import type {
  ChatDoneMetrics,
  DiagramItem,
  PromptProfile,
  SourceItem,
} from "../types/api";

export type MessageState =
  | "waiting_sources"
  | "reading"
  | "generating"
  | "done"
  | "error";

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  state: MessageState;
  sources: SourceItem[];
  usedNumbers: number[];
  diagrams: DiagramItem[];
  abstained: boolean;
  shortCircuited: boolean;
  profile: PromptProfile;
  queryId: number | null;
  metrics: ChatDoneMetrics | null;
  feedback: -1 | 1 | null;
  errorCode: string | null;
}

export const useChatStore = defineStore("chat", () => {
  const messagesByProject = ref<Record<string, ChatMessage[]>>({});
  const isGenerating = ref(false);
  let abortController: AbortController | null = null;
  let pendingTokenBuffer = "";
  let rafId: number | null = null;

  function getMessages(projectSlug: string): ChatMessage[] {
    if (!messagesByProject.value[projectSlug]) {
      messagesByProject.value[projectSlug] = [];
    }
    return messagesByProject.value[projectSlug] ?? [];
  }

  function clearProjectChat(projectSlug: string): void {
    messagesByProject.value[projectSlug] = [];
  }

  function stop(): void {
    if (abortController) {
      abortController.abort();
      abortController = null;
    }
    isGenerating.value = false;
  }

  async function ask(params: {
    projectSlug: string;
    question: string;
    promptProfile: PromptProfile;
  }): Promise<void> {
    const q = params.question.trim();
    if (!q || isGenerating.value) return;

    const list = getMessages(params.projectSlug);
    const priorHistory: ChatHistoryTurn[] = list
      .filter((m) => m.state === "done" && m.text.trim().length > 0 && !m.abstained)
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.text.slice(0, 1000) }));

    list.push({
      id: `u_${Date.now()}`,
      role: "user",
      text: q,
      state: "done",
      sources: [],
      usedNumbers: [],
      diagrams: [],
      abstained: false,
      shortCircuited: false,
      profile: params.promptProfile,
      queryId: null,
      metrics: null,
      feedback: null,
      errorCode: null,
    });

    const assistantMsg: ChatMessage = {
      id: `a_${Date.now() + 1}`,
      role: "assistant",
      text: "",
      state: "waiting_sources",
      sources: [],
      usedNumbers: [],
      diagrams: [],
      abstained: false,
      shortCircuited: false,
      profile: params.promptProfile,
      queryId: null,
      metrics: null,
      feedback: null,
      errorCode: null,
    };
    list.push(assistantMsg);
    // Re-read reactive proxy reference from the array
    const liveAssistant = list[list.length - 1] ?? assistantMsg;

    isGenerating.value = true;
    abortController = new AbortController();
    pendingTokenBuffer = "";

    const flushTokens = (): void => {
      if (pendingTokenBuffer) {
        liveAssistant.text += pendingTokenBuffer;
        pendingTokenBuffer = "";
      }
      rafId = null;
    };

    try {
      await streamChat(
        {
          projectSlug: params.projectSlug,
          question: q,
          promptProfile: params.promptProfile,
          history: priorHistory,
          signal: abortController.signal,
        },
        {
          onSources(sources) {
            liveAssistant.sources = sources;
            liveAssistant.state = "reading";
          },
          onToken(tok) {
            liveAssistant.state = "generating";
            pendingTokenBuffer += tok;
            if (rafId === null) {
              if (typeof requestAnimationFrame === "function") {
                rafId = requestAnimationFrame(flushTokens);
              } else {
                flushTokens();
              }
            }
          },
          onDiagram(diag) {
            liveAssistant.diagrams.push(diag);
          },
          onDone(doneEvt) {
            flushTokens();
            liveAssistant.state = "done";
            liveAssistant.queryId = doneEvt.query_id;
            liveAssistant.usedNumbers = doneEvt.used;
            liveAssistant.abstained = doneEvt.abstained;
            liveAssistant.shortCircuited = doneEvt.short_circuited;
            liveAssistant.profile = doneEvt.profile;
            liveAssistant.metrics = doneEvt.metrics;
          },
          onError(code, message) {
            flushTokens();
            liveAssistant.state = "error";
            liveAssistant.errorCode = code;
            liveAssistant.text = liveAssistant.text
              ? `${liveAssistant.text}\n\n⚠️ ${message}`
              : `⚠️ ${message}`;
          },
        },
      );
    } catch (err) {
      flushTokens();
      if ((err as Error).name === "AbortError") {
        liveAssistant.state = "done";
        if (!liveAssistant.text) {
          liveAssistant.text = "_Geração interrompida pelo usuário._";
        }
      } else {
        liveAssistant.state = "error";
        liveAssistant.text = `⚠️ ${(err as Error).message}`;
      }
    } finally {
      if (rafId !== null && typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
      flushTokens();
      isGenerating.value = false;
      abortController = null;
    }
  }

  async function sendFeedback(
    msg: ChatMessage,
    value: -1 | 1,
    comment?: string,
  ): Promise<void> {
    if (!msg.queryId) return;
    await apiFetch<{ ok: boolean }>("/api/feedback", {
      method: "POST",
      body: JSON.stringify({
        query_id: msg.queryId,
        feedback: value,
        comment: comment ?? null,
      }),
    });
    msg.feedback = value;
  }

  return {
    messagesByProject,
    isGenerating: computed(() => isGenerating.value),
    getMessages,
    clearProjectChat,
    ask,
    stop,
    sendFeedback,
  };
});
