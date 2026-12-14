<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { apiFetch } from "../api/http";
import { useAuthStore } from "../stores/auth";
import type { DocumentOut, ProjectOut, ReindexStatusOut } from "../types/api";

const auth = useAuthStore();
const router = useRouter();

const projects = ref<ProjectOut[]>([]);
const selectedProject = ref<ProjectOut | null>(null);
const documents = ref<DocumentOut[]>([]);
const reindexStatus = ref<ReindexStatusOut | null>(null);

const showCreateModal = ref(false);
const newSlug = ref("");
const slugEdited = ref(false);
const newName = ref("");
const newDesc = ref("");
const errorMsg = ref("");
const infoMsg = ref("");

function toSlug(text: string): string {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

watch(newName, (val) => {
  if (!slugEdited.value) {
    newSlug.value = toSlug(val);
  }
});

function openProjectInChat(slug: string): void {
  auth.setActiveProject(slug);
  void router.push({ name: "chat" });
}

function openCreateModal(): void {
  newName.value = "";
  newSlug.value = "";
  slugEdited.value = false;
  newDesc.value = "";
  errorMsg.value = "";
  showCreateModal.value = true;
}

async function loadProjects(): Promise<void> {
  projects.value = await apiFetch<ProjectOut[]>("/api/projects");
  await auth.fetchMe();
  if (!selectedProject.value && projects.value[0]) {
    await selectProject(projects.value[0]);
  } else if (selectedProject.value) {
    const refreshed = projects.value.find((p) => p.slug === selectedProject.value?.slug);
    if (refreshed) await selectProject(refreshed);
  }
}

async function selectProject(p: ProjectOut): Promise<void> {
  selectedProject.value = p;
  documents.value = await apiFetch<DocumentOut[]>(`/api/projects/${p.slug}/documents`);
  reindexStatus.value = await apiFetch<ReindexStatusOut>(
    `/api/projects/${p.slug}/reindex/status`,
  );
}

async function createProject(): Promise<void> {
  errorMsg.value = "";
  infoMsg.value = "";
  try {
    const created = await apiFetch<ProjectOut>("/api/projects", {
      method: "POST",
      body: JSON.stringify({
        slug: newSlug.value.trim(),
        name: newName.value.trim(),
        description: newDesc.value.trim(),
      }),
    });
    showCreateModal.value = false;
    infoMsg.value = `Projeto "${created.name}" criado. Configure a origem e sincronize os documentos.`;
    await loadProjects();
    await selectProject(created);
  } catch (err) {
    errorMsg.value = (err as Error).message;
  }
}

async function triggerReindex(force: boolean): Promise<void> {
  if (!selectedProject.value) return;
  const slug = selectedProject.value.slug;
  errorMsg.value = "";
  try {
    reindexStatus.value = await apiFetch<ReindexStatusOut>(
      `/api/projects/${slug}/reindex?force=${force ? "true" : "false"}`,
      { method: "POST" },
    );
    const timer = setInterval(async () => {
      if (!selectedProject.value || selectedProject.value.slug !== slug) {
        clearInterval(timer);
        return;
      }
      const st = await apiFetch<ReindexStatusOut>(`/api/projects/${slug}/reindex/status`);
      reindexStatus.value = st;
      if (st.status !== "running") {
        clearInterval(timer);
        await loadProjects();
      }
    }, 1500);
  } catch (err) {
    errorMsg.value = (err as Error).message;
  }
}

async function removeProject(p: ProjectOut): Promise<void> {
  if (!window.confirm(`Tem certeza que deseja excluir o projeto "${p.name}" e seus documentos?`)) {
    return;
  }
  errorMsg.value = "";
  try {
    await apiFetch<{ ok: boolean }>(`/api/projects/${p.slug}`, { method: "DELETE" });
    selectedProject.value = null;
    documents.value = [];
    infoMsg.value = `Projeto "${p.name}" excluído.`;
    await loadProjects();
  } catch (err) {
    errorMsg.value = (err as Error).message;
  }
}

onMounted(() => {
  void loadProjects();
});
</script>

<template>
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2 style="margin: 0">Projetos</h2>
        <p class="page-subtitle">Selecione um projeto para gerenciar origem e documentação indexada</p>
      </div>
      <button type="button" class="btn" @click="openCreateModal">
        + Novo projeto
      </button>
    </div>

    <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="alert-success" style="margin-bottom: 1rem">{{ infoMsg }}</div>

    <!-- CARDS DE PROJETOS -->
    <section class="projects-cards">
      <button
        v-for="p in projects"
        :key="p.slug"
        type="button"
        class="card card-interactive project-card"
        :class="{ active: selectedProject?.slug === p.slug }"
        @click="selectProject(p)"
      >
        <div class="project-card-top">
          <strong class="project-card-title">{{ p.name }}</strong>
          <span class="badge badge-primary">{{ p.source_kind.toUpperCase() }}</span>
        </div>
        <code class="field-hint">{{ p.slug }}</code>
        <div class="project-card-stats tabular-nums">
          <span><strong>{{ p.public_docs_count }}</strong> públicos</span>
          <span><strong>{{ p.internal_docs_count }}</strong> internos</span>
        </div>
      </button>

      <button type="button" class="card project-card-add" @click="openCreateModal">
        <strong>+ Novo projeto</strong>
        <span class="field-hint">Cadastrar base de documentação</span>
      </button>
    </section>

    <!-- DETALHES DO PROJETO SELECIONADO -->
    <section v-if="selectedProject" class="card" style="margin-top: 1.25rem">
      <div class="detail-header">
        <div>
          <div style="display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap">
            <h3 style="margin: 0">{{ selectedProject.name }}</h3>
            <span class="badge badge-primary">{{ selectedProject.source_kind.toUpperCase() }}</span>
          </div>
          <span class="field-hint"><code>{{ selectedProject.slug }}</code></span>
        </div>

        <div class="detail-actions">
          <RouterLink
            v-if="auth.canRotateSecrets"
            :to="`/admin/settings?tab=storage&project=${selectedProject.slug}`"
            class="btn-ghost"
          >
            Configurar origem
          </RouterLink>
          <button
            type="button"
            class="btn"
            :disabled="reindexStatus?.status === 'running'"
            @click="triggerReindex(false)"
          >
            {{ reindexStatus?.status === "running" ? "Indexando..." : "Sincronizar" }}
          </button>
          <button
            type="button"
            class="btn-ghost"
            :disabled="reindexStatus?.status === 'running'"
            @click="triggerReindex(true)"
          >
            Reindexar tudo
          </button>
          <button
            v-if="auth.canDeleteProjects"
            type="button"
            class="btn-danger"
            @click="removeProject(selectedProject)"
          >
            Excluir
          </button>
        </div>
      </div>

      <div v-if="documents.length === 0" class="steps-guide">
        <div class="step-item done">
          <span class="step-num">1</span>
          <div>
            <strong>Projeto criado</strong>
            <div class="field-hint">Estrutura inicial pronta.</div>
          </div>
        </div>
        <div class="step-item active">
          <span class="step-num">2</span>
          <div>
            <strong>Origem ({{ selectedProject.source_kind.toUpperCase() }})</strong>
            <div class="field-hint">
              Aponte a pasta local ou bucket.
              <RouterLink
                v-if="auth.canRotateSecrets"
                :to="`/admin/settings?tab=storage&project=${selectedProject.slug}`"
                style="color: var(--primary); font-weight: 500"
              >
                Configurar agora
              </RouterLink>
            </div>
          </div>
        </div>
        <div class="step-item">
          <span class="step-num">3</span>
          <div>
            <strong>Sincronizar e consultar</strong>
            <div class="field-hint">Clique em "Sincronizar" para indexar os arquivos.</div>
          </div>
        </div>
      </div>

      <div v-if="reindexStatus && reindexStatus.status !== 'idle'" class="status-banner">
        Indexação: <strong>{{ reindexStatus.status }}</strong>
        <template v-if="reindexStatus.status === 'completed'">
          — {{ reindexStatus.ingested_docs }} documento(s) atualizado(s), {{ reindexStatus.total_chunks }} trechos.
          <button
            type="button"
            class="btn-ghost btn-sm"
            style="margin-left: 0.6rem"
            @click="openProjectInChat(selectedProject.slug)"
          >
            Abrir no Chat
          </button>
        </template>
        <template v-if="reindexStatus.error">
          — <span style="color: var(--danger)">{{ reindexStatus.error }}</span>
        </template>
      </div>

      <h4 style="margin: 1.35rem 0 0.7rem">Documentos indexados ({{ documents.length }})</h4>
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Documento</th>
              <th>Formato</th>
              <th>Visibilidade</th>
              <th>Trechos</th>
              <th>Atualizado em</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="documents.length === 0">
              <td colspan="5" style="color: var(--text-muted)">
                Nenhum documento indexado ainda.
              </td>
            </tr>
            <tr v-for="doc in documents" :key="doc.id">
              <td>
                <strong>{{ doc.title }}</strong>
                <div class="field-hint">{{ doc.source_path }}</div>
              </td>
              <td><code>{{ doc.source_type }}</code></td>
              <td>
                <span
                  class="badge"
                  :class="doc.visibility === 'internal' ? 'badge-warn' : 'badge-success'"
                >
                  {{ doc.visibility === "internal" ? "Interno" : "Público" }}
                </span>
              </td>
              <td class="tabular-nums">{{ doc.chunk_count }}</td>
              <td class="field-hint tabular-nums">
                {{ new Date(doc.ingested_at).toLocaleString("pt-BR") }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- MODAL CARD DE CADASTRO DE PROJETO -->
    <div v-if="showCreateModal" class="modal-backdrop" @click.self="showCreateModal = false">
      <form class="modal-card" @submit.prevent="createProject">
        <div class="modal-header">
          <div>
            <h3 style="margin: 0">Novo projeto</h3>
            <span class="field-hint">Crie um espaço isolado para sua documentação</span>
          </div>
          <button type="button" class="btn-ghost btn-sm" @click="showCreateModal = false">
            Fechar
          </button>
        </div>

        <div style="display: flex; flex-direction: column; gap: 0.9rem">
          <label class="lbl">
            Nome do projeto
            <input v-model="newName" class="input" placeholder="ERP Financeiro" required autofocus />
          </label>
          <label class="lbl">
            Identificador (slug)
            <input
              v-model="newSlug"
              class="input"
              placeholder="erp-financeiro"
              pattern="^[a-z0-9][a-z0-9-]*$"
              required
              @input="slugEdited = true"
            />
            <span class="field-hint">Gerado automaticamente a partir do nome.</span>
          </label>
          <label class="lbl">
            Descrição
            <input v-model="newDesc" class="input" placeholder="Opcional" />
          </label>
        </div>

        <div style="display: flex; justify-content: flex-end; gap: 0.6rem; margin-top: 1.35rem">
          <button type="button" class="btn-ghost" @click="showCreateModal = false">
            Cancelar
          </button>
          <button type="submit" class="btn">Criar projeto</button>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.projects-cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
  gap: 0.95rem;
}
.project-card {
  text-align: left;
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  padding: 1.1rem;
}
.project-card-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 0.5rem;
}
.project-card-title {
  font-size: 0.95rem;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.project-card-stats {
  display: flex;
  gap: 0.85rem;
  margin-top: 0.35rem;
  padding-top: 0.55rem;
  border-top: 1px solid var(--border);
  font-size: 0.8rem;
  color: var(--text-muted);
}
.project-card-stats strong {
  color: var(--text);
}
.project-card-add {
  border-style: dashed;
  background: transparent;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.25rem;
  cursor: pointer;
  color: var(--text-secondary);
  transition: border-color 150ms ease, background-color 150ms ease;
}
.project-card-add:hover {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
}
.detail-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 0.85rem;
}
.detail-actions {
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.steps-guide {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 0.85rem;
  margin-top: 1.1rem;
  padding: 1rem;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.step-item {
  display: flex;
  gap: 0.7rem;
  align-items: flex-start;
}
.step-num {
  width: 24px;
  height: 24px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 0.76rem;
  font-weight: 700;
  flex-shrink: 0;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  color: var(--text-muted);
}
.step-item.done .step-num {
  background: var(--success-soft);
  border-color: transparent;
  color: var(--success);
}
.step-item.active .step-num {
  background: var(--primary);
  border-color: transparent;
  color: #ffffff;
}
.status-banner {
  margin-top: 1rem;
  padding: 0.75rem 1rem;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.86rem;
}
</style>
