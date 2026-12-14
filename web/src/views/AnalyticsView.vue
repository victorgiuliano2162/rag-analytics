<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { apiFetch } from "../api/http";
import type {
  AnalyticsOverview,
  ProjectOut,
  QueryLogItem,
  QuestionSegment,
  TimeSeriesPoint,
  TopDocumentItem,
  WordCloudItem,
} from "../types/api";

const route = useRoute();
const router = useRouter();

const projects = ref<ProjectOut[]>([]);
const preset = ref<string>(String(route.query.preset ?? "30d"));
const customFrom = ref<string>(String(route.query.from ?? ""));
const customTo = ref<string>(String(route.query.to ?? ""));
const granularity = ref<"day" | "week" | "month">(
  (route.query.granularity as "day" | "week" | "month") || "day",
);
const filterProject = ref<string>(String(route.query.project ?? ""));
const filterRole = ref<string>(String(route.query.role ?? ""));
const filterStatus = ref<string>(String(route.query.status ?? ""));
const filterFeedback = ref<string>(String(route.query.feedback ?? ""));
const filterProvider = ref<string>(String(route.query.provider ?? ""));
const filterTerm = ref<string>(String(route.query.term ?? ""));

const colorByAbstention = ref(false);
const segmentSort = ref<"volume" | "abstention" | "negative">("volume");
const expandedClusters = ref<Set<number>>(new Set());

const overview = ref<AnalyticsOverview | null>(null);
const words = ref<WordCloudItem[]>([]);
const segments = ref<QuestionSegment[]>([]);
const series = ref<TimeSeriesPoint[]>([]);
const topDocs = ref<TopDocumentItem[]>([]);
const queriesPage = ref<{ total: number; items: QueryLogItem[] }>({ total: 0, items: [] });
const loading = ref(false);

function buildQueryParams(): URLSearchParams {
  const params = new URLSearchParams();
  const now = new Date();
  if (preset.value === "7d" || preset.value === "30d" || preset.value === "90d") {
    const days = Number.parseInt(preset.value.replace("d", ""), 10);
    const fromDate = new Date(now.getTime() - days * 86400 * 1000);
    params.set("from_dt", fromDate.toISOString());
  } else if (preset.value === "custom") {
    if (customFrom.value) params.set("from_dt", new Date(customFrom.value).toISOString());
    if (customTo.value) {
      const end = new Date(`${customTo.value}T23:59:59`);
      params.set("to_dt", end.toISOString());
    }
  }
  params.set("granularity", granularity.value);
  if (filterProject.value) params.set("projects", filterProject.value);
  if (filterRole.value) params.set("roles", filterRole.value);
  if (filterStatus.value) params.set("status", filterStatus.value);
  if (filterFeedback.value) params.set("feedback", filterFeedback.value);
  if (filterProvider.value) params.set("provider", filterProvider.value);
  if (filterTerm.value.trim()) params.set("term", filterTerm.value.trim());
  return params;
}

function syncUrl(): void {
  const q: Record<string, string> = {
    preset: preset.value,
    granularity: granularity.value,
  };
  if (preset.value === "custom") {
    if (customFrom.value) q.from = customFrom.value;
    if (customTo.value) q.to = customTo.value;
  }
  if (filterProject.value) q.project = filterProject.value;
  if (filterRole.value) q.role = filterRole.value;
  if (filterStatus.value) q.status = filterStatus.value;
  if (filterFeedback.value) q.feedback = filterFeedback.value;
  if (filterProvider.value) q.provider = filterProvider.value;
  if (filterTerm.value.trim()) q.term = filterTerm.value.trim();
  void router.replace({ query: q });
}

async function refreshAll(): Promise<void> {
  syncUrl();
  loading.value = true;
  const qs = buildQueryParams().toString();
  try {
    const [ov, wc, seg, ts, docs, qPage] = await Promise.all([
      apiFetch<AnalyticsOverview>(`/api/analytics/overview?${qs}`),
      apiFetch<{ words: WordCloudItem[] }>(`/api/analytics/wordcloud?${qs}`),
      apiFetch<{ segments: QuestionSegment[] }>(
        `/api/analytics/question-segments?sort=${segmentSort.value}&${qs}`,
      ),
      apiFetch<{ series: TimeSeriesPoint[] }>(`/api/analytics/timeseries?${qs}`),
      apiFetch<{ documents: TopDocumentItem[] }>(`/api/analytics/top-documents?${qs}`),
      apiFetch<{ total: number; items: QueryLogItem[] }>(`/api/analytics/queries?limit=25&${qs}`),
    ]);
    overview.value = ov;
    words.value = wc.words;
    segments.value = seg.segments;
    series.value = ts.series;
    topDocs.value = docs.documents;
    queriesPage.value = qPage;
  } finally {
    loading.value = false;
  }
}

async function changeSegmentTab(mode: "volume" | "abstention" | "negative"): Promise<void> {
  segmentSort.value = mode;
  const qs = buildQueryParams().toString();
  const seg = await apiFetch<{ segments: QuestionSegment[] }>(
    `/api/analytics/question-segments?sort=${mode}&${qs}`,
  );
  segments.value = seg.segments;
}

function toggleWordFilter(term: string): void {
  filterTerm.value = filterTerm.value === term ? "" : term;
  void refreshAll();
}

function clearFilters(): void {
  preset.value = "30d";
  customFrom.value = "";
  customTo.value = "";
  granularity.value = "day";
  filterProject.value = "";
  filterRole.value = "";
  filterStatus.value = "";
  filterFeedback.value = "";
  filterProvider.value = "";
  filterTerm.value = "";
  void refreshAll();
}

function toggleCluster(id: number): void {
  const next = new Set(expandedClusters.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expandedClusters.value = next;
}

const maxWordFreq = computed(() => {
  if (words.value.length === 0) return 1;
  return Math.max(...words.value.map((w) => w.frequency), 1);
});

function wordFontSize(freq: number): string {
  const ratio = freq / maxWordFreq.value;
  const px = Math.round(13 + ratio * 22);
  return `${px}px`;
}

function wordColor(w: WordCloudItem): string {
  if (!colorByAbstention.value) return "var(--primary)";
  const rate = w.frequency > 0 ? w.abstained_count / w.frequency : 0;
  if (rate >= 0.5) return "var(--danger)";
  if (rate >= 0.2) return "var(--warn)";
  return "var(--success)";
}

const maxSeriesTotal = computed(() => {
  if (series.value.length === 0) return 1;
  return Math.max(...series.value.map((s) => s.total), 1);
});

function exportEvalYaml(): void {
  const qs = buildQueryParams().toString();
  window.open(`/api/analytics/export-eval?${qs}`, "_blank");
}

onMounted(async () => {
  projects.value = await apiFetch<ProjectOut[]>("/api/projects");
  await refreshAll();
});
</script>

<template>
  <div class="page-container">
    <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.75rem; margin-bottom: 1rem">
      <div>
        <h2 style="margin: 0">Dashboard de Analytics</h2>
        <small style="color: var(--text-muted)">
          Nuvem de palavras, segmentação semântica de dúvidas e lacunas de documentação
        </small>
      </div>
      <div style="display: flex; gap: 0.5rem">
        <button type="button" class="btn-ghost" @click="exportEvalYaml">
          Exportar filtro para Avaliação (YAML)
        </button>
        <button type="button" class="btn" :disabled="loading" @click="refreshAll">
          {{ loading ? "Atualizando..." : "Aplicar filtros" }}
        </button>
      </div>
    </div>

    <!-- BARRA DE FILTROS GLOBAIS -->
    <section class="card filter-bar">
      <div class="filter-item">
        <label>Período</label>
        <select v-model="preset" class="select" @change="preset !== 'custom' && refreshAll()">
          <option value="7d">Últimos 7 dias</option>
          <option value="30d">Últimos 30 dias</option>
          <option value="90d">Últimos 90 dias</option>
          <option value="all">Todo o histórico</option>
          <option value="custom">Personalizado</option>
        </select>
      </div>

      <template v-if="preset === 'custom'">
        <div class="filter-item">
          <label>De</label>
          <input v-model="customFrom" type="date" class="input" />
        </div>
        <div class="filter-item">
          <label>Até</label>
          <input v-model="customTo" type="date" class="input" />
        </div>
      </template>

      <div class="filter-item">
        <label>Agrupamento</label>
        <select v-model="granularity" class="select" @change="refreshAll()">
          <option value="day">Por dia</option>
          <option value="week">Por semana</option>
          <option value="month">Por mês</option>
        </select>
      </div>

      <div class="filter-item">
        <label>Projeto</label>
        <select v-model="filterProject" class="select" @change="refreshAll()">
          <option value="">Todos os projetos</option>
          <option v-for="p in projects" :key="p.slug" :value="p.slug">{{ p.name }}</option>
        </select>
      </div>

      <div class="filter-item">
        <label>Role</label>
        <select v-model="filterRole" class="select" @change="refreshAll()">
          <option value=""> todas </option>
          <option value="cliente">Cliente</option>
          <option value="suporte">Suporte</option>
          <option value="admin">Admin</option>
        </select>
      </div>

      <div class="filter-item">
        <label>Status</label>
        <select v-model="filterStatus" class="select" @change="refreshAll()">
          <option value="">Todos</option>
          <option value="answered">Respondidas</option>
          <option value="abstained">Sem resposta (Lacunas)</option>
          <option value="error">Com erro</option>
        </select>
      </div>

      <div class="filter-item">
        <label>Feedback</label>
        <select v-model="filterFeedback" class="select" @change="refreshAll()">
          <option value="">Todos</option>
          <option value="positive">👍 Positivo</option>
          <option value="negative">👎 Negativo</option>
          <option value="none">Sem avaliação</option>
        </select>
      </div>

      <div class="filter-item">
        <label>Provedor</label>
        <select v-model="filterProvider" class="select" @change="refreshAll()">
          <option value="">Todos</option>
          <option value="gemini">Gemini</option>
          <option value="ollama">Ollama</option>
          <option value="short_circuit">Short-circuit</option>
        </select>
      </div>

      <div class="filter-item">
        <label>Termo / Palavra</label>
        <input
          v-model="filterTerm"
          class="input"
          placeholder="Filtrar palavra..."
          @keyup.enter="refreshAll()"
        />
      </div>

      <div class="filter-item" style="justify-content: flex-end">
        <button type="button" class="btn-ghost btn-sm" @click="clearFilters">
          Limpar
        </button>
      </div>
    </section>

    <!-- CARDS DE KPI -->
    <section v-if="overview" class="kpi-grid">
      <div class="card kpi-card">
        <span class="kpi-label">Total de Perguntas</span>
        <strong class="kpi-val">{{ overview.total_queries }}</strong>
        <small>{{ overview.unique_users }} usuário(s) único(s)</small>
      </div>
      <div class="card kpi-card">
        <span class="kpi-label">Taxa de Abstenção (Lacunas)</span>
        <strong class="kpi-val" :style="{ color: overview.abstention_rate > 25 ? 'var(--warn)' : 'inherit' }">
          {{ overview.abstention_rate }}%
        </strong>
        <small>Erros: {{ overview.error_rate }}%</small>
      </div>
      <div class="card kpi-card">
        <span class="kpi-label">Aprovação (Feedback)</span>
        <strong class="kpi-val">
          {{ overview.approval_rate !== null ? `${overview.approval_rate}%` : "—" }}
        </strong>
        <small>👍 {{ overview.positive_feedback }} · 👎 {{ overview.negative_feedback }}</small>
      </div>
      <div class="card kpi-card">
        <span class="kpi-label">Latência Mediana (p50)</span>
        <strong class="kpi-val">
          {{ overview.p50_total_ms !== null ? `${overview.p50_total_ms} ms` : "—" }}
        </strong>
        <small>
          TTFT p50: {{ overview.p50_ttft_ms !== null ? `${overview.p50_ttft_ms} ms` : "—" }}
        </small>
      </div>
    </section>

    <!-- NUVEM DE PALAVRAS + SEGMENTAÇÃO SEMÂNTICA -->
    <div class="analytics-two-col">
      <section class="card">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.75rem">
          <h3 style="margin: 0; font-size: 1.05rem">Nuvem de Palavras</h3>
          <label style="font-size: 0.8rem; display: flex; align-items: center; gap: 0.35rem; cursor: pointer">
            <input v-model="colorByAbstention" type="checkbox" />
            Colorir por taxa de abstenção
          </label>
        </div>

        <div v-if="words.length === 0" class="empty-box">
          Nenhuma palavra registrada para os filtros atuais.
        </div>

        <div v-else class="wordcloud-cloud">
          <button
            v-for="w in words"
            :key="w.term"
            type="button"
            class="word-pill"
            :class="{ selected: filterTerm === w.term }"
            :style="{ fontSize: wordFontSize(w.frequency), color: wordColor(w) }"
            :title="`${w.term}: ${w.frequency} pergunta(s), ${w.abstained_count} abstenção(ões), ${w.negative_count} feedback(s) negativo(s)`"
            @click="toggleWordFilter(w.term)"
          >
            {{ w.term }}
          </button>
        </div>
        <small style="display: block; margin-top: 0.6rem; color: var(--text-muted)">
          Clique em uma palavra para filtrar toda a dashboard por ela.
        </small>
      </section>

      <section class="card">
        <div style="display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 0.75rem">
          <h3 style="margin: 0; font-size: 1.05rem">Principais Perguntas Segmentadas</h3>
          <div style="display: flex; gap: 0.35rem">
            <button
              type="button"
              class="btn-ghost btn-sm"
              :class="{ 'seg-active': segmentSort === 'volume' }"
              @click="changeSegmentTab('volume')"
            >
              Mais frequentes
            </button>
            <button
              type="button"
              class="btn-ghost btn-sm"
              :class="{ 'seg-active': segmentSort === 'abstention' }"
              @click="changeSegmentTab('abstention')"
            >
              Lacunas (sem resposta)
            </button>
            <button
              type="button"
              class="btn-ghost btn-sm"
              :class="{ 'seg-active': segmentSort === 'negative' }"
              @click="changeSegmentTab('negative')"
            >
              Feedback negativo
            </button>
          </div>
        </div>

        <div v-if="segments.length === 0" class="empty-box">
          Nenhuma pergunta encontrada no período selecionado.
        </div>

        <div v-else class="segments-list">
          <div v-for="seg in segments" :key="seg.cluster_id" class="segment-item">
            <div class="segment-head" @click="toggleCluster(seg.cluster_id)">
              <div>
                <strong>{{ seg.representative_question }}</strong>
                <div style="font-size: 0.78rem; color: var(--text-muted); margin-top: 0.2rem">
                  Projetos: {{ seg.top_projects.join(", ") }} · Roles:
                  {{
                    Object.entries(seg.role_breakdown)
                      .map(([r, c]) => `${r}: ${c}`)
                      .join(", ")
                  }}
                </div>
              </div>
              <div style="display: flex; align-items: center; gap: 0.4rem">
                <span class="badge badge-primary">{{ seg.count }}x ({{ seg.share_pct }}%)</span>
                <span v-if="seg.abstention_rate > 0" class="badge badge-warn">
                  {{ seg.abstention_rate }}% s/ resp
                </span>
                <span v-if="seg.negative_feedback_rate > 0" class="badge badge-danger">
                  {{ seg.negative_feedback_rate }}% 👎
                </span>
              </div>
            </div>

            <ul v-if="expandedClusters.has(seg.cluster_id)" class="segment-samples">
              <li v-for="smp in seg.sample_questions" :key="smp.query_id">
                “{{ smp.question }}”
                <span style="color: var(--text-muted)">
                  — {{ smp.project_slug }} ({{ smp.user_role }}) ·
                  {{ new Date(smp.created_at).toLocaleDateString("pt-BR") }}
                </span>
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>

    <!-- SÉRIE TEMPORAL + DOCUMENTOS MAIS CITADOS E DISTRIBUIÇÕES -->
    <div class="analytics-two-col" style="margin-top: 1rem">
      <section class="card">
        <h3 style="margin: 0 0 0.75rem; font-size: 1.05rem">Evolução Temporal de Consultas</h3>
        <div v-if="series.length === 0" class="empty-box">Sem dados na série temporal.</div>
        <div v-else class="bars-chart">
          <div v-for="pt in series" :key="pt.bucket" class="bar-col">
            <div class="bar-track" :title="`${pt.total} total, ${pt.abstained} abstenções`">
              <div
                class="bar-fill"
                :style="{ height: `${Math.max((pt.total / maxSeriesTotal) * 100, 6)}%` }"
              ></div>
            </div>
            <span class="bar-num">{{ pt.total }}</span>
            <span class="bar-lbl">{{ new Date(pt.bucket).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) }}</span>
          </div>
        </div>
      </section>

      <section class="card">
        <h3 style="margin: 0 0 0.75rem; font-size: 1.05rem">Documentos Mais Citados</h3>
        <table class="table">
          <thead>
            <tr>
              <th>Documento</th>
              <th>Projeto</th>
              <th>Visibilidade</th>
              <th>Citações</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="topDocs.length === 0">
              <td colspan="4" style="color: var(--text-muted)">Nenhuma citação registrada.</td>
            </tr>
            <tr v-for="d in topDocs" :key="`${d.project_slug}_${d.doc_key}`">
              <td>{{ d.title }}</td>
              <td><code>{{ d.project_slug }}</code></td>
              <td>
                <span class="badge" :class="d.visibility === 'internal' ? 'badge-warn' : 'badge-success'">
                  {{ d.visibility }}
                </span>
              </td>
              <td><strong>{{ d.citations }}</strong></td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>

    <!-- TABELA DRILL-DOWN DE PERGUNTAS RECENTES -->
    <section class="card" style="margin-top: 1rem">
      <h3 style="margin: 0 0 0.75rem; font-size: 1.05rem">
        Perguntas Recentes Filtradas ({{ queriesPage.total }})
      </h3>
      <table class="table">
        <thead>
          <tr>
            <th>Data</th>
            <th>Projeto</th>
            <th>Role</th>
            <th>Pergunta</th>
            <th>Status</th>
            <th>Provedor</th>
            <th>Feedback</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="queriesPage.items.length === 0">
            <td colspan="7" style="color: var(--text-muted)">Nenhuma consulta encontrada.</td>
          </tr>
          <tr v-for="q in queriesPage.items" :key="q.id">
            <td style="font-size: 0.8rem">{{ new Date(q.created_at).toLocaleString("pt-BR") }}</td>
            <td><code>{{ q.project_slug }}</code></td>
            <td>{{ q.user_role }}</td>
            <td>{{ q.question }}</td>
            <td>
              <span v-if="q.error_code" class="badge badge-danger">Erro ({{ q.error_code }})</span>
              <span v-else-if="q.abstained" class="badge badge-warn">Sem resposta</span>
              <span v-else class="badge badge-success">Respondida</span>
            </td>
            <td style="font-size: 0.82rem">{{ q.provider ?? "—" }}</td>
            <td>
              <span v-if="q.feedback === 1">👍</span>
              <span v-else-if="q.feedback === -1">👎</span>
              <span v-else style="color: var(--text-muted)">—</span>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<style scoped>
.filter-bar {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));
  gap: 0.65rem;
  margin-bottom: 1rem;
}
.filter-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.78rem;
  font-weight: 600;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 0.9rem;
  margin-bottom: 1rem;
}
.kpi-card {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.kpi-label {
  font-size: 0.82rem;
  color: var(--text-muted);
}
.kpi-val {
  font-size: 1.65rem;
}
.analytics-two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1rem;
}
@media (max-width: 960px) {
  .analytics-two-col {
    grid-template-columns: 1fr;
  }
}
.empty-box {
  padding: 2rem 1rem;
  text-align: center;
  color: var(--text-muted);
  font-size: 0.9rem;
}
.wordcloud-cloud {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.5rem 0.8rem;
  padding: 1rem;
  min-height: 210px;
  background: var(--surface-alt);
  border-radius: 8px;
}
.word-pill {
  background: transparent;
  border: 1px solid transparent;
  cursor: pointer;
  font-weight: 700;
  padding: 0.1rem 0.35rem;
  border-radius: 6px;
  transition: transform 0.12s;
}
.word-pill:hover {
  transform: scale(1.08);
}
.word-pill.selected {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.seg-active {
  border-color: var(--primary);
  color: var(--primary);
  background: var(--primary-soft);
}
.segments-list {
  display: flex;
  flex-direction: column;
  gap: 0.55rem;
  max-height: 360px;
  overflow-y: auto;
}
.segment-item {
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-alt);
  padding: 0.65rem 0.8rem;
}
.segment-head {
  display: flex;
  justify-content: space-between;
  align-items: start;
  gap: 0.6rem;
  cursor: pointer;
}
.segment-samples {
  margin: 0.55rem 0 0;
  padding-left: 1.15rem;
  font-size: 0.82rem;
}
.bars-chart {
  display: flex;
  align-items: flex-end;
  gap: 0.45rem;
  height: 190px;
  padding: 0.75rem 0.25rem 0;
  overflow-x: auto;
}
.bar-col {
  flex: 1;
  min-width: 34px;
  display: flex;
  flex-direction: column;
  align-items: center;
  height: 100%;
}
.bar-track {
  flex: 1;
  width: 100%;
  max-width: 28px;
  display: flex;
  align-items: flex-end;
  background: var(--surface-alt);
  border-radius: 6px;
  overflow: hidden;
}
.bar-fill {
  width: 100%;
  background: var(--primary);
  border-radius: 6px 6px 0 0;
}
.bar-num {
  font-size: 0.72rem;
  font-weight: 600;
  margin-top: 0.2rem;
}
.bar-lbl {
  font-size: 0.68rem;
  color: var(--text-muted);
}
</style>
