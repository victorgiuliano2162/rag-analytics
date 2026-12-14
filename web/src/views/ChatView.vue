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
  <div class="chat-shell" :class="{ 'with-sources': showSourcesDrawer && displayedSources.length > 0 }">
    <section class="chat-stage">
      <header class="chat-topbar">
        <div style="display: flex; align-items: center; gap: 0.65rem">
          <strong style="font-size: 0.96rem">{{ auth.activeProject?.name ?? "Sem projeto" }}</strong>
          <span
            class="badge"
            :class="auth.effectivePromptProfile === 'suporte' ? 'badge-warn' : 'badge-primary'"
          >
            {{ auth.effectivePromptProfile === "suporte" ? "Modo técnico" : "Modo cliente" }}
          </span>
        </div>

        <div style="display: flex; align-items: center; gap: 0.65rem">
          <label
            v-if="auth.isSupportOrAdmin"
            class="preview-toggle"
          >
            <input v-model="auth.previewAsClient" type="checkbox" />
            Ver como cliente
          </label>
          <button
            v-if="displayedSources.length > 0"
            type="button"
            class="btn-ghost btn-sm"
            @click="showSourcesDrawer = !showSourcesDrawer"
          >
            {{ showSourcesDrawer ? "Ocultar fontes" : `Fontes (${displayedSources.length})` }}
          </button>
          <button
            v-if="currentMessages.length > 0 && activeSlug"
            type="button"
            class="btn-ghost btn-sm"
            @click="chat.clearProjectChat(activeSlug)"
          >
            Nova conversa
          </button>
        </div>
      </header>

      <div v-if="!auth.activeProject" class="chat-welcome">
        <div class="welcome-card">
          <h3>Nenhum projeto disponível</h3>
          <p class="field-hint">
            Sua conta ainda não possui um projeto vinculado. Solicite acesso a um administrador.
          </p>
        </div>
      </div>

      <div v-else class="chat-scroll">
        <div v-if="currentMessages.length === 0" class="chat-welcome">
          <div class="welcome-card">
            <span class="brand-mark" style="margin: 0 auto 0.9rem" aria-hidden="true">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              </svg>
            </span>
            <h2 style="margin: 0 0 0.35rem; font-size: 1.35rem">{{ auth.activeProject.name }}</h2>
            <p class="field-hint" style="margin: 0; font-size: 0.9rem">
              Pergunte sobre fluxos, telas, configurações ou regras documentadas neste projeto.
            </p>
          </div>
        </div>

        <div v-else class="messages-container">
          <div
            v-for="msg in currentMessages"
            :key="msg.id"
            class="msg-row"
            :class="msg.role === 'user' ? 'msg-user' : 'msg-assistant'"
          >
            <div class="msg-bubble" @click="onBubbleClick(msg, $event)">
              <div
                v-if="msg.role === 'assistant' && msg.state !== 'done' && msg.state !== 'error'"
                class="status-line"
                aria-live="polite"
              >
                <span class="pulse-dot"></span>
                {{ statusLabel(msg.state) }}
              </div>

              <div
                class="msg-markdown"
                v-html="renderSafeMarkdown(msg.text, msg.sources.length)"
              ></div>

              <div v-if="msg.abstained && msg.state === 'done'" class="abstention-hint">
                Tente reformular mencionando o nome da tela, menu ou funcionalidade.
              </div>

              <DiagramBlock
                v-for="diag in msg.diagrams"
                :key="diag.chunk_id"
                :code="diag.mermaid"
                :title="diag.title"
              />

              <div v-if="msg.role === 'assistant' && msg.state === 'done'" class="msg-footer">
                <div class="feedback-btns">
                  <button
                    v-if="msg.sources.length > 0"
                    type="button"
                    class="btn-ghost btn-sm"
                    @click="openSourcesForMessage(msg.id)"
                  >
                    Fontes ({{ msg.sources.length }})
                  </button>
                  <button
                    v-if="msg.queryId"
                    type="button"
                    class="btn-ghost btn-sm"
                    :class="{ 'active-fb': msg.feedback === 1 }"
                    title="Resposta útil"
                    @click="chat.sendFeedback(msg, 1)"
                  >
                    Útil
                  </button>
                  <button
                    v-if="msg.queryId"
                    type="button"
                    class="btn-ghost btn-sm"
                    :class="{ 'active-fb-neg': msg.feedback === -1 }"
                    title="Resposta imprecisa"
                    @click="chat.sendFeedback(msg, -1)"
                  >
                    Imprecisa
                  </button>
                </div>

                <span v-if="msg.metrics && auth.isSupportOrAdmin" class="field-hint tabular-nums">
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

      <div v-if="auth.activeProject" class="composer-wrap">
        <form class="composer" @submit.prevent="handleSend">
          <textarea
            v-model="questionInput"
            class="composer-input"
            rows="1"
            maxlength="1000"
            placeholder="Pergunte sobre a documentação..."
            :disabled="chat.isGenerating"
            @keydown="onKeydown"
          ></textarea>
          <button
            v-if="chat.isGenerating"
            type="button"
            class="btn-danger btn-sm"
            @click="chat.stop()"
          >
            Parar
          </button>
          <button v-else type="submit" class="btn btn-sm" :disabled="!questionInput.trim()">
            Enviar
          </button>
        </form>
      </div>
    </section>

    <aside v-if="showSourcesDrawer && displayedSources.length > 0" class="sources-drawer">
      <div class="sources-header">
        <h3 style="margin: 0; font-size: 0.95rem">Fontes ({{ displayedSources.length }})</h3>
        <button type="button" class="btn-ghost btn-sm" @click="showSourcesDrawer = false">
          Fechar
        </button>
      </div>

      <div class="sources-list">
        <article
          v-for="src in displayedSources"
          :key="src.chunk_id"
          class="source-card"
          :class="{ highlighted: highlightedCiteN === src.n }"
        >
          <div class="source-top">
            <span class="badge badge-primary">[{{ src.n }}]</span>
            <strong style="font-size: 0.84rem; flex: 1">{{ src.title }}</strong>
            <span v-if="src.visibility === 'internal'" class="badge badge-warn">Interno</span>
          </div>
          <div class="field-hint tabular-nums" style="margin: 0.25rem 0">
            {{ src.doc }} · {{ (src.cosine_sim * 100).toFixed(0) }}% relevância
          </div>
          <p class="source-snippet">{{ src.snippet }}</p>

          <div v-if="src.images.length > 0" class="source-images">
            <a
              v-for="img in src.images"
              :key="img.url"
              :href="img.url"
              target="_blank"
              rel="noopener noreferrer"
            >
              <img :src="img.url" :alt="img.alt" class="img-thumb" />
            </a>
          </div>

          <button
            type="button"
            class="btn-ghost btn-sm"
            :disabled="loadingChunk"
            @click="openFullChunk(src.chunk_id)"
          >
            Ver trecho completo
          </button>
        </article>
      </div>
    </aside>

    <!-- Modal de trecho completo -->
    <div v-if="fullChunkModal" class="modal-backdrop" @click.self="fullChunkModal = null">
      <div class="modal-card" style="max-width: 720px">
        <div class="modal-header">
          <div>
            <h3 style="margin: 0">
              {{ fullChunkModal.doc_title }}
              <template v-if="fullChunkModal.heading_path">
                &rsaquo; {{ fullChunkModal.heading_path }}
              </template>
            </h3>
            <span class="field-hint">
              {{ fullChunkModal.doc_key }} · Trecho #{{ fullChunkModal.ordinal }}
            </span>
          </div>
          <button type="button" class="btn-ghost btn-sm" @click="fullChunkModal = null">
            Fechar
          </button>
        </div>
        <pre class="chunk-full-pre">{{ fullChunkModal.content }}</pre>
      </div>
    </div>
  </div>
</template>

<style scoped>
.chat-shell {
  display: grid;
  grid-template-columns: 1fr;
  height: calc(100vh - 60px);
}
.chat-shell.with-sources {
  grid-template-columns: minmax(0, 1fr) 360px;
}
@media (max-width: 1080px) {
  .chat-shell.with-sources {
    grid-template-columns: 1fr;
  }
  .sources-drawer {
    position: fixed;
    right: 0;
    top: 0;
    bottom: 0;
    width: min(360px, 92vw);
    z-index: 60;
    box-shadow: var(--shadow-lg);
  }
}
.chat-stage {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
}
.chat-topbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.85rem 1.5rem;
  border-bottom: 1px solid var(--border);
  background: var(--surface);
  flex-wrap: wrap;
  gap: 0.6rem;
}
.preview-toggle {
  font-size: 0.82rem;
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  cursor: pointer;
  color: var(--text-muted);
}
.chat-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
}
.chat-welcome {
  margin: auto;
  max-width: 460px;
  text-align: center;
  padding: 2rem 1rem;
}
.welcome-card {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.messages-container {
  max-width: 820px;
  width: 100%;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 1.15rem;
}
.msg-row {
  display: flex;
}
.msg-user {
  justify-content: flex-end;
}
.msg-assistant {
  justify-content: flex-start;
}
.msg-bubble {
  max-width: min(88%, 70ch);
  padding: 0.9rem 1.1rem;
  border-radius: var(--radius);
  background: var(--surface);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-sm);
}
.msg-user .msg-bubble {
  background: var(--primary);
  color: #ffffff;
  border-color: transparent;
}
.msg-markdown :deep(p) {
  margin: 0.4rem 0;
}
.msg-markdown :deep(p:first-child) {
  margin-top: 0;
}
.msg-markdown :deep(p:last-child) {
  margin-bottom: 0;
}
.status-line {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.82rem;
  color: var(--text-muted);
  margin-bottom: 0.35rem;
}
.pulse-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: var(--primary);
  animation: pulse 1.2s infinite ease-in-out;
}
@keyframes pulse {
  0%, 100% { opacity: 0.35; transform: scale(0.85); }
  50% { opacity: 1; transform: scale(1.1); }
}
.abstention-hint {
  margin-top: 0.6rem;
  padding: 0.55rem 0.75rem;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  font-size: 0.8rem;
  color: var(--text-muted);
}
.msg-footer {
  margin-top: 0.75rem;
  padding-top: 0.55rem;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.5rem;
}
.feedback-btns {
  display: flex;
  gap: 0.35rem;
}
.active-fb {
  border-color: var(--success);
  background: var(--success-soft);
  color: var(--success);
}
.active-fb-neg {
  border-color: var(--danger);
  background: var(--danger-soft);
  color: var(--danger);
}
.composer-wrap {
  padding: 0.9rem 1.5rem 1.25rem;
  background: linear-gradient(to top, var(--bg) 75%, transparent);
}
.composer {
  max-width: 820px;
  margin: 0 auto;
  display: flex;
  align-items: flex-end;
  gap: 0.6rem;
  padding: 0.55rem 0.65rem 0.55rem 1rem;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-md);
}
.composer:focus-within {
  border-color: var(--primary);
  box-shadow: 0 0 0 3px var(--focus-ring), var(--shadow-md);
}
.composer-input {
  flex: 1;
  border: none;
  background: transparent;
  resize: none;
  padding: 0.3rem 0;
  font-size: 0.92rem;
  line-height: 1.45;
  max-height: 140px;
}
.composer-input:focus {
  outline: none;
}
.sources-drawer {
  background: var(--surface);
  border-left: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}
.sources-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.85rem 1rem;
  border-bottom: 1px solid var(--border);
}
.sources-list {
  flex: 1;
  overflow-y: auto;
  padding: 0.9rem;
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}
.source-card {
  padding: 0.85rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
}
.source-card.highlighted {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px var(--focus-ring);
}
.source-top {
  display: flex;
  align-items: center;
  gap: 0.45rem;
}
.source-snippet {
  margin: 0.45rem 0 0.65rem;
  font-size: 0.82rem;
  color: var(--text-secondary);
  line-height: 1.45;
}
.source-images {
  display: flex;
  gap: 0.4rem;
  flex-wrap: wrap;
  margin-bottom: 0.55rem;
}
.img-thumb {
  max-height: 64px;
  border-radius: 6px;
  border: 1px solid var(--border);
}
.chunk-full-pre {
  white-space: pre-wrap;
  background: var(--surface-alt);
  padding: 1rem;
  border-radius: var(--radius-sm);
  font-size: 0.85rem;
  margin: 0;
  border: 1px solid var(--border);
}
</style>
