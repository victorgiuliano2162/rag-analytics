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

// --- Aba 1: Gemini ---
const geminiStatus = ref<GeminiSettingsOut | null>(null);
const newGeminiKey = ref("");
const geminiModel = ref("gemini-2.5-flash");
const validateGemini = ref(true);
const busyGemini = ref(false);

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

async function loadGemini(): Promise<void> {
  geminiStatus.value = await apiFetch<GeminiSettingsOut>("/api/admin/settings/gemini");
  geminiModel.value = geminiStatus.value.model;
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
    <h2 style="margin-top: 0">Configurações da Plataforma (Admin)</h2>

    <div class="tabs-bar">
      <button
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'gemini' }"
        @click="activeTab = 'gemini'"
      >
        Provedor de IA (Gemini)
      </button>
      <button
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'storage' }"
        @click="activeTab = 'storage'"
      >
        Origem dos Documentos (Local / Nuvem)
      </button>
      <button
        type="button"
        class="tab-btn"
        :class="{ active: activeTab === 'audit' }"
        @click="activeTab = 'audit'"
      >
        Auditoria
      </button>
    </div>

    <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="alert-success" style="margin-bottom: 1rem">{{ infoMsg }}</div>

    <!-- ABA 1: GEMINI -->
    <section v-if="activeTab === 'gemini'" class="card" style="max-width: 680px">
      <h3 style="margin-top: 0">Rotação da Chave de API do Gemini</h3>
      <p style="font-size: 0.88rem; color: var(--text-muted)">
        A chave é criptografada em repouso no PostgreSQL com Fernet (<code>APP_SECRET_KEY</code>) e
        aplicada imediatamente em memória sem reiniciar o servidor.
      </p>

      <div v-if="geminiStatus" class="status-box">
        <div>
          Status:
          <span class="badge" :class="geminiStatus.configured ? 'badge-success' : 'badge-warn'">
            {{
              geminiStatus.configured
                ? `Configurada (${geminiStatus.source === "db" ? "Banco criptografado" : "Fallback .env"})`
                : "Não configurada"
            }}
          </span>
        </div>
        <div v-if="geminiStatus.key_hint">
          Chave ativa (mascarada): <code>{{ geminiStatus.key_hint }}</code>
        </div>
        <div>Modelo ativo: <code>{{ geminiStatus.model }}</code></div>
        <div v-if="geminiStatus.updated_at" style="font-size: 0.8rem; color: var(--text-muted)">
          Última rotação: {{ new Date(geminiStatus.updated_at).toLocaleString("pt-BR") }}
          <template v-if="geminiStatus.updated_by_email">
            por {{ geminiStatus.updated_by_email }}
          </template>
        </div>
      </div>

      <form style="display: flex; flex-direction: column; gap: 0.8rem; margin-top: 1rem" @submit.prevent="rotateGeminiKey">
        <label class="lbl">
          Nova chave de API (AI Studio — Free Tier)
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
          Modelo Gemini
          <input v-model="geminiModel" class="input" required placeholder="gemini-2.5-flash" />
        </label>

        <label style="display: flex; align-items: center; gap: 0.45rem; font-size: 0.88rem">
          <input v-model="validateGemini" type="checkbox" />
          Validar conectividade da chave antes de substituir a atual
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
            Salvar e rotacionar chave
          </button>
        </div>
      </form>
    </section>

    <!-- ABA 2: ORIGEM DOS DOCUMENTOS (LOCAL / NUVEM) -->
    <section v-if="activeTab === 'storage'" class="card" style="max-width: 740px">
      <h3 style="margin-top: 0">Origem dos Arquivos do RAG por Projeto</h3>
      <p style="font-size: 0.88rem; color: var(--text-muted)">
        Indique se os documentos do projeto estão em uma pasta local do servidor ou em um bucket na
        nuvem (AWS S3/MinIO/R2 ou Google Cloud Storage). Credenciais de nuvem são criptografadas com
        Fernet e nunca retornadas em texto plano.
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
          Credenciais salvas: <code>{{ sourceStatus.credentials_hint }}</code>
        </div>
      </div>

      <form style="display: flex; flex-direction: column; gap: 0.8rem" @submit.prevent="saveSourceConfig">
        <label class="lbl">
          Onde estão os arquivos?
          <select v-model="sourceKind" class="select">
            <option value="local">Pasta Local (dentro de CORPUS_DIR)</option>
            <option value="s3">Nuvem — AWS S3 / Compatível (MinIO, Cloudflare R2)</option>
            <option value="gcs">Nuvem — Google Cloud Storage (GCS)</option>
          </select>
        </label>

        <!-- Campos Local -->
        <template v-if="sourceKind === 'local'">
          <label class="lbl">
            Caminho relativo da pasta (em CORPUS_DIR)
            <input v-model="localPath" class="input" required placeholder="projeto-principal" />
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
              Prefixo / Pasta (opcional)
              <input v-model="s3Prefix" class="input" placeholder="documentacao/app/" />
            </label>
            <label class="lbl">
              Região
              <input v-model="s3Region" class="input" placeholder="us-east-1" />
            </label>
            <label class="lbl">
              Endpoint URL customizado (MinIO / R2 — opcional)
              <input v-model="s3Endpoint" class="input" placeholder="https://..." />
            </label>
          </div>

          <label class="lbl">
            Access Key ID (somente leitura recomendada)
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
              Bucket GCS
              <input v-model="gcsBucket" class="input" required placeholder="meu-bucket-gcs" />
            </label>
            <label class="lbl">
              Prefixo (opcional)
              <input v-model="gcsPrefix" class="input" placeholder="corpus/" />
            </label>
          </div>

          <label class="lbl">
            JSON da Service Account (permissão Storage Object Viewer)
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
            Salvar origem dos documentos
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
