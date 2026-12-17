<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { apiFetch } from "../api/http";
import DiagramBlock from "../components/DiagramBlock.vue";
import { useAuthStore } from "../stores/auth";
import { type ChatMessage, useChatStore } from "../stores/chat";
import type { ChunkDetailOut, SourceItem } from "../types/api";
import { renderSafeMarkdown } from "../utils/markdown";

const auth = useAuthStore();
const chat = useChatStore();

const questionInput = ref("");
const activeSourcesMsgId = ref<string | null>(null);
const highlightedCiteN = ref<number | null>(null);
const showSourcesDrawer = ref(false);
const fullChunkModal = ref<ChunkDetailOut | null>(null);
const loadingChunk = ref(false);

const activeSlug = computed(() => auth.activeProject?.slug ?? "");

const currentMessages = computed<ChatMessage[]>(() => {
  if (!activeSlug.value) return [];
  return chat.getMessages(activeSlug.value);
});

const displayedSources = computed<SourceItem[]>(() => {
  const list = currentMessages.value.filter((m) => m.role === "assistant");
  if (list.length === 0) return [];
  if (activeSourcesMsgId.value) {
    const found = list.find((m) => m.id === activeSourcesMsgId.value);
    if (found) return found.sources;
  }
  return list[list.length - 1]?.sources ?? [];
});

watch(displayedSources, (list) => {
  if (list.length > 0) {
    showSourcesDrawer.value = true;
  }
});

function statusLabel(state: ChatMessage["state"]): string {
  if (state === "waiting_sources") return "Buscando na documentação…";
  if (state === "reading") return "Lendo trechos relevantes…";
  if (state === "generating") return "Gerando resposta…";
  return "";
}

async function handleSend(): Promise<void> {
  if (!activeSlug.value || !questionInput.value.trim()) return;
  const q = questionInput.value;
  questionInput.value = "";
  highlightedCiteN.value = null;
  await chat.ask({
    projectSlug: activeSlug.value,
    question: q,
    promptProfile: auth.effectivePromptProfile,
  });
  const list = currentMessages.value;
  const last = list[list.length - 1];
  if (last) {
    activeSourcesMsgId.value = last.id;
  }
}

function onKeydown(evt: KeyboardEvent): void {
  if (evt.key === "Enter" && !evt.shiftKey) {
    evt.preventDefault();
    void handleSend();
  }
}

function onBubbleClick(msg: ChatMessage, evt: MouseEvent): void {
  const target = evt.target as HTMLElement;
  if (target.classList.contains("citation-chip")) {
    const n = Number.parseInt(target.dataset.cite ?? "0", 10);
    if (n > 0) {
      activeSourcesMsgId.value = msg.id;
      highlightedCiteN.value = n;
      showSourcesDrawer.value = true;
    }
  }
}

function openSourcesForMessage(msgId: string): void {
  activeSourcesMsgId.value = msgId;
  showSourcesDrawer.value = true;
}

async function openFullChunk(chunkId: number): Promise<void> {
  loadingChunk.value = true;
  try {
    fullChunkModal.value = await apiFetch<ChunkDetailOut>(`/api/chunks/${chunkId}`);
  } finally {
    loadingChunk.value = false;
  }
}
</script>

<template>
  <div
    class="grid h-[calc(100vh-4rem)] overflow-hidden"
    :class="
      showSourcesDrawer && displayedSources.length > 0
        ? 'grid-cols-1 lg:grid-cols-[minmax(0,1fr)_380px]'
        : 'grid-cols-1'
    "
  >
    <!-- Área principal do chat -->
    <section class="flex flex-col min-w-0 min-h-0">
      <!-- Sub-header -->
      <header
        class="h-14 shrink-0 px-4 lg:px-6 bg-white dark:bg-[#111827] border-b border-[#E2E8F0] dark:border-[#1E293B] flex items-center justify-between gap-3"
      >
        <div class="flex items-center gap-2.5 min-w-0">
          <strong class="text-[15px] font-semibold text-[#1B2559] dark:text-[#F8FAFC] truncate">
            {{ auth.activeProject?.name ?? "Sem projeto" }}
          </strong>
          <span
            class="ui-badge shrink-0"
            :class="auth.effectivePromptProfile === 'suporte' ? 'ui-badge-warn' : 'ui-badge-primary'"
          >
            {{ auth.effectivePromptProfile === "suporte" ? "Modo técnico" : "Modo cliente" }}
          </span>
        </div>

        <div class="flex items-center gap-2.5 shrink-0">
          <label
            v-if="auth.isSupportOrAdmin"
            class="hidden sm:inline-flex items-center gap-2 text-xs font-medium text-[#475569] dark:text-[#94A3B8] cursor-pointer select-none"
          >
            <input
              v-model="auth.previewAsClient"
              type="checkbox"
              class="rounded border-[#CBD5E1] text-[#2563EB] focus:ring-[#2563EB]"
            />
            Ver como cliente
          </label>
          <button
            v-if="displayedSources.length > 0"
            type="button"
            class="ui-btn-secondary ui-btn-sm"
            @click="showSourcesDrawer = !showSourcesDrawer"
          >
            {{ showSourcesDrawer ? "Ocultar fontes" : `Fontes (${displayedSources.length})` }}
          </button>
          <button
            v-if="currentMessages.length > 0 && activeSlug"
            type="button"
            class="ui-btn ui-btn-sm"
            @click="chat.clearProjectChat(activeSlug)"
          >
            + Nova conversa
          </button>
        </div>
      </header>

      <!-- Estado sem projeto -->
      <div
        v-if="!auth.activeProject"
        class="flex-1 flex items-center justify-center p-6"
      >
        <div class="ui-card max-w-md w-full p-8 text-center">
          <h3 class="text-lg font-semibold m-0">Nenhum projeto disponível</h3>
          <p class="text-sm text-[#64748B] dark:text-[#94A3B8] mt-2 mb-0">
            Sua conta ainda não possui um projeto vinculado. Solicite acesso a um administrador.
          </p>
        </div>
      </div>

      <!-- Stream de mensagens -->
      <div v-else class="flex-1 overflow-y-auto px-4 lg:px-8 py-6">
        <div
          v-if="currentMessages.length === 0"
          class="h-full flex items-center justify-center"
        >
          <div class="ui-card max-w-lg w-full p-8 text-center">
            <span
              class="w-12 h-12 rounded-2xl bg-[#EFF6FF] dark:bg-[#2563EB]/20 text-[#2563EB] dark:text-[#60A5FA] flex items-center justify-center mx-auto mb-4"
              aria-hidden="true"
            >
              <svg
                width="22"
                height="22"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                stroke-width="2.1"
                stroke-linecap="round"
                stroke-linejoin="round"
              >
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
            </span>
            <h2 class="text-lg font-semibold m-0 text-[#1B2559] dark:text-[#F8FAFC]">
              {{ auth.activeProject.name }}
            </h2>
            <p class="text-sm text-[#64748B] dark:text-[#94A3B8] mt-2 mb-0">
              Pergunte sobre fluxos, telas, configurações ou regras documentadas neste projeto.
            </p>
          </div>
        </div>

        <div v-else class="max-w-4xl mx-auto space-y-5">
          <div
            v-for="msg in currentMessages"
            :key="msg.id"
            class="flex"
            :class="msg.role === 'user' ? 'justify-end' : 'justify-start'"
          >
            <!-- Mensagem do usuário -->
            <div
              v-if="msg.role === 'user'"
              class="max-w-[82%] rounded-2xl rounded-br-sm bg-[#2563EB] text-white px-4 py-3 text-[14.5px] leading-relaxed shadow-sm"
            >
              <div class="whitespace-pre-wrap">{{ msg.text }}</div>
            </div>

            <!-- Resposta do assistente -->
            <div
              v-else
              class="w-full ui-card p-5 lg:p-6"
              @click="onBubbleClick(msg, $event)"
            >
              <div
                class="flex items-center justify-between gap-2 pb-3 mb-3 border-b border-[#E2E8F0] dark:border-[#1E293B]"
              >
                <div class="flex items-center gap-2">
                  <span
                    class="w-6 h-6 rounded-lg bg-[#EFF6FF] dark:bg-[#2563EB]/20 text-[#2563EB] dark:text-[#60A5FA] flex items-center justify-center text-xs font-bold"
                  >
                    AI
                  </span>
                  <span class="text-xs font-semibold text-[#1B2559] dark:text-[#F8FAFC]">
                    RAG Analytics Assistant
                  </span>
                </div>
                <span
                  v-if="msg.sources.length > 0"
                  class="text-[11.5px] text-[#64748B] dark:text-[#94A3B8]"
                >
                  Baseado em {{ msg.sources.length }} documento(s)
                </span>
              </div>

              <div
                v-if="msg.role === 'assistant' && msg.state !== 'done' && msg.state !== 'error'"
                class="flex items-center gap-2 text-xs font-medium text-[#2563EB] dark:text-[#60A5FA] mb-3"
                aria-live="polite"
              >
                <span class="w-2 h-2 rounded-full bg-[#2563EB] animate-pulse"></span>
                {{ statusLabel(msg.state) }}
              </div>

              <div
                class="msg-markdown"
                v-html="renderSafeMarkdown(msg.text, msg.sources.length)"
              ></div>

              <div
                v-if="msg.abstained && msg.state === 'done'"
                class="mt-3 rounded-xl bg-[#FFFBEB] dark:bg-[#D97706]/15 border border-[#FDE68A] dark:border-[#D97706]/40 px-3.5 py-2.5 text-xs text-[#92400E] dark:text-[#FCD34D]"
              >
                Tente reformular mencionando o nome da tela, menu ou funcionalidade.
              </div>

              <DiagramBlock
                v-for="diag in msg.diagrams"
                :key="diag.chunk_id"
                :code="diag.mermaid"
                :title="diag.title"
              />

              <div
                v-if="msg.role === 'assistant' && msg.state === 'done'"
                class="mt-4 pt-3 border-t border-[#E2E8F0] dark:border-[#1E293B] flex flex-wrap items-center justify-between gap-2"
              >
                <div class="flex items-center gap-1.5">
                  <button
                    v-if="msg.sources.length > 0"
                    type="button"
                    class="ui-btn-secondary ui-btn-sm"
                    @click="openSourcesForMessage(msg.id)"
                  >
                    Fontes ({{ msg.sources.length }})
                  </button>
                  <button
                    v-if="msg.queryId"
                    type="button"
                    class="ui-btn-ghost ui-btn-sm"
                    :class="
                      msg.feedback === 1
                        ? '!bg-[#ECFDF5] dark:!bg-[#059669]/20 !text-[#059669] dark:!text-[#34D399] !border-[#A7F3D0] dark:!border-[#059669]/40'
                        : ''
                    "
                    title="Resposta útil"
                    @click="chat.sendFeedback(msg, 1)"
                  >
                    Útil
                  </button>
                  <button
                    v-if="msg.queryId"
                    type="button"
                    class="ui-btn-ghost ui-btn-sm"
                    :class="
                      msg.feedback === -1
                        ? '!bg-[#FEF2F2] dark:!bg-[#DC2626]/20 !text-[#DC2626] dark:!text-[#F87171] !border-[#FECACA] dark:!border-[#DC2626]/40'
                        : ''
                    "
                    title="Resposta imprecisa"
                    @click="chat.sendFeedback(msg, -1)"
                  >
                    Imprecisa
                  </button>
                </div>

                <span
                  v-if="msg.metrics && auth.isSupportOrAdmin"
                  class="text-[11.5px] text-[#64748B] dark:text-[#94A3B8] tabular-nums"
                >
                  {{ msg.metrics.provider }}
                  <template v-if="msg.metrics.model && msg.metrics.model !== 'none'">
                    · {{ msg.metrics.model }}
                  </template>
                  · {{ msg.metrics.total_ms ?? 0 }} ms
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Composer -->
      <div
        v-if="auth.activeProject"
        class="shrink-0 px-4 lg:px-8 pb-4 pt-2 bg-gradient-to-t from-[#F4F7FE] via-[#F4F7FE] to-transparent dark:from-[#0B0F1A] dark:via-[#0B0F1A]"
      >
        <form class="max-w-4xl mx-auto ui-card p-3" @submit.prevent="handleSend">
          <textarea
            v-model="questionInput"
            class="w-full resize-none border-0 bg-transparent px-2 py-1.5 text-sm text-[#111827] dark:text-[#F8FAFC] placeholder:text-[#94A3B8] focus:outline-none"
            rows="2"
            maxlength="1000"
            placeholder="Pergunte sobre a documentação..."
            :disabled="chat.isGenerating"
            @keydown="onKeydown"
          ></textarea>
          <div class="flex items-center justify-between pt-2 border-t border-[#E2E8F0] dark:border-[#1E293B] px-1">
            <span class="text-[11.5px] text-[#64748B] dark:text-[#94A3B8]">
              Enter para enviar · Shift+Enter para nova linha
            </span>
            <button
              v-if="chat.isGenerating"
              type="button"
              class="ui-btn-danger ui-btn-sm"
              @click="chat.stop()"
            >
              Parar
            </button>
            <button
              v-else
              type="submit"
              class="ui-btn ui-btn-sm px-4"
              :disabled="!questionInput.trim()"
            >
              Enviar
            </button>
          </div>
        </form>
      </div>
    </section>

    <!-- Drawer de Fontes -->
    <aside
      v-if="showSourcesDrawer && displayedSources.length > 0"
      class="fixed inset-y-0 right-0 z-30 w-full max-w-[380px] lg:static lg:w-auto bg-white dark:bg-[#111827] border-l border-[#E2E8F0] dark:border-[#1E293B] flex flex-col min-h-0 shadow-xl lg:shadow-none"
    >
      <div
        class="h-14 shrink-0 px-4 border-b border-[#E2E8F0] dark:border-[#1E293B] flex items-center justify-between"
      >
        <h3 class="text-sm font-semibold m-0 text-[#1B2559] dark:text-[#F8FAFC]">
          Fontes ({{ displayedSources.length }})
        </h3>
        <button type="button" class="ui-btn-ghost ui-btn-sm" @click="showSourcesDrawer = false">
          Fechar
        </button>
      </div>

      <div class="flex-1 overflow-y-auto p-4 space-y-3 bg-[#F8FAFC]/60 dark:bg-[#0B0F1A]/40">
        <article
          v-for="src in displayedSources"
          :key="src.chunk_id"
          class="rounded-xl border bg-white dark:bg-[#151E31] p-4 transition"
          :class="
            highlightedCiteN === src.n
              ? 'border-[#2563EB] dark:border-[#3B82F6] ring-2 ring-[#2563EB]/15'
              : 'border-[#E2E8F0] dark:border-[#26334D]'
          "
        >
          <div class="flex items-start gap-2">
            <span class="ui-badge ui-badge-primary shrink-0">[{{ src.n }}]</span>
            <strong class="text-[13.5px] font-semibold text-[#1B2559] dark:text-[#F8FAFC] flex-1 leading-snug">
              {{ src.title }}
            </strong>
            <span v-if="src.visibility === 'internal'" class="ui-badge ui-badge-warn shrink-0">
              Interno
            </span>
          </div>

          <div class="text-[11.5px] text-[#64748B] dark:text-[#94A3B8] tabular-nums mt-1.5">
            {{ src.doc }} · {{ (src.cosine_sim * 100).toFixed(0) }}% relevância
          </div>

          <p class="text-xs leading-relaxed text-[#475569] dark:text-[#CBD5E1] mt-2 mb-3 line-clamp-4">
            {{ src.snippet }}
          </p>

          <div v-if="src.images.length > 0" class="flex flex-wrap gap-2 mb-3">
            <a
              v-for="img in src.images"
              :key="img.url"
              :href="img.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              <img
                :src="img.url"
                :alt="img.alt"
                class="h-14 w-auto rounded-lg border border-[#E2E8F0] dark:border-[#26334D] object-cover"
              />
            </a>
          </div>

          <button
            type="button"
            class="text-xs font-medium text-[#2563EB] dark:text-[#60A5FA] hover:underline cursor-pointer bg-transparent border-0 p-0"
            :disabled="loadingChunk"
            @click="openFullChunk(src.chunk_id)"
          >
            Ver trecho completo →
          </button>
        </article>
      </div>
    </aside>

    <!-- Modal de trecho completo -->
    <div v-if="fullChunkModal" class="ui-modal-backdrop" @click.self="fullChunkModal = null">
      <div class="ui-modal-card max-w-3xl">
        <div
          class="flex items-start justify-between gap-4 pb-4 mb-4 border-b border-[#E2E8F0] dark:border-[#1E293B]"
        >
          <div>
            <h3 class="text-base font-semibold m-0">
              {{ fullChunkModal.doc_title }}
              <template v-if="fullChunkModal.heading_path">
                &rsaquo; {{ fullChunkModal.heading_path }}
              </template>
            </h3>
            <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              {{ fullChunkModal.doc_key }} · Trecho #{{ fullChunkModal.ordinal }}
            </span>
          </div>
          <button type="button" class="ui-btn-ghost ui-btn-sm" @click="fullChunkModal = null">
            Fechar
          </button>
        </div>
        <pre
          class="m-0 rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A] p-4 text-xs leading-relaxed whitespace-pre-wrap text-[#1E293B] dark:text-[#E2E8F0]"
        >{{ fullChunkModal.content }}</pre>
      </div>
    </div>
  </div>
</template>
