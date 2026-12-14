<script setup lang="ts">
import { computed, ref } from "vue";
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
    }
  }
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
  <div class="page-container chat-grid">
    <section class="card chat-main">
      <div class="chat-toolbar">
        <div>
          <strong>{{ auth.activeProject?.name ?? "Nenhum projeto disponível" }}</strong>
          <span
            style="margin-left: 0.6rem"
            class="badge"
            :class="auth.effectivePromptProfile === 'suporte' ? 'badge-warn' : 'badge-primary'"
          >
            Perfil: {{ auth.effectivePromptProfile === "suporte" ? "Técnico (Suporte)" : "Cliente (Fluxos e Menus)" }}
          </span>
        </div>

        <div style="display: flex; align-items: center; gap: 0.6rem">
          <label
            v-if="auth.isSupportOrAdmin"
            style="font-size: 0.83rem; display: flex; align-items: center; gap: 0.35rem; cursor: pointer"
          >
            <input v-model="auth.previewAsClient" type="checkbox" />
            Pré-visualizar como Cliente
          </label>
          <button
            v-if="currentMessages.length > 0 && activeSlug"
            type="button"
            class="btn-ghost btn-sm"
            @click="chat.clearProjectChat(activeSlug)"
          >
            Limpar conversa
          </button>
        </div>
      </div>

      <div v-if="!auth.activeProject" class="empty-state">
        Nenhum projeto vinculado à sua conta. Solicite vínculo a um administrador ou suporte.
      </div>

      <div v-else class="messages-scroll">
        <div v-if="currentMessages.length === 0" class="empty-state">
          Faça uma pergunta sobre a documentação de
          <strong>{{ auth.activeProject.name }}</strong>.
        </div>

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
              ⏳ {{ statusLabel(msg.state) }}
            </div>

            <div
              class="msg-markdown"
              v-html="renderSafeMarkdown(msg.text, msg.sources.length)"
            ></div>

            <div v-if="msg.abstained && msg.state === 'done'" class="abstention-hint">
              💡 Dica: tente reformular usando o nome da tela, menu ou funcionalidade.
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
                  @click="activeSourcesMsgId = msg.id"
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
                  👍
                </button>
                <button
                  v-if="msg.queryId"
                  type="button"
                  class="btn-ghost btn-sm"
                  :class="{ 'active-fb-neg': msg.feedback === -1 }"
                  title="Resposta imprecisa ou incompleta"
                  @click="chat.sendFeedback(msg, -1)"
                >
                  👎
                </button>
              </div>

              <span v-if="msg.metrics && auth.isSupportOrAdmin" class="metrics-meta">
                {{ msg.metrics.provider }}
                <template v-if="msg.metrics.model && msg.metrics.model !== 'none'">
                  ({{ msg.metrics.model }})
                </template>
                · {{ msg.metrics.total_ms ?? 0 }} ms
              </span>
            </div>
          </div>
        </div>
      </div>

      <form v-if="auth.activeProject" class="chat-input-bar" @submit.prevent="handleSend">
        <textarea
          v-model="questionInput"
          class="textarea"
          rows="2"
          maxlength="1000"
          placeholder="Digite sua pergunta sobre o sistema... (Enter envia, Shift+Enter quebra linha)"
          :disabled="chat.isGenerating"
          @keydown="onKeydown"
        ></textarea>
        <button
          v-if="chat.isGenerating"
          type="button"
          class="btn-danger"
          @click="chat.stop()"
        >
          Parar
        </button>
        <button v-else type="submit" class="btn" :disabled="!questionInput.trim()">
          Enviar
        </button>
      </form>
    </section>

    <aside class="card sources-aside">
      <h3 style="margin: 0 0 0.75rem; font-size: 1rem">Fontes Consultadas</h3>
      <div v-if="displayedSources.length === 0" style="color: var(--text-muted); font-size: 0.88rem">
        Os trechos recuperados da documentação aparecerão aqui assim que a busca terminar.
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
            <strong style="font-size: 0.86rem; flex: 1">{{ src.title }}</strong>
            <span v-if="src.visibility === 'internal'" class="badge badge-warn">Interno</span>
          </div>
          <div style="font-size: 0.76rem; color: var(--text-muted); margin: 0.25rem 0">
            {{ src.doc }} ({{ src.source_type }}) · sim {{ (src.cosine_sim * 100).toFixed(0) }}%
          </div>
          <p style="margin: 0.35rem 0; font-size: 0.83rem">{{ src.snippet }}</p>

          <div v-if="src.images.length > 0" class="source-images">
            <a
              v-for="img in src.images"
              :key="img.url"
              :href="img.url"
              target="_blank"
              rel="noopener noreferrer"
              class="img-thumb-link"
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
      <div class="card modal-content">
        <div style="display: flex; justify-content: space-between; align-items: start; gap: 1rem">
          <div>
            <h3 style="margin: 0">
              {{ fullChunkModal.doc_title }}
              <template v-if="fullChunkModal.heading_path">
                &gt; {{ fullChunkModal.heading_path }}
              </template>
            </h3>
            <small style="color: var(--text-muted)">
              {{ fullChunkModal.doc_key }} · Chunk #{{ fullChunkModal.ordinal }} ·
              {{ fullChunkModal.visibility }}
            </small>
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
.chat-grid {
  display: grid;
  grid-template-columns: 1fr 360px;
  gap: 1rem;
  height: calc(100vh - 62px);
}
@media (max-width: 960px) {
  .chat-grid {
    grid-template-columns: 1fr;
    height: auto;
  }
}
.chat-main {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.chat-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding-bottom: 0.75rem;
  border-bottom: 1px solid var(--border);
  flex-wrap: wrap;
  gap: 0.5rem;
}
.messages-scroll {
  flex: 1;
  overflow-y: auto;
  padding: 1rem 0.25rem;
  display: flex;
  flex-direction: column;
  gap: 0.9rem;
}
.empty-state {
  margin: auto;
  text-align: center;
  color: var(--text-muted);
  padding: 2rem;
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
  max-width: 84%;
  padding: 0.75rem 1rem;
  border-radius: 12px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.msg-user .msg-bubble {
  background: var(--primary);
  color: #fff;
  border-color: var(--primary);
}
.msg-markdown :deep(p) {
  margin: 0.35rem 0;
}
.msg-markdown :deep(p:first-child) {
  margin-top: 0;
}
.msg-markdown :deep(p:last-child) {
  margin-bottom: 0;
}
.status-line {
  font-size: 0.82rem;
  color: var(--text-muted);
  margin-bottom: 0.35rem;
}
.abstention-hint {
  margin-top: 0.5rem;
  font-size: 0.8rem;
  color: var(--text-muted);
}
.msg-footer {
  margin-top: 0.65rem;
  padding-top: 0.45rem;
  border-top: 1px solid var(--border);
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem;
}
.feedback-btns {
  display: flex;
  gap: 0.35rem;
}
.active-fb {
  border-color: var(--success);
  background: var(--success-soft);
}
.active-fb-neg {
  border-color: var(--danger);
  background: var(--danger-soft);
}
.metrics-meta {
  font-size: 0.75rem;
  color: var(--text-muted);
}
.chat-input-bar {
  display: flex;
  gap: 0.6rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border);
  align-items: flex-end;
}
.sources-aside {
  overflow-y: auto;
}
.sources-list {
  display: flex;
  flex-direction: column;
  gap: 0.7rem;
}
.source-card {
  padding: 0.7rem;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
}
.source-card.highlighted {
  border-color: var(--primary);
  box-shadow: 0 0 0 2px var(--primary-soft);
}
.source-top {
  display: flex;
  align-items: center;
  gap: 0.45rem;
}
.source-images {
  display: flex;
  gap: 0.4rem;
  flex-wrap: wrap;
  margin: 0.4rem 0;
}
.img-thumb {
  max-height: 64px;
  border-radius: 6px;
  border: 1px solid var(--border);
}
.modal-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1rem;
  z-index: 50;
}
.modal-content {
  max-width: 740px;
  width: 100%;
  max-height: 82vh;
  overflow-y: auto;
}
.chunk-full-pre {
  white-space: pre-wrap;
  background: var(--surface-alt);
  padding: 0.85rem;
  border-radius: 8px;
  font-size: 0.86rem;
  margin-top: 0.85rem;
}
</style>
