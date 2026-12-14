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
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2 style="margin: 0">Configurações</h2>
        <p class="page-subtitle">Provedor de IA, armazenamento dos documentos e trilha de auditoria</p>
      </div>
    </div>

    <div style="margin-bottom: 1.25rem">
      <div class="segmented-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          class="segmented-tab"
          :class="{ active: activeTab === 'gemini' }"
          @click="activeTab = 'gemini'"
        >
          Provedor de IA
        </button>
        <button
          type="button"
          role="tab"
          class="segmented-tab"
          :class="{ active: activeTab === 'storage' }"
          @click="activeTab = 'storage'"
        >
          Origem dos arquivos
        </button>
        <button
          type="button"
          role="tab"
          class="segmented-tab"
          :class="{ active: activeTab === 'audit' }"
          @click="activeTab = 'audit'"
        >
          Auditoria
        </button>
      </div>
    </div>

    <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="alert-success" style="margin-bottom: 1rem">{{ infoMsg }}</div>

    <!-- ABA 1: GEMINI -->
    <section v-if="activeTab === 'gemini'" class="card" style="max-width: 680px">
      <h3 style="margin: 0 0 0.25rem">Chave da API Gemini</h3>
      <p class="field-hint" style="margin: 0 0 1rem">
        Armazenada de forma criptografada e aplicada imediatamente, sem reiniciar o servidor.
      </p>

      <div v-if="geminiStatus" class="status-box">
        <div>
          Status:
          <span class="badge" :class="geminiStatus.configured ? 'badge-success' : 'badge-warn'">
            {{
              geminiStatus.configured
                ? `Configurada (${geminiStatus.source === "db" ? "Banco" : "Ambiente"})`
                : "Não configurada"
            }}
          </span>
        </div>
        <div v-if="geminiStatus.key_hint">
          Chave ativa: <code>{{ geminiStatus.key_hint }}</code>
        </div>
        <div>Modelo ativo: <code>{{ geminiStatus.model }}</code></div>
        <div v-if="geminiStatus.updated_at" class="field-hint">
          Atualizada em {{ new Date(geminiStatus.updated_at).toLocaleString("pt-BR") }}
          <template v-if="geminiStatus.updated_by_email">
            por {{ geminiStatus.updated_by_email }}
          </template>
        </div>
      </div>

      <form style="display: flex; flex-direction: column; gap: 0.9rem; margin-top: 1.1rem" @submit.prevent="rotateGeminiKey">
        <label class="lbl">
          Nova chave de API
          <input
            v-model="newGeminiKey"
            type="password"
            class="input"
            placeholder="AIza..."
            required
            autocomplete="off"
          />
        </label>

        <label class="lbl">
          Modelo
          <div style="display: flex; gap: 0.5rem; align-items: center">
            <select
              v-if="geminiModels.length > 0"
              v-model="geminiModel"
              class="select"
              required
              style="flex: 1"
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
              class="input"
              required
              placeholder="gemini-2.5-flash"
              style="flex: 1"
            />
            <button
              type="button"
              class="btn-ghost"
              :disabled="loadingModels || (!newGeminiKey.trim() && !geminiStatus?.configured)"
              @click="fetchGeminiModels()"
            >
              {{ loadingModels ? "Carregando..." : "Atualizar lista" }}
            </button>
          </div>
          <span v-if="modelsHint" class="field-hint">
            {{ modelsHint }}
          </span>
        </label>

        <label style="display: flex; align-items: center; gap: 0.5rem; font-size: 0.875rem; cursor: pointer">
          <input v-model="validateGemini" type="checkbox" />
          Testar conexão antes de salvar
        </label>

        <div style="display: flex; gap: 0.6rem">
          <button
            type="button"
            class="btn-ghost"
            :disabled="busyGemini || !newGeminiKey.trim()"
            @click="testGeminiKey"
          >
            Testar chave
          </button>
          <button type="submit" class="btn" :disabled="busyGemini || !newGeminiKey.trim()">
            Salvar chave
          </button>
        </div>
      </form>
    </section>

    <!-- ABA 2: ORIGEM DOS DOCUMENTOS (LOCAL / NUVEM) -->
    <section v-if="activeTab === 'storage'" class="card" style="max-width: 740px">
      <h3 style="margin: 0 0 0.25rem">Origem dos documentos</h3>
      <p class="field-hint" style="margin: 0 0 1rem">
        Defina onde ficam os arquivos de cada projeto. Credenciais de nuvem são criptografadas ao salvar.
      </p>

      <label class="lbl" style="margin-bottom: 1rem">
        Projeto
        <select v-model="selectedProjectSlug" class="select">
          <option v-for="p in projects" :key="p.slug" :value="p.slug">
            {{ p.name }} ({{ p.slug }})
          </option>
        </select>
      </label>

      <div v-if="sourceStatus" class="status-box" style="margin-bottom: 1rem">
        <div>
          Origem atual: <strong>{{ sourceStatus.source_kind.toUpperCase() }}</strong>
        </div>
        <div v-if="sourceStatus.credentials_configured">
          Credenciais: <code>{{ sourceStatus.credentials_hint }}</code>
        </div>
      </div>

      <form style="display: flex; flex-direction: column; gap: 0.95rem" @submit.prevent="saveSourceConfig">
        <div class="lbl">
          <span>Tipo de armazenamento</span>
          <div class="choice-grid">
            <button
              type="button"
              class="choice-card"
              :class="{ selected: sourceKind === 'local' }"
              @click="sourceKind = 'local'"
            >
              <strong>Pasta Local</strong>
              <span>Diretório no servidor</span>
            </button>
            <button
              type="button"
              class="choice-card"
              :class="{ selected: sourceKind === 's3' }"
              @click="sourceKind = 's3'"
            >
              <strong>S3 / MinIO / R2</strong>
              <span>Bucket compatível S3</span>
            </button>
            <button
              type="button"
              class="choice-card"
              :class="{ selected: sourceKind === 'gcs' }"
              @click="sourceKind = 'gcs'"
            >
              <strong>Google Cloud</strong>
              <span>Bucket GCS</span>
            </button>
          </div>
        </div>

        <!-- Campos Local -->
        <template v-if="sourceKind === 'local'">
          <label class="lbl">
            Subpasta do projeto
            <input v-model="localPath" class="input" required placeholder="projeto-principal" />
            <span class="field-hint">Caminho relativo ao diretório de documentos do servidor.</span>
          </label>
        </template>

        <!-- Campos S3 -->
        <template v-else-if="sourceKind === 's3'">
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem">
            <label class="lbl">
              Bucket
              <input v-model="s3Bucket" class="input" required placeholder="meu-bucket-docs" />
            </label>
            <label class="lbl">
              Prefixo / pasta
              <input v-model="s3Prefix" class="input" placeholder="Opcional" />
            </label>
            <label class="lbl">
              Região
              <input v-model="s3Region" class="input" placeholder="us-east-1" />
            </label>
            <label class="lbl">
              Endpoint customizado
              <input v-model="s3Endpoint" class="input" placeholder="Opcional (MinIO / R2)" />
            </label>
          </div>

          <label class="lbl">
            Access Key ID
            <input
              v-model="s3AccessKey"
              type="password"
              class="input"
              autocomplete="off"
              :placeholder="sourceStatus?.credentials_configured ? 'Deixe em branco para manter a atual' : 'AKIA...'"
            />
          </label>

          <label class="lbl">
            Secret Access Key
            <input
              v-model="s3SecretKey"
              type="password"
              class="input"
              autocomplete="off"
              :placeholder="sourceStatus?.credentials_configured ? 'Deixe em branco para manter a atual' : '••••••••'"
            />
          </label>
        </template>

        <!-- Campos GCS -->
        <template v-else-if="sourceKind === 'gcs'">
          <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0.75rem">
            <label class="lbl">
              Bucket
              <input v-model="gcsBucket" class="input" required placeholder="meu-bucket-gcs" />
            </label>
            <label class="lbl">
              Prefixo / pasta
              <input v-model="gcsPrefix" class="input" placeholder="Opcional" />
            </label>
          </div>

          <label class="lbl">
            JSON da Service Account
            <textarea
              v-model="gcsServiceAccountJson"
              class="textarea"
              rows="4"
              :placeholder="sourceStatus?.credentials_configured ? 'Credencial já salva. Cole novo JSON apenas para substituir.' : '{ &quot;type&quot;: &quot;service_account&quot;, ... }'"
            ></textarea>
          </label>
        </template>

        <div style="display: flex; gap: 0.6rem; margin-top: 0.25rem">
          <button
            type="button"
            class="btn-ghost"
            :disabled="busySource"
            @click="testSourceConnection"
          >
            Testar conexão
          </button>
          <button type="submit" class="btn" :disabled="busySource">
            Salvar origem
          </button>
        </div>
      </form>
    </section>

    <!-- ABA 3: AUDITORIA -->
    <section v-if="activeTab === 'audit'" class="card">
      <h3 style="margin-top: 0">Trilha de Auditoria Administrativa</h3>
      <table class="table">
        <thead>
          <tr>
            <th>Data</th>
            <th>Autor</th>
            <th>Ação</th>
            <th>Alvo</th>
            <th>Detalhes</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="auditLogs.length === 0">
            <td colspan="5" style="color: var(--text-muted)">Nenhum evento registrado ainda.</td>
          </tr>
          <tr v-for="log in auditLogs" :key="log.id">
            <td style="font-size: 0.82rem">{{ new Date(log.created_at).toLocaleString("pt-BR") }}</td>
            <td>{{ log.actor_email ?? "sistema" }}</td>
            <td><code>{{ log.action }}</code></td>
            <td>{{ log.target_type }}:{{ log.target_id }}</td>
            <td style="font-size: 0.8rem"><code>{{ JSON.stringify(log.details) }}</code></td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped>
.tabs-bar {
  display: flex;
  gap: 0.5rem;
  margin-bottom: 1rem;
  border-bottom: 1px solid var(--border);
  padding-bottom: 0.5rem;
  flex-wrap: wrap;
}
.tab-btn {
  background: transparent;
  border: 1px solid transparent;
  padding: 0.5rem 0.9rem;
  border-radius: 8px;
  cursor: pointer;
  font-weight: 600;
  color: var(--text-muted);
}
.tab-btn.active {
  background: var(--primary-soft);
  color: var(--primary);
  border-color: var(--primary);
}
.status-box {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 0.75rem 0.9rem;
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  font-size: 0.88rem;
}
.lbl {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  font-size: 0.86rem;
  font-weight: 600;
}
</style>
