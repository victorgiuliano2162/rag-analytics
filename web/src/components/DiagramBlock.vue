<script setup lang="ts">
import DOMPurify from "dompurify";
import { onMounted, ref, watch } from "vue";
import { useTheme } from "../composables/useTheme";

const props = defineProps<{
  code: string;
  title: string;
}>();

const { theme } = useTheme();
const showRaw = ref(false);
const svgHtml = ref("");
const renderError = ref(false);
const copied = ref(false);
const uniqueId = `mmd_${Math.random().toString(36).slice(2, 10)}`;

async function renderDiagram(): Promise<void> {
  renderError.value = false;
  try {
    const mermaidMod = await import("mermaid");
    const mermaid = mermaidMod.default;
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: theme.value === "dark" ? "dark" : "default",
    });
    const { svg } = await mermaid.render(`${uniqueId}_${Date.now()}`, props.code);
    svgHtml.value = DOMPurify.sanitize(svg, {
      USE_PROFILES: { svg: true, svgFilters: true, html: true },
      ADD_TAGS: ["foreignObject", "style"],
      ADD_ATTR: ["dominant-baseline", "text-anchor", "xmlns"],
      HTML_INTEGRATION_POINTS: { foreignobject: true },
    });
  } catch {
    renderError.value = true;
    showRaw.value = true;
  }
}

async function copyCode(): Promise<void> {
  await navigator.clipboard.writeText(props.code);
  copied.value = true;
  setTimeout(() => {
    copied.value = false;
  }, 1500);
}

onMounted(() => {
  void renderDiagram();
});

watch(
  () => [props.code, theme.value],
  () => {
    void renderDiagram();
  },
);
</script>

<template>
  <div
    class="mt-4 rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A]/80 overflow-hidden"
  >
    <div
      class="flex items-center justify-between gap-2 px-3.5 py-2.5 border-b border-[#E2E8F0] dark:border-[#26334D] bg-white/80 dark:bg-[#151E31]"
    >
      <span class="text-xs font-semibold text-[#1B2559] dark:text-[#F8FAFC] flex items-center gap-1.5">
        <span class="inline-block w-2 h-2 rounded-full bg-[#2563EB]"></span>
        {{ title }}
      </span>
      <div class="flex items-center gap-1.5">
        <button
          v-if="!renderError"
          type="button"
          class="ui-btn-ghost ui-btn-sm"
          @click="showRaw = !showRaw"
        >
          {{ showRaw ? "Ver diagrama" : "Ver código" }}
        </button>
        <button type="button" class="ui-btn-ghost ui-btn-sm" @click="copyCode">
          {{ copied ? "Copiado!" : "Copiar" }}
        </button>
      </div>
    </div>
    <pre
      v-if="showRaw"
      class="m-0 p-3.5 text-xs overflow-x-auto text-[#334155] dark:text-[#CBD5E1]"
    ><code>{{ code }}</code></pre>
    <div v-else class="p-4 overflow-x-auto flex justify-center" v-html="svgHtml"></div>
  </div>
</template>
