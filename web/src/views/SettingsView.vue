<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { apiFetch } from "../api/http";
import type {
  AuditLogOut,
  GeminiSettingsOut,
  ProjectOut,
  ProjectSourceOut,
  SourceKind,
} from "../types/api";

const route = useRoute();

type TabName = "gemini" | "storage" | "audit";
const activeTab = ref<TabName>(
  route.query.tab === "storage"
    ? "storage"
    : route.query.tab === "audit"
      ? "audit"
      : "gemini",
);

const errorMsg = ref("");
const infoMsg = ref("");

interface GeminiModelOption {
  id: string;
  display_name: string;
}

// --- Aba 1: Gemini ---
const geminiStatus = ref<GeminiSettingsOut | null>(null);
const newGeminiKey = ref("");
const geminiModel = ref("gemini-2.5-flash");
const geminiModels = ref<GeminiModelOption[]>([]);
const loadingModels = ref(false);
const modelsHint = ref("");
const validateGemini = ref(true);
const busyGemini = ref(false);
let keyDebounceTimer: ReturnType<typeof setTimeout> | null = null;

// --- Aba 2: Origem dos Documentos (Local / Nuvem) ---
const projects = ref<ProjectOut[]>([]);
const selectedProjectSlug = ref<string>(
  typeof route.query.project === "string" ? route.query.project : "",
);
const sourceStatus = ref<ProjectSourceOut | null>(null);
const sourceKind = ref<SourceKind>("local");
const localPath = ref("");
const s3Bucket = ref("");
const s3Prefix = ref("");
const s3Region = ref("us-east-1");
const s3Endpoint = ref("");
const s3AccessKey = ref("");
const s3SecretKey = ref("");
const gcsBucket = ref("");
const gcsPrefix = ref("");
const gcsServiceAccountJson = ref("");
const busySource = ref(false);

// --- Aba 3: Auditoria ---
const auditLogs = ref<AuditLogOut[]>([]);

async function fetchGeminiModels(explicitKey?: string): Promise<void> {
  const keyToUse = (explicitKey ?? newGeminiKey.value).trim();
  if (!keyToUse && !geminiStatus.value?.configured) {
    geminiModels.value = [];
    modelsHint.value = "";
    return;
  }
  loadingModels.value = true;
  modelsHint.value = "";
  try {
    const res = await apiFetch<{ ok: boolean; models: GeminiModelOption[]; message: string }>(
      "/api/admin/settings/gemini/models",
      {
        method: "POST",
        body: JSON.stringify({ api_key: keyToUse || null }),
      },
    );
    if (res.ok && res.models.length > 0) {
      geminiModels.value = res.models;
      modelsHint.value = `${res.models.length} modelos disponíveis na API do Google.`;
      if (!res.models.some((m) => m.id === geminiModel.value) && res.models[0]) {
        const preferred = res.models.find((m) => m.id === "gemini-2.5-flash") ?? res.models[0];
        geminiModel.value = preferred.id;
      }
    } else {
      modelsHint.value = res.message || "Não foi possível listar modelos.";
    }
  } catch (err) {
    modelsHint.value = (err as Error).message;
  } finally {
    loadingModels.value = false;
  }
}

async function loadGemini(): Promise<void> {
  geminiStatus.value = await apiFetch<GeminiSettingsOut>("/api/admin/settings/gemini");
  geminiModel.value = geminiStatus.value.model;
  if (geminiStatus.value.configured) {
    void fetchGeminiModels("");
  }
}

async function testGeminiKey(): Promise<void> {
  errorMsg.value = "";
  infoMsg.value = "";
  busyGemini.value = true;
  try {
    const res = await apiFetch<{ ok: boolean; message: string }>(
      "/api/admin/settings/gemini/test",
      {
        method: "POST",
        body: JSON.stringify({
          api_key: newGeminiKey.value.trim(),
          model: geminiModel.value.trim(),
        }),
      },
    );
    if (res.ok) infoMsg.value = res.message;
    else errorMsg.value = res.message;
  } catch (err) {
    errorMsg.value = (err as Error).message;
  } finally {
    busyGemini.value = false;
  }
}

async function rotateGeminiKey(): Promise<void> {
  errorMsg.value = "";
  infoMsg.value = "";
  busyGemini.value = true;
  try {
    geminiStatus.value = await apiFetch<GeminiSettingsOut>("/api/admin/settings/gemini", {
      method: "PUT",
      body: JSON.stringify({
        api_key: newGeminiKey.value.trim(),
        model: geminiModel.value.trim(),
        validate_before_save: validateGemini.value,
      }),
    });
    newGeminiKey.value = "";
    infoMsg.value = "Chave do Gemini criptografada, salva e recarregada em memória!";
    await loadAudit();
  } catch (err) {
    errorMsg.value = (err as Error).message;
  } finally {
    busyGemini.value = false;
  }
}

async function loadProjectSource(): Promise<void> {
  if (!selectedProjectSlug.value) return;
  const st = await apiFetch<ProjectSourceOut>(
    `/api/projects/${selectedProjectSlug.value}/source`,
  );
  sourceStatus.value = st;
  sourceKind.value = st.source_kind;
  const cfg = st.source_config;
  localPath.value = String(cfg.path ?? selectedProjectSlug.value);
  s3Bucket.value = String(cfg.bucket ?? "");
  s3Prefix.value = String(cfg.prefix ?? "");
  s3Region.value = String(cfg.region ?? "us-east-1");
  s3Endpoint.value = String(cfg.endpoint_url ?? "");
  gcsBucket.value = String(cfg.bucket ?? "");
  gcsPrefix.value = String(cfg.prefix ?? "");
  s3AccessKey.value = "";
  s3SecretKey.value = "";
  gcsServiceAccountJson.value = "";
}

function buildSourcePayload(): Record<string, unknown> {
  if (sourceKind.value === "local") {
    return {
      source_kind: "local",
      source_config: { path: localPath.value.trim() || selectedProjectSlug.value },
      credentials: null,
    };
  }
  if (sourceKind.value === "s3") {
    const hasNewCreds = s3AccessKey.value.trim() || s3SecretKey.value.trim();
    return {
      source_kind: "s3",
      source_config: {
        bucket: s3Bucket.value.trim(),
        prefix: s3Prefix.value.trim(),
        region: s3Region.value.trim() || "us-east-1",
        endpoint_url: s3Endpoint.value.trim(),
      },
      credentials: hasNewCreds
        ? {
            access_key_id: s3AccessKey.value.trim(),
            secret_access_key: s3SecretKey.value.trim(),
          }
        : null,
    };
  }
  return {
    source_kind: "gcs",
    source_config: {
      bucket: gcsBucket.value.trim(),
      prefix: gcsPrefix.value.trim(),
    },
    credentials: gcsServiceAccountJson.value.trim()
      ? { service_account_json: gcsServiceAccountJson.value.trim() }
      : null,
  };
}

async function testSourceConnection(): Promise<void> {
  if (!selectedProjectSlug.value) return;
  errorMsg.value = "";
  infoMsg.value = "";
  busySource.value = true;
  try {
    const res = await apiFetch<{ ok: boolean; message: string }>(
      `/api/projects/${selectedProjectSlug.value}/source/test`,
      {
        method: "POST",
        body: JSON.stringify(buildSourcePayload()),
      },
    );
    if (res.ok) infoMsg.value = res.message;
    else errorMsg.value = res.message;
  } catch (err) {
    errorMsg.value = (err as Error).message;
  } finally {
    busySource.value = false;
  }
}

async function saveSourceConfig(): Promise<void> {
  if (!selectedProjectSlug.value) return;
  errorMsg.value = "";
  infoMsg.value = "";
  busySource.value = true;
  try {
    sourceStatus.value = await apiFetch<ProjectSourceOut>(
      `/api/projects/${selectedProjectSlug.value}/source`,
      {
        method: "PUT",
        body: JSON.stringify(buildSourcePayload()),
      },
    );
    s3AccessKey.value = "";
    s3SecretKey.value = "";
    gcsServiceAccountJson.value = "";
    infoMsg.value = "Origem dos documentos atualizada e credenciais protegidas com Fernet.";
    await loadAudit();
  } catch (err) {
    errorMsg.value = (err as Error).message;
  } finally {
    busySource.value = false;
  }
}

async function loadAudit(): Promise<void> {
  auditLogs.value = await apiFetch<AuditLogOut[]>("/api/admin/audit-logs?limit=50");
}

watch(newGeminiKey, (val) => {
  if (keyDebounceTimer) clearTimeout(keyDebounceTimer);
  const trimmed = val.trim();
  if (trimmed.length >= 20) {
    keyDebounceTimer = setTimeout(() => {
      void fetchGeminiModels(trimmed);
    }, 450);
  }
});

watch(selectedProjectSlug, () => {
  void loadProjectSource();
});

onMounted(async () => {
  projects.value = await apiFetch<ProjectOut[]>("/api/projects");
  if (!selectedProjectSlug.value && projects.value[0]) {
    selectedProjectSlug.value = projects.value[0].slug;
  }
  await Promise.all([loadGemini(), loadProjectSource(), loadAudit()]);
});
</script>

<template>
  <div class="max-w-6xl mx-auto px-4 lg:px-8 py-7 space-y-6">
    <div>
      <h2 class="text-2xl font-bold m-0">Configurações</h2>
      <p class="text-sm text-[#64748B] dark:text-[#94A3B8] mt-1 mb-0">
        Provedor de IA, armazenamento dos documentos e trilha de auditoria
      </p>
    </div>

    <div
      class="inline-flex rounded-xl border border-[#E2E8F0] dark:border-[#1E293B] bg-white dark:bg-[#111827] p-1 gap-1"
      role="tablist"
    >
      <button
        type="button"
        role="tab"
        class="px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer"
        :class="
          activeTab === 'gemini'
            ? 'bg-[#2563EB] text-white shadow-xs'
            : 'text-[#64748B] dark:text-[#94A3B8] hover:text-[#1B2559] dark:hover:text-[#F8FAFC]'
        "
        @click="activeTab = 'gemini'"
      >
        Provedor de IA
      </button>
      <button
        type="button"
        role="tab"
        class="px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer"
        :class="
          activeTab === 'storage'
            ? 'bg-[#2563EB] text-white shadow-xs'
            : 'text-[#64748B] dark:text-[#94A3B8] hover:text-[#1B2559] dark:hover:text-[#F8FAFC]'
        "
        @click="activeTab = 'storage'"
      >
        Origem dos arquivos
      </button>
      <button
        type="button"
        role="tab"
        class="px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer"
        :class="
          activeTab === 'audit'
            ? 'bg-[#2563EB] text-white shadow-xs'
            : 'text-[#64748B] dark:text-[#94A3B8] hover:text-[#1B2559] dark:hover:text-[#F8FAFC]'
        "
        @click="activeTab = 'audit'"
      >
        Auditoria
      </button>
    </div>

    <div v-if="errorMsg" class="ui-alert-error">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="ui-alert-success">{{ infoMsg }}</div>

    <!-- ABA 1: GEMINI -->
    <section v-if="activeTab === 'gemini'" class="ui-card p-6 max-w-3xl">
      <h3 class="text-lg font-semibold m-0">Chave da API Gemini</h3>
      <p class="text-xs text-[#64748B] dark:text-[#94A3B8] mt-1 mb-5">
        Armazenada de forma criptografada e aplicada imediatamente, sem reiniciar o servidor.
      </p>

      <div
        v-if="geminiStatus"
        class="rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A] p-4 space-y-1.5 text-sm mb-5"
      >
        <div class="flex items-center gap-2">
          <span class="text-[#64748B] dark:text-[#94A3B8]">Status:</span>
          <span
            class="ui-badge"
            :class="geminiStatus.configured ? 'ui-badge-success' : 'ui-badge-warn'"
          >
            {{
              geminiStatus.configured
                ? `Configurada (${geminiStatus.source === "db" ? "Banco" : "Ambiente"})`
                : "Não configurada"
            }}
          </span>
        </div>
        <div v-if="geminiStatus.key_hint">
          <span class="text-[#64748B] dark:text-[#94A3B8]">Chave ativa: </span>
          <code class="text-xs">{{ geminiStatus.key_hint }}</code>
        </div>
        <div>
          <span class="text-[#64748B] dark:text-[#94A3B8]">Modelo ativo: </span>
          <code class="text-xs">{{ geminiStatus.model }}</code>
        </div>
        <div v-if="geminiStatus.updated_at" class="text-xs text-[#64748B] dark:text-[#94A3B8]">
          Atualizada em {{ new Date(geminiStatus.updated_at).toLocaleString("pt-BR") }}
          <template v-if="geminiStatus.updated_by_email">
            por {{ geminiStatus.updated_by_email }}
          </template>
        </div>
      </div>

      <form class="space-y-4" @submit.prevent="rotateGeminiKey">
        <label class="ui-label">
          Nova chave de API
          <input
            v-model="newGeminiKey"
            type="password"
            class="ui-input"
            placeholder="AIza..."
            required
            autocomplete="off"
          />
        </label>

        <label class="ui-label">
          Modelo
          <div class="flex flex-wrap sm:flex-nowrap gap-2">
            <select
              v-if="geminiModels.length > 0"
              v-model="geminiModel"
              class="ui-select flex-1"
              required
            >
              <option
                v-if="geminiModel && !geminiModels.some((m) => m.id === geminiModel)"
                :value="geminiModel"
              >
                {{ geminiModel }} (atual)
              </option>
              <option v-for="m in geminiModels" :key="m.id" :value="m.id">
                {{ m.id }} — {{ m.display_name }}
              </option>
            </select>
            <input
              v-else
              v-model="geminiModel"
              class="ui-input flex-1"
              required
              placeholder="gemini-2.5-flash"
            />
            <button
              type="button"
              class="ui-btn-secondary shrink-0"
              :disabled="loadingModels || (!newGeminiKey.trim() && !geminiStatus?.configured)"
              @click="fetchGeminiModels()"
            >
              {{ loadingModels ? "Carregando..." : "Atualizar lista" }}
            </button>
          </div>
          <span v-if="modelsHint" class="text-xs text-[#64748B] dark:text-[#94A3B8]">
            {{ modelsHint }}
          </span>
        </label>

        <label class="flex items-center gap-2 text-sm text-[#334155] dark:text-[#CBD5E1] cursor-pointer">
          <input v-model="validateGemini" type="checkbox" class="rounded border-[#CBD5E1]" />
          Testar conexão antes de salvar
        </label>

        <div class="flex gap-2.5 pt-2">
          <button
            type="button"
            class="ui-btn-secondary"
            :disabled="busyGemini || !newGeminiKey.trim()"
            @click="testGeminiKey"
          >
            Testar chave
          </button>
          <button type="submit" class="ui-btn" :disabled="busyGemini || !newGeminiKey.trim()">
            Salvar chave
          </button>
        </div>
      </form>
    </section>

    <!-- ABA 2: ORIGEM DOS DOCUMENTOS (LOCAL / NUVEM) -->
    <section v-if="activeTab === 'storage'" class="ui-card p-6 max-w-3xl">
      <h3 class="text-lg font-semibold m-0">Origem dos documentos</h3>
      <p class="text-xs text-[#64748B] dark:text-[#94A3B8] mt-1 mb-5">
        Defina onde ficam os arquivos de cada projeto. Credenciais de nuvem são criptografadas ao salvar.
      </p>

      <label class="ui-label mb-4">
        Projeto
        <select v-model="selectedProjectSlug" class="ui-select">
          <option v-for="p in projects" :key="p.slug" :value="p.slug">
            {{ p.name }} ({{ p.slug }})
          </option>
        </select>
      </label>

      <div
        v-if="sourceStatus"
        class="rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A] p-4 space-y-1 text-sm mb-5"
      >
        <div>
          Origem atual: <strong>{{ sourceStatus.source_kind.toUpperCase() }}</strong>
        </div>
        <div v-if="sourceStatus.credentials_configured">
          Credenciais: <code class="text-xs">{{ sourceStatus.credentials_hint }}</code>
        </div>
      </div>

      <form class="space-y-4" @submit.prevent="saveSourceConfig">
        <div class="ui-label">
          <span>Tipo de armazenamento</span>
          <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
            <button
              type="button"
              class="rounded-xl border p-3.5 text-left transition cursor-pointer"
              :class="
                sourceKind === 'local'
                  ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20'
                  : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31]'
              "
              @click="sourceKind = 'local'"
            >
              <strong class="block text-sm text-[#1B2559] dark:text-[#F8FAFC]">Pasta Local</strong>
              <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">Diretório no servidor</span>
            </button>
            <button
              type="button"
              class="rounded-xl border p-3.5 text-left transition cursor-pointer"
              :class="
                sourceKind === 's3'
                  ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20'
                  : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31]'
              "
              @click="sourceKind = 's3'"
            >
              <strong class="block text-sm text-[#1B2559] dark:text-[#F8FAFC]">S3 / MinIO / R2</strong>
              <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">Bucket compatível S3</span>
            </button>
            <button
              type="button"
              class="rounded-xl border p-3.5 text-left transition cursor-pointer"
              :class="
                sourceKind === 'gcs'
                  ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20'
                  : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31]'
              "
              @click="sourceKind = 'gcs'"
            >
              <strong class="block text-sm text-[#1B2559] dark:text-[#F8FAFC]">Google Cloud</strong>
              <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">Bucket GCS</span>
            </button>
          </div>
        </div>

        <!-- Campos Local -->
        <template v-if="sourceKind === 'local'">
          <label class="ui-label">
            Subpasta do projeto
            <input v-model="localPath" class="ui-input" required placeholder="projeto-principal" />
            <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Caminho relativo ao diretório de documentos do servidor.
            </span>
          </label>
        </template>

        <!-- Campos S3 -->
        <template v-else-if="sourceKind === 's3'">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <label class="ui-label">
              Bucket
              <input v-model="s3Bucket" class="ui-input" required placeholder="meu-bucket-docs" />
            </label>
            <label class="ui-label">
              Prefixo / pasta
              <input v-model="s3Prefix" class="ui-input" placeholder="Opcional" />
            </label>
            <label class="ui-label">
              Região
              <input v-model="s3Region" class="ui-input" placeholder="us-east-1" />
            </label>
            <label class="ui-label">
              Endpoint customizado
              <input v-model="s3Endpoint" class="ui-input" placeholder="Opcional (MinIO / R2)" />
            </label>
          </div>

          <label class="ui-label">
            Access Key ID
            <input
              v-model="s3AccessKey"
              type="password"
              class="ui-input"
              autocomplete="off"
              :placeholder="
                sourceStatus?.credentials_configured ? 'Deixe em branco para manter a atual' : 'AKIA...'
              "
            />
          </label>

          <label class="ui-label">
            Secret Access Key
            <input
              v-model="s3SecretKey"
              type="password"
              class="ui-input"
              autocomplete="off"
              :placeholder="
                sourceStatus?.credentials_configured
                  ? 'Deixe em branco para manter a atual'
                  : '••••••••'
              "
            />
          </label>
        </template>

        <!-- Campos GCS -->
        <template v-else-if="sourceKind === 'gcs'">
          <div class="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <label class="ui-label">
              Bucket
              <input v-model="gcsBucket" class="ui-input" required placeholder="meu-bucket-gcs" />
            </label>
            <label class="ui-label">
              Prefixo / pasta
              <input v-model="gcsPrefix" class="ui-input" placeholder="Opcional" />
            </label>
          </div>

          <label class="ui-label">
            JSON da Service Account
            <textarea
              v-model="gcsServiceAccountJson"
              class="ui-input font-mono text-xs"
              rows="4"
              :placeholder="
                sourceStatus?.credentials_configured
                  ? 'Credencial já salva. Cole novo JSON apenas para substituir.'
                  : '{ &quot;type&quot;: &quot;service_account&quot;, ... }'
              "
            ></textarea>
          </label>
        </template>

        <div class="flex gap-2.5 pt-2">
          <button
            type="button"
            class="ui-btn-secondary"
            :disabled="busySource"
            @click="testSourceConnection"
          >
            Testar conexão
          </button>
          <button type="submit" class="ui-btn" :disabled="busySource">
            Salvar origem
          </button>
        </div>
      </form>
    </section>

    <!-- ABA 3: AUDITORIA -->
    <section v-if="activeTab === 'audit'" class="ui-card overflow-hidden">
      <div class="px-5 py-4 border-b border-[#E2E8F0] dark:border-[#1E293B]">
        <h3 class="text-base font-semibold m-0">Registros de auditoria</h3>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse text-sm">
          <thead>
            <tr
              class="border-b border-[#E2E8F0] dark:border-[#1E293B] bg-[#F8FAFC] dark:bg-[#151E31] text-xs font-semibold uppercase tracking-wider text-[#64748B] dark:text-[#94A3B8]"
            >
              <th class="px-5 py-3">Data</th>
              <th class="px-5 py-3">Autor</th>
              <th class="px-5 py-3">Ação</th>
              <th class="px-5 py-3">Alvo</th>
              <th class="px-5 py-3">Detalhes</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#E2E8F0] dark:divide-[#1E293B]">
            <tr v-if="auditLogs.length === 0">
              <td colspan="5" class="px-5 py-6 text-center text-[#64748B] dark:text-[#94A3B8]">
                Nenhum evento registrado ainda.
              </td>
            </tr>
            <tr
              v-for="log in auditLogs"
              :key="log.id"
              class="hover:bg-[#F8FAFC]/80 dark:hover:bg-[#151E31]/60 transition"
            >
              <td class="px-5 py-3 text-xs text-[#64748B] dark:text-[#94A3B8] tabular-nums whitespace-nowrap">
                {{ new Date(log.created_at).toLocaleString("pt-BR") }}
              </td>
              <td class="px-5 py-3">{{ log.actor_email ?? "sistema" }}</td>
              <td class="px-5 py-3"><code class="text-xs">{{ log.action }}</code></td>
              <td class="px-5 py-3 text-xs">{{ log.target_type }}:{{ log.target_id }}</td>
              <td class="px-5 py-3 text-xs max-w-md break-words">
                <code>{{ JSON.stringify(log.details) }}</code>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>
