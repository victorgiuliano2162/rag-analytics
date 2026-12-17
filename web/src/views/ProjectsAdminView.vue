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
  <div class="max-w-7xl mx-auto px-4 lg:px-8 py-7 space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold m-0">Projetos</h2>
        <p class="text-sm text-[#64748B] dark:text-[#94A3B8] mt-1 mb-0">
          Selecione um projeto para gerenciar origem e documentação indexada
        </p>
      </div>
      <button type="button" class="ui-btn" @click="openCreateModal">
        + Novo projeto
      </button>
    </div>

    <div v-if="errorMsg" class="ui-alert-error">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="ui-alert-success">{{ infoMsg }}</div>

    <!-- CARDS DE PROJETOS -->
    <section class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
      <button
        v-for="p in projects"
        :key="p.slug"
        type="button"
        class="ui-card p-5 text-left flex flex-col gap-2 transition cursor-pointer hover:border-[#2563EB]/60"
        :class="
          selectedProject?.slug === p.slug
            ? '!border-[#2563EB] dark:!border-[#3B82F6] ring-2 ring-[#2563EB]/15'
            : ''
        "
        @click="selectProject(p)"
      >
        <div class="flex items-center justify-between gap-2 w-full">
          <strong class="text-[15px] font-semibold text-[#1B2559] dark:text-[#F8FAFC] truncate">
            {{ p.name }}
          </strong>
          <span class="ui-badge ui-badge-primary shrink-0">{{ p.source_kind.toUpperCase() }}</span>
        </div>
        <code class="text-xs text-[#64748B] dark:text-[#94A3B8] truncate">{{ p.slug }}</code>
        <div
          class="flex items-center gap-4 mt-2 pt-3 border-t border-[#E2E8F0] dark:border-[#1E293B] text-xs text-[#64748B] dark:text-[#94A3B8] tabular-nums w-full"
        >
          <span>
            <strong class="text-[#1B2559] dark:text-[#F8FAFC]">{{ p.public_docs_count }}</strong> públicos
          </span>
          <span>
            <strong class="text-[#1B2559] dark:text-[#F8FAFC]">{{ p.internal_docs_count }}</strong> internos
          </span>
        </div>
      </button>

      <button
        type="button"
        class="rounded-2xl border-2 border-dashed border-[#CBD5E1] dark:border-[#26334D] p-5 flex flex-col items-center justify-center gap-1.5 text-center text-[#475569] dark:text-[#94A3B8] hover:border-[#2563EB] hover:text-[#2563EB] hover:bg-[#EFF6FF]/60 dark:hover:bg-[#2563EB]/10 transition cursor-pointer min-h-[126px]"
        @click="openCreateModal"
      >
        <strong class="text-sm font-semibold">+ Novo projeto</strong>
        <span class="text-xs">Cadastrar base de documentação</span>
      </button>
    </section>

    <!-- DETALHES DO PROJETO SELECIONADO -->
    <section v-if="selectedProject" class="ui-card p-6 space-y-5">
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div class="flex items-center gap-2.5 flex-wrap">
            <h3 class="text-xl font-bold m-0">{{ selectedProject.name }}</h3>
            <span class="ui-badge ui-badge-primary">{{ selectedProject.source_kind.toUpperCase() }}</span>
          </div>
          <code class="text-xs text-[#64748B] dark:text-[#94A3B8] mt-1 inline-block">
            {{ selectedProject.slug }}
          </code>
        </div>

        <div class="flex flex-wrap items-center gap-2">
          <RouterLink
            v-if="auth.canRotateSecrets"
            :to="`/admin/settings?tab=storage&project=${selectedProject.slug}`"
            class="ui-btn-secondary no-underline"
          >
            Configurar origem
          </RouterLink>
          <button
            type="button"
            class="ui-btn"
            :disabled="reindexStatus?.status === 'running'"
            @click="triggerReindex(false)"
          >
            {{ reindexStatus?.status === "running" ? "Indexando..." : "Sincronizar" }}
          </button>
          <button
            type="button"
            class="ui-btn-secondary"
            :disabled="reindexStatus?.status === 'running'"
            @click="triggerReindex(true)"
          >
            Reindexar tudo
          </button>
          <button
            v-if="auth.canDeleteProjects"
            type="button"
            class="ui-btn-danger"
            @click="removeProject(selectedProject)"
          >
            Excluir
          </button>
        </div>
      </div>

      <div
        v-if="documents.length === 0"
        class="grid grid-cols-1 md:grid-cols-3 gap-4 p-4 rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A]"
      >
        <div class="flex items-start gap-3">
          <span
            class="w-6 h-6 rounded-full bg-[#ECFDF5] dark:bg-[#059669]/20 text-[#059669] dark:text-[#34D399] text-xs font-bold flex items-center justify-center shrink-0"
          >
            1
          </span>
          <div>
            <strong class="text-sm block">Projeto criado</strong>
            <div class="text-xs text-[#64748B] dark:text-[#94A3B8]">Estrutura inicial pronta.</div>
          </div>
        </div>
        <div class="flex items-start gap-3">
          <span
            class="w-6 h-6 rounded-full bg-[#2563EB] text-white text-xs font-bold flex items-center justify-center shrink-0"
          >
            2
          </span>
          <div>
            <strong class="text-sm block">Origem ({{ selectedProject.source_kind.toUpperCase() }})</strong>
            <div class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Aponte a pasta local ou bucket.
              <RouterLink
                v-if="auth.canRotateSecrets"
                :to="`/admin/settings?tab=storage&project=${selectedProject.slug}`"
                class="text-[#2563EB] dark:text-[#60A5FA] font-medium hover:underline"
              >
                Configurar agora
              </RouterLink>
            </div>
          </div>
        </div>
        <div class="flex items-start gap-3">
          <span
            class="w-6 h-6 rounded-full bg-white dark:bg-[#151E31] border border-[#CBD5E1] dark:border-[#26334D] text-[#64748B] text-xs font-bold flex items-center justify-center shrink-0"
          >
            3
          </span>
          <div>
            <strong class="text-sm block">Sincronizar e consultar</strong>
            <div class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Clique em "Sincronizar" para indexar os arquivos.
            </div>
          </div>
        </div>
      </div>

      <div
        v-if="reindexStatus && reindexStatus.status !== 'idle'"
        class="rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A] px-4 py-3 text-sm"
      >
        Indexação: <strong>{{ reindexStatus.status }}</strong>
        <template v-if="reindexStatus.status === 'completed'">
          — {{ reindexStatus.ingested_docs }} documento(s) atualizado(s), {{ reindexStatus.total_chunks }} trechos.
          <button
            type="button"
            class="ui-btn-ghost ui-btn-sm ml-2"
            @click="openProjectInChat(selectedProject.slug)"
          >
            Abrir no Chat
          </button>
        </template>
        <template v-if="reindexStatus.error">
          — <span class="text-[#DC2626] dark:text-[#F87171]">{{ reindexStatus.error }}</span>
        </template>
      </div>

      <div>
        <h4 class="text-sm font-semibold m-0 mb-3">Documentos indexados ({{ documents.length }})</h4>
        <div class="overflow-x-auto rounded-xl border border-[#E2E8F0] dark:border-[#1E293B]">
          <table class="w-full text-left border-collapse text-sm">
            <thead>
              <tr
                class="border-b border-[#E2E8F0] dark:border-[#1E293B] bg-[#F8FAFC] dark:bg-[#151E31] text-xs font-semibold uppercase tracking-wider text-[#64748B] dark:text-[#94A3B8]"
              >
                <th class="px-4 py-3">Documento</th>
                <th class="px-4 py-3">Formato</th>
                <th class="px-4 py-3">Visibilidade</th>
                <th class="px-4 py-3">Trechos</th>
                <th class="px-4 py-3">Atualizado em</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-[#E2E8F0] dark:divide-[#1E293B]">
              <tr v-if="documents.length === 0">
                <td colspan="5" class="px-4 py-6 text-center text-[#64748B] dark:text-[#94A3B8]">
                  Nenhum documento indexado ainda.
                </td>
              </tr>
              <tr
                v-for="doc in documents"
                :key="doc.id"
                class="hover:bg-[#F8FAFC]/80 dark:hover:bg-[#151E31]/60 transition"
              >
                <td class="px-4 py-3">
                  <strong class="font-medium text-[#1B2559] dark:text-[#F8FAFC]">
                    {{ doc.title }}
                  </strong>
                  <div class="text-xs text-[#64748B] dark:text-[#94A3B8]">{{ doc.source_path }}</div>
                </td>
                <td class="px-4 py-3"><code class="text-xs">{{ doc.source_type }}</code></td>
                <td class="px-4 py-3">
                  <span
                    class="ui-badge"
                    :class="doc.visibility === 'internal' ? 'ui-badge-warn' : 'ui-badge-success'"
                  >
                    {{ doc.visibility === "internal" ? "Interno" : "Público" }}
                  </span>
                </td>
                <td class="px-4 py-3 tabular-nums">{{ doc.chunk_count }}</td>
                <td class="px-4 py-3 text-xs text-[#64748B] dark:text-[#94A3B8] tabular-nums">
                  {{ new Date(doc.ingested_at).toLocaleString("pt-BR") }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- MODAL CARD DE CADASTRO DE PROJETO -->
    <div v-if="showCreateModal" class="ui-modal-backdrop" @click.self="showCreateModal = false">
      <form class="ui-modal-card" @submit.prevent="createProject">
        <div
          class="flex items-start justify-between gap-4 pb-4 mb-5 border-b border-[#E2E8F0] dark:border-[#1E293B]"
        >
          <div>
            <h3 class="text-lg font-semibold m-0">Novo projeto</h3>
            <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Crie um espaço isolado para sua documentação
            </span>
          </div>
          <button type="button" class="ui-btn-ghost ui-btn-sm" @click="showCreateModal = false">
            Fechar
          </button>
        </div>

        <div class="space-y-4">
          <label class="ui-label">
            Nome do projeto
            <input v-model="newName" class="ui-input" placeholder="ERP Financeiro" required autofocus />
          </label>
          <label class="ui-label">
            Identificador (slug)
            <input
              v-model="newSlug"
              class="ui-input"
              placeholder="erp-financeiro"
              pattern="^[a-z0-9][a-z0-9-]*$"
              required
              @input="slugEdited = true"
            />
            <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Gerado automaticamente a partir do nome.
            </span>
          </label>
          <label class="ui-label">
            Descrição
            <input v-model="newDesc" class="ui-input" placeholder="Opcional" />
          </label>
        </div>

        <div class="flex justify-end gap-2.5 mt-6 pt-4 border-t border-[#E2E8F0] dark:border-[#1E293B]">
          <button type="button" class="ui-btn-ghost" @click="showCreateModal = false">
            Cancelar
          </button>
          <button type="submit" class="ui-btn">Criar projeto</button>
        </div>
      </form>
    </div>
  </div>
</template>
