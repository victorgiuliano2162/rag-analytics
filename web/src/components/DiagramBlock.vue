<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import DOMPurify from "dompurify";

const props = defineProps<{
  code: string;
  title: string;
}>();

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
      theme: window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "default",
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
  () => props.code,
  () => {
    void renderDiagram();
  },
);
</script>

<template>
  <div class="diagram-card">
    <div class="diagram-header">
      <span class="diagram-title">📊 {{ title }}</span>
      <div class="diagram-actions">
        <button
          v-if="!renderError"
          type="button"
          class="btn-ghost btn-sm"
          @click="showRaw = !showRaw"
        >
          {{ showRaw ? "Ver diagrama" : "Ver código" }}
        </button>
        <button type="button" class="btn-ghost btn-sm" @click="copyCode">
          {{ copied ? "Copiado!" : "Copiar" }}
        </button>
      </div>
    </div>
    <pre v-if="showRaw" class="diagram-raw"><code>{{ code }}</code></pre>
    <div v-else class="diagram-svg" v-html="svgHtml"></div>
  </div>
</template>
