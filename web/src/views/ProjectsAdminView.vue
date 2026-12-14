<script setup lang="ts">
import { onMounted, ref } from "vue";
import { apiFetch } from "../api/http";
import { useAuthStore } from "../stores/auth";
import type { DocumentOut, ProjectOut, ReindexStatusOut } from "../types/api";

const auth = useAuthStore();

const projects = ref<ProjectOut[]>([]);
const selectedProject = ref<ProjectOut | null>(null);
const documents = ref<DocumentOut[]>([]);
const reindexStatus = ref<ReindexStatusOut | null>(null);

const newSlug = ref("");
const newName = ref("");
const newDesc = ref("");
const errorMsg = ref("");
const infoMsg = ref("");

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
    newSlug.value = "";
    newName.value = "";
    newDesc.value = "";
    infoMsg.value = `Projeto "${created.name}" criado com sucesso.`;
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
    <h2 style="margin-top: 0">Gestão de Projetos e Documentação</h2>

    <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="alert-success" style="margin-bottom: 1rem">{{ infoMsg }}</div>

    <div class="projects-grid">
      <section class="card">
        <h3 style="margin-top: 0">Novo Projeto</h3>
        <form style="display: flex; flex-direction: column; gap: 0.7rem" @submit.prevent="createProject">
          <input
            v-model="newSlug"
            class="input"
            placeholder="slug-do-projeto (ex.: erp-financeiro)"
            pattern="^[a-z0-9][a-z0-9-]*$"
            required
          />
          <input v-model="newName" class="input" placeholder="Nome exibido do projeto" required />
          <input v-model="newDesc" class="input" placeholder="Descrição curta (opcional)" />
          <button type="submit" class="btn">Criar projeto</button>
        </form>

        <hr style="border: none; border-top: 1px solid var(--border); margin: 1.2rem 0" />

        <h3 style="margin-top: 0">Projetos Cadastrados</h3>
        <div style="display: flex; flex-direction: column; gap: 0.55rem">
          <div
            v-for="p in projects"
            :key="p.slug"
            class="proj-item"
            :class="{ active: selectedProject?.slug === p.slug }"
            @click="selectProject(p)"
          >
            <div>
              <strong>{{ p.name }}</strong>
              <div style="font-size: 0.8rem; color: var(--text-muted)">
                <code>{{ p.slug }}</code> · {{ p.public_docs_count }} públicos /
                {{ p.internal_docs_count }} internos
              </div>
            </div>
            <span class="badge badge-primary">{{ p.source_kind.toUpperCase() }}</span>
          </div>
        </div>
      </section>

      <section class="card">
        <template v-if="selectedProject">
          <div style="display: flex; justify-content: space-between; align-items: start; flex-wrap: wrap; gap: 0.75rem">
            <div>
              <h3 style="margin: 0">{{ selectedProject.name }}</h3>
              <small style="color: var(--text-muted)">
                Slug: <code>{{ selectedProject.slug }}</code> · Origem:
                <strong>{{ selectedProject.source_kind.toUpperCase() }}</strong>
                <RouterLink
                  v-if="auth.canRotateSecrets"
                  :to="`/admin/settings?tab=storage&project=${selectedProject.slug}`"
                  style="margin-left: 0.5rem; color: var(--primary)"
                >
                  Configurar origem (Local/Nuvem)
                </RouterLink>
              </small>
            </div>

            <div style="display: flex; gap: 0.5rem; flex-wrap: wrap">
              <button
                type="button"
                class="btn"
                :disabled="reindexStatus?.status === 'running'"
                @click="triggerReindex(false)"
              >
                {{ reindexStatus?.status === "running" ? "Indexando..." : "Sincronizar e Reindexar" }}
              </button>
              <button
                type="button"
                class="btn-ghost"
                :disabled="reindexStatus?.status === 'running'"
                @click="triggerReindex(true)"
              >
                Forçar tudo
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

          <div
            v-if="reindexStatus && reindexStatus.status !== 'idle'"
            style="margin-top: 0.85rem; padding: 0.65rem; border-radius: 8px; background: var(--surface-alt); font-size: 0.86rem"
          >
            Estado da indexação: <strong>{{ reindexStatus.status }}</strong>
            <template v-if="reindexStatus.status === 'completed'">
              — {{ reindexStatus.ingested_docs }} doc(s) atualizados ({{ reindexStatus.total_chunks }} chunks).
            </template>
            <template v-if="reindexStatus.error">
              — <span style="color: var(--danger)">{{ reindexStatus.error }}</span>
            </template>
          </div>

          <h4 style="margin: 1.2rem 0 0.6rem">Documentos Indexados ({{ documents.length }})</h4>
          <table class="table">
            <thead>
              <tr>
                <th>Título / Chave</th>
                <th>Tipo</th>
                <th>Visibilidade</th>
                <th>Chunks</th>
                <th>Indexado em</th>
              </tr>
            </thead>
            <tbody>
              <tr v-if="documents.length === 0">
                <td colspan="5" style="color: var(--text-muted)">
                  Nenhum documento indexado ainda neste projeto.
                </td>
              </tr>
              <tr v-for="doc in documents" :key="doc.id">
                <td>
                  <strong>{{ doc.title }}</strong>
                  <div style="font-size: 0.78rem; color: var(--text-muted)">{{ doc.source_path }}</div>
                </td>
                <td><code>{{ doc.source_type }}</code></td>
                <td>
                  <span
                    class="badge"
                    :class="doc.visibility === 'internal' ? 'badge-warn' : 'badge-success'"
                  >
                    {{ doc.visibility === "internal" ? "Interno (Suporte)" : "Público (Cliente)" }}
                  </span>
                </td>
                <td>{{ doc.chunk_count }}</td>
                <td style="font-size: 0.82rem">
                  {{ new Date(doc.ingested_at).toLocaleString("pt-BR") }}
                </td>
              </tr>
            </tbody>
          </table>
        </template>
        <div v-else style="color: var(--text-muted)">Selecione um projeto ao lado.</div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.projects-grid {
  display: grid;
  grid-template-columns: 340px 1fr;
  gap: 1rem;
}
@media (max-width: 900px) {
  .projects-grid {
    grid-template-columns: 1fr;
  }
}
.proj-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0.65rem 0.75rem;
  border-radius: 8px;
  border: 1px solid var(--border);
  cursor: pointer;
}
.proj-item.active {
  border-color: var(--primary);
  background: var(--primary-soft);
}
</style>
