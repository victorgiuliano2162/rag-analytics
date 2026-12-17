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
  <div class="max-w-7xl mx-auto px-4 lg:px-8 py-7 space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold m-0">Dashboard</h2>
        <p class="text-sm text-[#64748B] dark:text-[#94A3B8] mt-1 mb-0">
          Desempenho das respostas, temas frequentes e lacunas
        </p>
      </div>
      <div class="flex items-center gap-2.5 flex-wrap">
        <button type="button" class="ui-btn-secondary" @click="exportEvalYaml">
          Exportar YAML
        </button>
        <button type="button" class="ui-btn" :disabled="loading" @click="refreshAll">
          {{ loading ? "Atualizando..." : "Atualizar" }}
        </button>
      </div>
    </div>

    <!-- FILTROS COMPACTOS -->
    <section class="ui-card p-4 space-y-3.5">
      <div class="flex flex-wrap items-center gap-2.5">
        <select
          v-model="preset"
          class="ui-select w-auto min-w-[165px]"
          aria-label="Período"
          @change="preset !== 'custom' && refreshAll()"
        >
          <option value="7d">Últimos 7 dias</option>
          <option value="30d">Últimos 30 dias</option>
          <option value="90d">Últimos 90 dias</option>
          <option value="all">Todo o histórico</option>
          <option value="custom">Personalizado</option>
        </select>

        <select
          v-model="filterProject"
          class="ui-select w-auto min-w-[180px]"
          aria-label="Projeto"
          @change="refreshAll()"
        >
          <option value="">Todos os projetos</option>
          <option v-for="p in projects" :key="p.slug" :value="p.slug">{{ p.name }}</option>
        </select>

        <input
          v-model="filterTerm"
          class="ui-input flex-1 min-w-[200px]"
          placeholder="Filtrar por termo..."
          @keyup.enter="refreshAll()"
        />

        <button
          type="button"
          class="ui-btn-secondary"
          @click="showAdvancedFilters = !showAdvancedFilters"
        >
          Mais filtros
          <span v-if="activeAdvancedCount > 0" class="ui-badge ui-badge-primary">
            {{ activeAdvancedCount }}
          </span>
        </button>

        <button v-if="hasAnyFilter" type="button" class="ui-btn-ghost" @click="clearFilters">
          Limpar
        </button>
      </div>

      <div
        v-if="preset === 'custom' || showAdvancedFilters"
        class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 pt-3.5 border-t border-[#E2E8F0] dark:border-[#1E293B]"
      >
        <template v-if="preset === 'custom'">
          <label class="ui-label">
            De
            <input v-model="customFrom" type="date" class="ui-input" @change="refreshAll()" />
          </label>
          <label class="ui-label">
            Até
            <input v-model="customTo" type="date" class="ui-input" @change="refreshAll()" />
          </label>
        </template>

        <label class="ui-label">
          Agrupamento
          <select v-model="granularity" class="ui-select" @change="refreshAll()">
            <option value="day">Por dia</option>
            <option value="week">Por semana</option>
            <option value="month">Por mês</option>
          </select>
        </label>

        <label class="ui-label">
          Perfil
          <select v-model="filterRole" class="ui-select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="cliente">Cliente</option>
            <option value="suporte">Suporte</option>
            <option value="admin">Admin</option>
          </select>
        </label>

        <label class="ui-label">
          Status
          <select v-model="filterStatus" class="ui-select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="answered">Respondidas</option>
            <option value="abstained">Sem resposta</option>
            <option value="error">Com erro</option>
          </select>
        </label>

        <label class="ui-label">
          Feedback
          <select v-model="filterFeedback" class="ui-select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="positive">Positivo</option>
            <option value="negative">Negativo</option>
            <option value="none">Sem avaliação</option>
          </select>
        </label>

        <label class="ui-label">
          Provedor
          <select v-model="filterProvider" class="ui-select" @change="refreshAll()">
            <option value="">Todos</option>
            <option value="gemini">Gemini</option>
            <option value="ollama">Ollama</option>
            <option value="short_circuit">Short-circuit</option>
          </select>
        </label>
      </div>
    </section>

    <!-- KPI CARDS -->
    <section v-if="overview" class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <div class="ui-card p-5 flex flex-col gap-1.5">
        <span class="text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">
          Total de perguntas
        </span>
        <strong class="text-3xl font-bold text-[#1B2559] dark:text-[#F8FAFC] tabular-nums">
          {{ overview.total_queries }}
        </strong>
        <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
          {{ overview.unique_users }} usuário(s) único(s)
        </span>
      </div>

      <div class="ui-card p-5 flex flex-col gap-1.5">
        <span class="text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">
          Taxa de resposta
        </span>
        <strong class="text-3xl font-bold text-[#1B2559] dark:text-[#F8FAFC] tabular-nums">
          {{ answeredRate }}%
        </strong>
        <div class="h-1.5 w-full rounded-full bg-[#F1F5F9] dark:bg-[#1E293B] overflow-hidden my-0.5">
          <div
            class="h-full rounded-full bg-[#2563EB] dark:bg-[#3B82F6] transition-all"
            :style="{ width: `${answeredRate}%` }"
          ></div>
        </div>
        <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
          {{ overview.abstention_rate }}% lacunas · {{ overview.error_rate }}% erros
        </span>
      </div>

      <div class="ui-card p-5 flex flex-col gap-1.5">
        <span class="text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">Aprovação</span>
        <strong class="text-3xl font-bold text-[#1B2559] dark:text-[#F8FAFC] tabular-nums">
          {{ overview.approval_rate !== null ? `${overview.approval_rate}%` : "—" }}
        </strong>
        <div
          v-if="overview.approval_rate !== null"
          class="h-1.5 w-full rounded-full bg-[#F1F5F9] dark:bg-[#1E293B] overflow-hidden my-0.5"
        >
          <div
            class="h-full rounded-full bg-[#059669] dark:bg-[#34D399] transition-all"
            :style="{ width: `${overview.approval_rate}%` }"
          ></div>
        </div>
        <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
          {{ overview.positive_feedback }} positivas · {{ overview.negative_feedback }} negativas
        </span>
      </div>

      <div class="ui-card p-5 flex flex-col gap-1.5">
        <span class="text-xs font-medium text-[#64748B] dark:text-[#94A3B8]">
          Latência mediana
        </span>
        <strong class="text-3xl font-bold text-[#1B2559] dark:text-[#F8FAFC] tabular-nums">
          {{ overview.p50_total_ms !== null ? `${overview.p50_total_ms} ms` : "—" }}
        </strong>
        <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
          Primeiro token: {{ overview.p50_ttft_ms !== null ? `${overview.p50_ttft_ms} ms` : "—" }}
        </span>
      </div>
    </section>

    <!-- ABAS DE VISUALIZAÇÃO -->
    <div>
      <div
        class="inline-flex rounded-xl border border-[#E2E8F0] dark:border-[#1E293B] bg-white dark:bg-[#111827] p-1 gap-1"
        role="tablist"
      >
        <button
          type="button"
          role="tab"
          class="px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer"
          :class="
            activeView === 'charts'
              ? 'bg-[#2563EB] text-white shadow-xs'
              : 'text-[#64748B] dark:text-[#94A3B8] hover:text-[#1B2559] dark:hover:text-[#F8FAFC]'
          "
          @click="activeView = 'charts'"
        >
          Gráficos
        </button>
        <button
          type="button"
          role="tab"
          class="px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer"
          :class="
            activeView === 'insights'
              ? 'bg-[#2563EB] text-white shadow-xs'
              : 'text-[#64748B] dark:text-[#94A3B8] hover:text-[#1B2559] dark:hover:text-[#F8FAFC]'
          "
          @click="activeView = 'insights'"
        >
          Temas e lacunas
        </button>
        <button
          type="button"
          role="tab"
          class="px-4 py-2 rounded-lg text-sm font-medium transition cursor-pointer"
          :class="
            activeView === 'history'
              ? 'bg-[#2563EB] text-white shadow-xs'
              : 'text-[#64748B] dark:text-[#94A3B8] hover:text-[#1B2559] dark:hover:text-[#F8FAFC]'
          "
          @click="activeView = 'history'"
        >
          Histórico ({{ queriesPage.total }})
        </button>
      </div>
    </div>

    <!-- ABA 1: GRÁFICOS -->
    <template v-if="activeView === 'charts'">
      <section class="ui-card p-6">
        <div class="flex flex-wrap items-start justify-between gap-4 mb-4">
          <div>
            <h3 class="text-base font-semibold m-0">Evolução de consultas</h3>
            <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              Volume respondido versus perguntas sem resposta no período
            </span>
          </div>
          <div class="flex items-center gap-4 text-xs text-[#64748B] dark:text-[#94A3B8]">
            <span class="inline-flex items-center gap-1.5">
              <i class="w-2.5 h-2.5 rounded-full bg-[#2563EB] dark:bg-[#3B82F6] inline-block"></i>
              Respondidas
            </span>
            <span class="inline-flex items-center gap-1.5">
              <i class="w-2.5 h-2.5 rounded-full bg-[#D97706] dark:bg-[#FBBF24] inline-block"></i>
              Sem resposta
            </span>
          </div>
        </div>

        <div
          v-if="series.length === 0"
          class="rounded-xl border border-dashed border-[#E2E8F0] dark:border-[#26334D] py-10 text-center text-sm text-[#64748B] dark:text-[#94A3B8]"
        >
          Sem dados suficientes para exibir o gráfico neste período.
        </div>

        <div v-else class="space-y-3">
          <svg
            :viewBox="`0 0 ${chartW} ${chartH}`"
            class="w-full h-auto max-h-[260px]"
            role="img"
            aria-label="Gráfico de evolução de consultas"
          >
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

            <g
              v-for="bar in seriesBars"
              :key="bar.idx"
              class="cursor-pointer"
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

          <div
            v-if="hoveredBarIdx !== null && seriesBars[hoveredBarIdx]"
            class="inline-flex flex-wrap items-center gap-3 rounded-lg border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A] px-3 py-1.5 text-xs tabular-nums"
          >
            <strong>{{ seriesBars[hoveredBarIdx]!.label }}</strong>
            <span>{{ seriesBars[hoveredBarIdx]!.total }} total</span>
            <span class="text-[#2563EB] dark:text-[#60A5FA]">
              {{ seriesBars[hoveredBarIdx]!.answered }} respondidas
            </span>
            <span class="text-[#D97706] dark:text-[#FBBF24]">
              {{ seriesBars[hoveredBarIdx]!.abstained }} sem resposta
            </span>
          </div>
        </div>
      </section>

      <div class="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <!-- DONUT CHART -->
        <section class="ui-card p-6">
          <h3 class="text-base font-semibold m-0">Distribuição de resultados</h3>
          <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
            Proporção de cobertura da documentação
          </span>

          <div
            v-if="!overview || overview.total_queries === 0"
            class="mt-4 rounded-xl border border-dashed border-[#E2E8F0] dark:border-[#26334D] py-10 text-center text-sm text-[#64748B] dark:text-[#94A3B8]"
          >
            Nenhuma consulta registrada.
          </div>

          <div v-else class="mt-6 flex flex-wrap items-center justify-around gap-6">
            <svg
              viewBox="0 0 140 140"
              class="w-36 h-36 shrink-0"
              role="img"
              aria-label="Distribuição de resultados"
            >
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

            <div class="flex-1 min-w-[180px] space-y-3 text-sm">
              <div class="flex items-center justify-between gap-4">
                <span class="inline-flex items-center gap-2 text-[#475569] dark:text-[#CBD5E1]">
                  <i class="w-2.5 h-2.5 rounded-full bg-[#2563EB] dark:bg-[#3B82F6] inline-block"></i>
                  Respondidas
                </span>
                <strong class="tabular-nums">{{ answeredRate }}%</strong>
              </div>
              <div class="flex items-center justify-between gap-4">
                <span class="inline-flex items-center gap-2 text-[#475569] dark:text-[#CBD5E1]">
                  <i class="w-2.5 h-2.5 rounded-full bg-[#D97706] dark:bg-[#FBBF24] inline-block"></i>
                  Sem resposta
                </span>
                <strong class="tabular-nums">{{ overview.abstention_rate }}%</strong>
              </div>
              <div class="flex items-center justify-between gap-4">
                <span class="inline-flex items-center gap-2 text-[#475569] dark:text-[#CBD5E1]">
                  <i class="w-2.5 h-2.5 rounded-full bg-[#DC2626] dark:bg-[#F87171] inline-block"></i>
                  Erros
                </span>
                <strong class="tabular-nums">{{ overview.error_rate }}%</strong>
              </div>
            </div>
          </div>
        </section>

        <!-- BARRAS HORIZONTAIS: DOCUMENTOS MAIS CITADOS -->
        <section class="ui-card p-6">
          <h3 class="text-base font-semibold m-0">Documentos mais citados</h3>
          <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
            Fontes com maior volume de referências nas respostas
          </span>

          <div
            v-if="topDocs.length === 0"
            class="mt-4 rounded-xl border border-dashed border-[#E2E8F0] dark:border-[#26334D] py-10 text-center text-sm text-[#64748B] dark:text-[#94A3B8]"
          >
            Nenhuma citação registrada.
          </div>

          <div v-else class="mt-5 space-y-3.5">
            <div
              v-for="d in topDocs.slice(0, 7)"
              :key="`${d.project_slug}_${d.doc_key}`"
              class="space-y-1"
            >
              <div class="flex items-center justify-between gap-2 text-sm">
                <span class="font-medium text-[#1B2559] dark:text-[#F8FAFC] truncate">
                  {{ d.title }}
                </span>
                <strong class="tabular-nums text-xs shrink-0">{{ d.citations }}</strong>
              </div>
              <div class="h-2 w-full rounded-full bg-[#F1F5F9] dark:bg-[#1E293B] overflow-hidden">
                <div
                  class="h-full rounded-full bg-[#2563EB] dark:bg-[#3B82F6]"
                  :style="{ width: `${Math.max((d.citations / maxDocCitations) * 100, 6)}%` }"
                ></div>
              </div>
              <div class="text-[11.5px] text-[#64748B] dark:text-[#94A3B8]">
                {{ d.project_slug }} · {{ d.visibility === "internal" ? "Interno" : "Público" }}
              </div>
            </div>
          </div>
        </section>
      </div>
    </template>

    <!-- ABA 2: TEMAS E LACUNAS -->
    <section v-else-if="activeView === 'insights'" class="ui-card p-6 space-y-5">
      <div class="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h3 class="text-base font-semibold m-0">Temas e lacunas</h3>
          <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
            Selecione um termo para filtrar os grupos de dúvidas e identificar lacunas
          </span>
        </div>
        <div class="flex items-center gap-3 flex-wrap">
          <label class="text-xs flex items-center gap-1.5 cursor-pointer text-[#64748B] dark:text-[#94A3B8]">
            <input v-model="colorByAbstention" type="checkbox" class="rounded border-[#CBD5E1]" />
            Destacar lacunas
          </label>
          <div class="flex gap-1.5 flex-wrap">
            <button
              type="button"
              class="ui-btn-ghost ui-btn-sm"
              :class="
                segmentSort === 'volume'
                  ? '!bg-[#EFF6FF] dark:!bg-[#2563EB]/20 !text-[#2563EB] dark:!text-[#60A5FA]'
                  : ''
              "
              @click="changeSegmentTab('volume')"
            >
              Frequentes
            </button>
            <button
              type="button"
              class="ui-btn-ghost ui-btn-sm"
              :class="
                segmentSort === 'abstention'
                  ? '!bg-[#EFF6FF] dark:!bg-[#2563EB]/20 !text-[#2563EB] dark:!text-[#60A5FA]'
                  : ''
              "
              @click="changeSegmentTab('abstention')"
            >
              Lacunas
            </button>
            <button
              type="button"
              class="ui-btn-ghost ui-btn-sm"
              :class="
                segmentSort === 'negative'
                  ? '!bg-[#EFF6FF] dark:!bg-[#2563EB]/20 !text-[#2563EB] dark:!text-[#60A5FA]'
                  : ''
              "
              @click="changeSegmentTab('negative')"
            >
              Negativos
            </button>
          </div>
        </div>
      </div>

      <div v-if="words.length > 0" class="flex flex-wrap gap-2">
        <button
          v-for="w in words"
          :key="w.term"
          type="button"
          class="inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium transition cursor-pointer"
          :class="
            filterTerm === w.term
              ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20 text-[#2563EB] dark:text-[#60A5FA]'
              : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31] text-[#334155] dark:text-[#CBD5E1] hover:border-[#2563EB]'
          "
          :style="colorByAbstention ? { borderColor: wordColor(w), color: wordColor(w) } : {}"
          :title="`${w.term}: ${w.frequency}x (${w.abstained_count} sem resposta)`"
          @click="toggleWordFilter(w.term)"
        >
          <span>{{ w.term }}</span>
          <span class="text-[11px] opacity-70 tabular-nums">{{ w.frequency }}</span>
        </button>
      </div>

      <div
        v-if="segments.length === 0"
        class="rounded-xl border border-dashed border-[#E2E8F0] dark:border-[#26334D] py-10 text-center text-sm text-[#64748B] dark:text-[#94A3B8]"
      >
        Nenhuma pergunta encontrada para os filtros selecionados.
      </div>

      <div v-else class="space-y-2.5">
        <div
          v-for="seg in segments"
          :key="seg.cluster_id"
          class="rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC]/70 dark:bg-[#0B0F1A]/60 p-4"
        >
          <div
            class="flex items-start justify-between gap-3 cursor-pointer"
            @click="toggleCluster(seg.cluster_id)"
          >
            <div>
              <strong class="text-sm font-semibold text-[#1B2559] dark:text-[#F8FAFC]">
                {{ seg.representative_question }}
              </strong>
              <div class="text-xs text-[#64748B] dark:text-[#94A3B8] mt-1">
                {{ seg.top_projects.join(", ") }}
              </div>
            </div>
            <div class="flex items-center gap-1.5 shrink-0">
              <span class="ui-badge ui-badge-primary tabular-nums">{{ seg.count }}x</span>
              <span v-if="seg.abstention_rate > 0" class="ui-badge ui-badge-warn tabular-nums">
                {{ seg.abstention_rate }}% lacuna
              </span>
              <span
                v-if="seg.negative_feedback_rate > 0"
                class="ui-badge ui-badge-danger tabular-nums"
              >
                {{ seg.negative_feedback_rate }}% neg.
              </span>
            </div>
          </div>

          <ul
            v-if="expandedClusters.has(seg.cluster_id)"
            class="mt-3 pl-4 space-y-1 text-xs text-[#475569] dark:text-[#CBD5E1] list-disc"
          >
            <li v-for="smp in seg.sample_questions" :key="smp.query_id">
              “{{ smp.question }}”
              <span class="text-[#64748B] dark:text-[#94A3B8]">
                — {{ smp.project_slug }} · {{ new Date(smp.created_at).toLocaleDateString("pt-BR") }}
              </span>
            </li>
          </ul>
        </div>
      </div>
    </section>

    <!-- ABA 3: HISTÓRICO -->
    <section v-else class="ui-card overflow-hidden">
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse text-sm">
          <thead>
            <tr
              class="border-b border-[#E2E8F0] dark:border-[#1E293B] bg-[#F8FAFC] dark:bg-[#151E31] text-xs font-semibold uppercase tracking-wider text-[#64748B] dark:text-[#94A3B8]"
            >
              <th class="px-5 py-3">Data</th>
              <th class="px-5 py-3">Projeto</th>
              <th class="px-5 py-3">Perfil</th>
              <th class="px-5 py-3">Pergunta</th>
              <th class="px-5 py-3">Status</th>
              <th class="px-5 py-3">Provedor</th>
              <th class="px-5 py-3">Avaliação</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#E2E8F0] dark:divide-[#1E293B]">
            <tr v-if="queriesPage.items.length === 0">
              <td colspan="7" class="px-5 py-8 text-center text-[#64748B] dark:text-[#94A3B8]">
                Nenhuma consulta encontrada.
              </td>
            </tr>
            <tr
              v-for="q in queriesPage.items"
              :key="q.id"
              class="hover:bg-[#F8FAFC]/80 dark:hover:bg-[#151E31]/60 transition"
            >
              <td class="px-5 py-3 text-xs text-[#64748B] dark:text-[#94A3B8] whitespace-nowrap">
                {{ new Date(q.created_at).toLocaleString("pt-BR") }}
              </td>
              <td class="px-5 py-3"><code class="text-xs">{{ q.project_slug }}</code></td>
              <td class="px-5 py-3">{{ q.user_role }}</td>
              <td class="px-5 py-3 max-w-sm">{{ q.question }}</td>
              <td class="px-5 py-3">
                <span v-if="q.error_code" class="ui-badge ui-badge-danger">Erro</span>
                <span v-else-if="q.abstained" class="ui-badge ui-badge-warn">Sem resposta</span>
                <span v-else class="ui-badge ui-badge-success">Respondida</span>
              </td>
              <td class="px-5 py-3 text-xs text-[#64748B] dark:text-[#94A3B8]">
                {{ q.provider ?? "—" }}
              </td>
              <td class="px-5 py-3">
                <span v-if="q.feedback === 1" class="ui-badge ui-badge-success">Útil</span>
                <span v-else-if="q.feedback === -1" class="ui-badge ui-badge-danger">Imprecisa</span>
                <span v-else class="text-xs text-[#64748B] dark:text-[#94A3B8]">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </div>
</template>

<style scoped>
.chart-axis-text {
  font-size: 11px;
  fill: var(--text-muted);
}
.donut-total {
  font-size: 22px;
  font-weight: 700;
  fill: var(--text);
}
.donut-sub {
  font-size: 11px;
  fill: var(--text-muted);
}
</style>
