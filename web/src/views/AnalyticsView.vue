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

type ViewTab = "charts" | "insights" | "history";
const activeView = ref<ViewTab>("charts");
const showAdvancedFilters = ref(false);
const hoveredBarIdx = ref<number | null>(null);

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

const activeAdvancedCount = computed(() => {
  let n = 0;
  if (granularity.value !== "day") n++;
  if (filterRole.value) n++;
  if (filterStatus.value) n++;
  if (filterFeedback.value) n++;
  if (filterProvider.value) n++;
  return n;
});

const hasAnyFilter = computed(
  () =>
    preset.value !== "30d" ||
    Boolean(filterProject.value) ||
    Boolean(filterTerm.value.trim()) ||
    activeAdvancedCount.value > 0,
);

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

// --- Métricas derivadas para gráficos ---
const answeredRate = computed(() => {
  if (!overview.value || overview.value.total_queries === 0) return 0;
  const rate = 100 - overview.value.abstention_rate - overview.value.error_rate;
  return Math.max(0, Math.min(100, Number(rate.toFixed(1))));
});

const donutSegments = computed(() => {
  const ov = overview.value;
  if (!ov || ov.total_queries === 0) {
    return [];
  }
  const r = 56;
  const c = 2 * Math.PI * r;
  const items = [
    { label: "Respondidas", pct: answeredRate.value, color: "var(--primary)" },
    { label: "Sem resposta", pct: ov.abstention_rate, color: "var(--warn)" },
    { label: "Erros", pct: ov.error_rate, color: "var(--danger)" },
  ].filter((item) => item.pct > 0);

  let offset = 0;
  return items.map((item) => {
    const len = (item.pct / 100) * c;
    const seg = {
      ...item,
      dasharray: `${len} ${c - len}`,
      dashoffset: -offset,
    };
    offset += len;
    return seg;
  });
});

// Gráfico SVG de Série Temporal
const chartW = 720;
const chartH = 220;
const padL = 36;
const padR = 16;
const padT = 16;
const padB = 28;
const plotW = chartW - padL - padR;
const plotH = chartH - padT - padB;

const maxSeriesTotal = computed(() => {
  if (series.value.length === 0) return 4;
  return Math.max(...series.value.map((s) => s.total), 4);
});

const yTicks = computed(() => {
  const max = maxSeriesTotal.value;
  return [0, Math.round(max * 0.5), max];
});

const seriesBars = computed(() => {
  const pts = series.value;
  if (pts.length === 0) return [];
  const step = plotW / pts.length;
  const barW = Math.min(32, Math.max(8, step * 0.56));
  return pts.map((pt, idx) => {
    const totalH = (pt.total / maxSeriesTotal.value) * plotH;
    const abstainedH = (pt.abstained / maxSeriesTotal.value) * plotH;
    const answeredH = Math.max(0, totalH - abstainedH);
    const x = padL + idx * step + (step - barW) / 2;
    const label = new Date(pt.bucket).toLocaleDateString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
    });
    return {
      idx,
      x,
      barW,
      total: pt.total,
      abstained: pt.abstained,
      answered: Math.max(0, pt.total - pt.abstained),
      answeredY: padT + plotH - totalH,
      answeredH,
      abstainedY: padT + plotH - abstainedH,
      abstainedH,
      label,
      showLabel: pts.length <= 12 || idx % Math.ceil(pts.length / 10) === 0 || idx === pts.length - 1,
    };
  });
});

const maxDocCitations = computed(() => {
  if (topDocs.value.length === 0) return 1;
  return Math.max(...topDocs.value.map((d) => d.citations), 1);
});

const maxWordFreq = computed(() => {
  if (words.value.length === 0) return 1;
  return Math.max(...words.value.map((w) => w.frequency), 1);
});

function wordFontSize(freq: number): string {
  const ratio = freq / maxWordFreq.value;
  const px = Math.round(13 + ratio * 18);
  return `${px}px`;
}

function wordColor(w: WordCloudItem): string {
  if (!colorByAbstention.value) return "var(--primary)";
  const rate = w.frequency > 0 ? w.abstained_count / w.frequency : 0;
  if (rate >= 0.5) return "var(--danger)";
  if (rate >= 0.2) return "var(--warn)";
  return "var(--success)";
}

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
    <div class="page-header">
      <div>
        <h2 style="margin: 0">Analytics</h2>
        <p class="page-subtitle">Desempenho das respostas, temas frequentes e lacunas</p>
      </div>
      <div style="display: flex; gap: 0.5rem; flex-wrap: wrap">
        <button type="button" class="btn-ghost" @click="exportEvalYaml">
          Exportar YAML
        </button>
        <button type="button" class="btn" :disabled="loading" @click="refreshAll">
          {{ loading ? "Atualizando..." : "Atualizar" }}
        </button>
      </div>
    </div>

    <!-- FILTROS COMPACTOS -->
    <section class="card filter-panel">
      <div class="filter-primary">
        <select v-model="preset" class="select filter-select" aria-label="Período" @change="preset !== 'custom' && refreshAll()">
          <option value="7d">Últimos 7 dias</option>
          <option value="30d">Últimos 30 dias</option>
          <option value="90d">Últimos 90 dias</option>
          <option value="all">Todo o histórico</option>
          <option value="custom">Personalizado</option>
        </select>

        <select v-model="filterProject" class="select filter-select" aria-label="Projeto" @change="refreshAll()">
          <option value="">Todos os projetos</option>
          <option v-for="p in projects" :key="p.slug" :value="p.slug">{{ p.name }}</option>
        </select>

        <input
          v-model="filterTerm"
          class="input filter-search"
          placeholder="Filtrar por termo..."
          @keyup.enter="refreshAll()"
        />

        <button
          type="button"
          class="btn-ghost"
          @click="showAdvancedFilters = !showAdvancedFilters"
        >
          Mais filtros
          <span v-if="activeAdvancedCount > 0" class="badge badge-primary">{{ activeAdvancedCount }}</span>
        </button>

        <button v-if="hasAnyFilter" type="button" class="btn-ghost" @click="clearFilters">
          Limpar
        </button>
      </div>

      <div v-if="preset === 'custom' || showAdvancedFilters" class="filter-advanced">
        <template v-if="preset === 'custom'">
          <label class="lbl">
            De
            <input v-model="customFrom" type="date" class="input" @change="refreshAll()" />
          </label>
          <label class="lbl">
            Até
            <input v-model="customTo" type="date" class="input" @change="refreshAll()" />
          </label>
        </template>

        <label class="lbl">
          Agrupamento
          <select v-model="granularity" class="select" @change="refreshAll()">
            <option value="day">Por dia</option>
            <option value="week">Por semana</option>
            <option value="month">Por mês</option>
          </select>
        </label>

        <label class="lbl">
          Perfil
          <select v-model="filterRole" class="select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="cliente">Cliente</option>
            <option value="suporte">Suporte</option>
            <option value="admin">Admin</option>
          </select>
        </label>

        <label class="lbl">
          Status
          <select v-model="filterStatus" class="select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="answered">Respondidas</option>
            <option value="abstained">Sem resposta</option>
            <option value="error">Com erro</option>
          </select>
        </label>

        <label class="lbl">
          Feedback
          <select v-model="filterFeedback" class="select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="positive">Positivo</option>
            <option value="negative">Negativo</option>
            <option value="none">Sem avaliação</option>
          </select>
        </label>

        <label class="lbl">
          Provedor
          <select v-model="filterProvider" class="select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="gemini">Gemini</option>
            <option value="ollama">Ollama</option>
            <option value="short_circuit">Short-circuit</option>
          </select>
        </label>
      </div>
    </section>

    <!-- KPI CARDS -->
    <section v-if="overview" class="kpi-grid">
      <div class="card kpi-card">
        <span class="kpi-label">Total de perguntas</span>
        <strong class="kpi-val tabular-nums">{{ overview.total_queries }}</strong>
        <span class="field-hint">{{ overview.unique_users }} usuário(s) único(s)</span>
      </div>

      <div class="card kpi-card">
        <span class="kpi-label">Taxa de resposta</span>
        <strong class="kpi-val tabular-nums">{{ answeredRate }}%</strong>
        <div class="kpi-bar">
          <div class="kpi-bar-fill" :style="{ width: `${answeredRate}%`, background: 'var(--primary)' }"></div>
        </div>
        <span class="field-hint">{{ overview.abstention_rate }}% lacunas · {{ overview.error_rate }}% erros</span>
      </div>

      <div class="card kpi-card">
        <span class="kpi-label">Aprovação</span>
        <strong class="kpi-val tabular-nums">
          {{ overview.approval_rate !== null ? `${overview.approval_rate}%` : "—" }}
        </strong>
        <div v-if="overview.approval_rate !== null" class="kpi-bar">
          <div class="kpi-bar-fill" :style="{ width: `${overview.approval_rate}%`, background: 'var(--success)' }"></div>
        </div>
        <span class="field-hint">{{ overview.positive_feedback }} positivas · {{ overview.negative_feedback }} negativas</span>
      </div>

      <div class="card kpi-card">
        <span class="kpi-label">Latência mediana</span>
        <strong class="kpi-val tabular-nums">
          {{ overview.p50_total_ms !== null ? `${overview.p50_total_ms} ms` : "—" }}
        </strong>
        <span class="field-hint">
          Primeiro token: {{ overview.p50_ttft_ms !== null ? `${overview.p50_ttft_ms} ms` : "—" }}
        </span>
      </div>
    </section>

    <!-- ABAS DE VISUALIZAÇÃO (ELIMINA EMPILHAMENTO) -->
    <div style="margin-bottom: 1.15rem">
      <div class="segmented-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          class="segmented-tab"
          :class="{ active: activeView === 'charts' }"
          @click="activeView = 'charts'"
        >
          Gráficos
        </button>
        <button
          type="button"
          role="tab"
          class="segmented-tab"
          :class="{ active: activeView === 'insights' }"
          @click="activeView = 'insights'"
        >
          Temas e lacunas
        </button>
        <button
          type="button"
          role="tab"
          class="segmented-tab"
          :class="{ active: activeView === 'history' }"
          @click="activeView = 'history'"
        >
          Histórico ({{ queriesPage.total }})
        </button>
      </div>
    </div>

    <!-- ABA 1: GRÁFICOS -->
    <template v-if="activeView === 'charts'">
      <section class="card" style="margin-bottom: 1.25rem">
        <div class="chart-header">
          <div>
            <h3 style="margin: 0">Evolução de consultas</h3>
            <span class="field-hint">Volume respondido versus perguntas sem resposta no período</span>
          </div>
          <div class="chart-legend">
            <span class="legend-item"><i class="dot" style="background: var(--primary)"></i> Respondidas</span>
            <span class="legend-item"><i class="dot" style="background: var(--warn)"></i> Sem resposta</span>
          </div>
        </div>

        <div v-if="series.length === 0" class="empty-box">
          Sem dados suficientes para exibir o gráfico neste período.
        </div>

        <div v-else class="svg-chart-wrap">
          <svg :viewBox="`0 0 ${chartW} ${chartH}`" class="svg-chart" role="img" aria-label="Gráfico de evolução de consultas">
            <!-- Linhas horizontais de grade -->
            <g v-for="tick in yTicks" :key="tick">
              <line
                :x1="padL"
                :x2="chartW - padR"
                :y1="padT + plotH - (tick / maxSeriesTotal) * plotH"
                :y2="padT + plotH - (tick / maxSeriesTotal) * plotH"
                stroke="var(--border)"
                stroke-dasharray="3 3"
              />
              <text
                :x="padL - 8"
                :y="padT + plotH - (tick / maxSeriesTotal) * plotH + 4"
                text-anchor="end"
                class="chart-axis-text"
              >
                {{ tick }}
              </text>
            </g>

            <!-- Barras empilhadas -->
            <g
              v-for="bar in seriesBars"
              :key="bar.idx"
              class="chart-bar-group"
              @mouseenter="hoveredBarIdx = bar.idx"
              @mouseleave="hoveredBarIdx = null"
            >
              <rect
                v-if="bar.answeredH > 0"
                :x="bar.x"
                :y="bar.answeredY"
                :width="bar.barW"
                :height="bar.answeredH"
                rx="4"
                fill="var(--primary)"
                :opacity="hoveredBarIdx === null || hoveredBarIdx === bar.idx ? 1 : 0.45"
              />
              <rect
                v-if="bar.abstainedH > 0"
                :x="bar.x"
                :y="bar.abstainedY"
                :width="bar.barW"
                :height="bar.abstainedH"
                rx="4"
                fill="var(--warn)"
                :opacity="hoveredBarIdx === null || hoveredBarIdx === bar.idx ? 1 : 0.45"
              />
              <text
                v-if="bar.showLabel"
                :x="bar.x + bar.barW / 2"
                :y="chartH - 6"
                text-anchor="middle"
                class="chart-axis-text"
              >
                {{ bar.label }}
              </text>
            </g>
          </svg>

          <div v-if="hoveredBarIdx !== null && seriesBars[hoveredBarIdx]" class="chart-tooltip tabular-nums">
            <strong>{{ seriesBars[hoveredBarIdx]!.label }}</strong>
            <span>{{ seriesBars[hoveredBarIdx]!.total }} total</span>
            <span style="color: var(--primary)">{{ seriesBars[hoveredBarIdx]!.answered }} respondidas</span>
            <span style="color: var(--warn)">{{ seriesBars[hoveredBarIdx]!.abstained }} sem resposta</span>
          </div>
        </div>
      </section>

      <div class="analytics-two-col">
        <!-- DONUT CHART -->
        <section class="card">
          <h3 style="margin: 0 0 0.2rem">Distribuição de resultados</h3>
          <span class="field-hint">Proporção de cobertura da documentação</span>

          <div v-if="!overview || overview.total_queries === 0" class="empty-box">
            Nenhuma consulta registrada.
          </div>

          <div v-else class="donut-layout">
            <svg viewBox="0 0 140 140" class="donut-svg" role="img" aria-label="Distribuição de resultados">
              <circle
                cx="70"
                cy="70"
                r="56"
                fill="none"
                stroke="var(--surface-alt)"
                stroke-width="16"
              />
              <circle
                v-for="seg in donutSegments"
                :key="seg.label"
                cx="70"
                cy="70"
                r="56"
                fill="none"
                :stroke="seg.color"
                stroke-width="16"
                :stroke-dasharray="seg.dasharray"
                :stroke-dashoffset="seg.dashoffset"
                transform="rotate(-90 70 70)"
              />
              <text x="70" y="67" text-anchor="middle" class="donut-total">
                {{ overview.total_queries }}
              </text>
              <text x="70" y="83" text-anchor="middle" class="donut-sub">
                consultas
              </text>
            </svg>

            <div class="donut-legend">
              <div class="donut-row">
                <span class="legend-item"><i class="dot" style="background: var(--primary)"></i> Respondidas</span>
                <strong class="tabular-nums">{{ answeredRate }}%</strong>
              </div>
              <div class="donut-row">
                <span class="legend-item"><i class="dot" style="background: var(--warn)"></i> Sem resposta</span>
                <strong class="tabular-nums">{{ overview.abstention_rate }}%</strong>
              </div>
              <div class="donut-row">
                <span class="legend-item"><i class="dot" style="background: var(--danger)"></i> Erros</span>
                <strong class="tabular-nums">{{ overview.error_rate }}%</strong>
              </div>
            </div>
          </div>
        </section>

        <!-- BARRAS HORIZONTAIS: DOCUMENTOS MAIS CITADOS -->
        <section class="card">
          <h3 style="margin: 0 0 0.2rem">Documentos mais citados</h3>
          <span class="field-hint">Fontes com maior volume de referências nas respostas</span>

          <div v-if="topDocs.length === 0" class="empty-box">
            Nenhuma citação registrada.
          </div>

          <div v-else class="hbar-list">
            <div v-for="d in topDocs.slice(0, 7)" :key="`${d.project_slug}_${d.doc_key}`" class="hbar-item">
              <div class="hbar-meta">
                <span class="hbar-title">{{ d.title }}</span>
                <strong class="tabular-nums">{{ d.citations }}</strong>
              </div>
              <div class="hbar-track">
                <div
                  class="hbar-fill"
                  :style="{ width: `${Math.max((d.citations / maxDocCitations) * 100, 6)}%` }"
                ></div>
              </div>
              <div class="field-hint">{{ d.project_slug }} · {{ d.visibility === "internal" ? "Interno" : "Público" }}</div>
            </div>
          </div>
        </section>
      </div>
    </template>

    <!-- ABA 2: TEMAS E LACUNAS -->
    <div v-else-if="activeView === 'insights'" class="analytics-two-col">
      <section class="card">
        <div class="chart-header">
          <div>
            <h3 style="margin: 0">Termos mais buscados</h3>
            <span class="field-hint">Clique em um termo para filtrar os dados</span>
          </div>
          <label style="font-size: 0.8rem; display: flex; align-items: center; gap: 0.35rem; cursor: pointer">
            <input v-model="colorByAbstention" type="checkbox" />
            Colorir por lacuna
          </label>
        </div>

        <div v-if="words.length === 0" class="empty-box">
          Nenhum termo registrado para os filtros atuais.
        </div>

        <div v-else class="wordcloud-cloud">
          <button
            v-for="w in words"
            :key="w.term"
            type="button"
            class="word-pill"
            :class="{ selected: filterTerm === w.term }"
            :style="{ fontSize: wordFontSize(w.frequency), color: wordColor(w) }"
            :title="`${w.term}: ${w.frequency}x (${w.abstained_count} sem resposta)`"
            @click="toggleWordFilter(w.term)"
          >
            {{ w.term }}
          </button>
        </div>
      </section>

      <section class="card">
        <div class="chart-header">
          <h3 style="margin: 0">Grupos de dúvidas</h3>
          <div style="display: flex; gap: 0.35rem; flex-wrap: wrap">
            <button
              type="button"
              class="btn-ghost btn-sm"
              :class="{ 'seg-active': segmentSort === 'volume' }"
              @click="changeSegmentTab('volume')"
            >
              Frequentes
            </button>
            <button
              type="button"
              class="btn-ghost btn-sm"
              :class="{ 'seg-active': segmentSort === 'abstention' }"
              @click="changeSegmentTab('abstention')"
            >
              Lacunas
            </button>
            <button
              type="button"
              class="btn-ghost btn-sm"
              :class="{ 'seg-active': segmentSort === 'negative' }"
              @click="changeSegmentTab('negative')"
            >
              Negativos
            </button>
          </div>
        </div>

        <div v-if="segments.length === 0" class="empty-box">
          Nenhuma pergunta encontrada neste período.
        </div>

        <div v-else class="segments-list">
          <div v-for="seg in segments" :key="seg.cluster_id" class="segment-item">
            <div class="segment-head" @click="toggleCluster(seg.cluster_id)">
              <div>
                <strong>{{ seg.representative_question }}</strong>
                <div class="field-hint" style="margin-top: 0.15rem">
                  {{ seg.top_projects.join(", ") }}
                </div>
              </div>
              <div style="display: flex; align-items: center; gap: 0.35rem; flex-shrink: 0">
                <span class="badge badge-primary tabular-nums">{{ seg.count }}x</span>
                <span v-if="seg.abstention_rate > 0" class="badge badge-warn tabular-nums">
                  {{ seg.abstention_rate }}% lacuna
                </span>
                <span v-if="seg.negative_feedback_rate > 0" class="badge badge-danger tabular-nums">
                  {{ seg.negative_feedback_rate }}% neg.
                </span>
              </div>
            </div>

            <ul v-if="expandedClusters.has(seg.cluster_id)" class="segment-samples">
              <li v-for="smp in seg.sample_questions" :key="smp.query_id">
                “{{ smp.question }}”
                <span class="field-hint">
                  — {{ smp.project_slug }} · {{ new Date(smp.created_at).toLocaleDateString("pt-BR") }}
                </span>
              </li>
            </ul>
          </div>
        </div>
      </section>
    </div>

    <!-- ABA 3: HISTÓRICO -->
    <section v-else class="card">
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Data</th>
              <th>Projeto</th>
              <th>Perfil</th>
              <th>Pergunta</th>
              <th>Status</th>
              <th>Provedor</th>
              <th>Avaliação</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="queriesPage.items.length === 0">
              <td colspan="7" style="color: var(--text-muted)">Nenhuma consulta encontrada.</td>
            </tr>
            <tr v-for="q in queriesPage.items" :key="q.id">
              <td class="field-hint">{{ new Date(q.created_at).toLocaleString("pt-BR") }}</td>
              <td><code>{{ q.project_slug }}</code></td>
              <td>{{ q.user_role }}</td>
              <td style="max-width: 360px">{{ q.question }}</td>
              <td>
                <span v-if="q.error_code" class="badge badge-danger">Erro</span>
                <span v-else-if="q.abstained" class="badge badge-warn">Sem resposta</span>
                <span v-else class="badge badge-success">Respondida</span>
              </td>
              <td class="field-hint">{{ q.provider ?? "—" }}</td>
              <td>
                <span v-if="q.feedback === 1" class="badge badge-success">Útil</span>
                <span v-else-if="q.feedback === -1" class="badge badge-danger">Imprecisa</span>
                <span v-else class="field-hint">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.filter-panel {
  padding: 0.9rem 1.1rem;
  margin-bottom: 1.25rem;
}
.filter-primary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.6rem;
}
.filter-select {
  width: auto;
  min-width: 165px;
}
.filter-search {
  flex: 1;
  min-width: 180px;
}
.filter-advanced {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 0.75rem;
  margin-top: 0.9rem;
  padding-top: 0.9rem;
  border-top: 1px solid var(--border);
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 1rem;
  margin-bottom: 1.25rem;
}
.kpi-card {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}
.kpi-label {
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--text-muted);
}
.kpi-val {
  font-size: 1.75rem;
  line-height: 1.15;
  letter-spacing: -0.03em;
}
.kpi-bar {
  height: 5px;
  border-radius: 999px;
  background: var(--surface-alt);
  overflow: hidden;
  margin: 0.15rem 0;
}
.kpi-bar-fill {
  height: 100%;
  border-radius: 999px;
  transition: width 300ms ease;
}
.analytics-two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1.25rem;
}
@media (max-width: 960px) {
  .analytics-two-col {
    grid-template-columns: 1fr;
  }
}
.chart-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin-bottom: 1rem;
}
.chart-legend {
  display: flex;
  align-items: center;
  gap: 1rem;
  font-size: 0.8rem;
  color: var(--text-muted);
}
.legend-item {
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
}
.dot {
  width: 9px;
  height: 9px;
  border-radius: 999px;
  display: inline-block;
}
.svg-chart-wrap {
  position: relative;
}
.svg-chart {
  width: 100%;
  height: auto;
  display: block;
}
.chart-axis-text {
  font-size: 11px;
  fill: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
.chart-bar-group {
  cursor: pointer;
}
.chart-tooltip {
  margin-top: 0.65rem;
  display: inline-flex;
  gap: 0.85rem;
  align-items: center;
  padding: 0.4rem 0.75rem;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.8rem;
}
.donut-layout {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 2rem;
  padding: 1rem 0;
  flex-wrap: wrap;
}
.donut-svg {
  width: 160px;
  height: 160px;
  flex-shrink: 0;
}
.donut-total {
  font-size: 22px;
  font-weight: 700;
  fill: var(--text);
  font-variant-numeric: tabular-nums;
}
.donut-sub {
  font-size: 11px;
  fill: var(--text-muted);
}
.donut-legend {
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
  min-width: 170px;
}
.donut-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 1rem;
  font-size: 0.86rem;
}
.hbar-list {
  display: flex;
  flex-direction: column;
  gap: 0.85rem;
  margin-top: 1rem;
}
.hbar-item {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.hbar-meta {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 0.75rem;
  font-size: 0.85rem;
}
.hbar-title {
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.hbar-track {
  height: 7px;
  border-radius: 999px;
  background: var(--surface-alt);
  overflow: hidden;
}
.hbar-fill {
  height: 100%;
  border-radius: 999px;
  background: var(--primary);
}
.empty-box {
  padding: 2.5rem 1rem;
  text-align: center;
  color: var(--text-muted);
  font-size: 0.88rem;
}
.wordcloud-cloud {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 0.5rem 0.75rem;
  padding: 1.25rem;
  min-height: 220px;
  background: var(--surface-alt);
  border-radius: var(--radius-sm);
}
.word-pill {
  background: transparent;
  border: 1px solid transparent;
  cursor: pointer;
  font-weight: 600;
  padding: 0.15rem 0.45rem;
  border-radius: 6px;
  transition: transform 140ms ease, background-color 140ms ease;
}
.word-pill:hover {
  transform: scale(1.06);
  background: var(--surface);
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
  gap: 0.6rem;
  max-height: 380px;
  overflow-y: auto;
}
.segment-item {
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  padding: 0.75rem 0.9rem;
}
.segment-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 0.75rem;
  cursor: pointer;
}
.segment-samples {
  margin: 0.6rem 0 0;
  padding-left: 1.15rem;
  font-size: 0.82rem;
}
</style>
