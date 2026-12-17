<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useTheme } from "../composables/useTheme";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
const router = useRouter();
const { theme, toggleTheme } = useTheme();

const email = ref("");
const password = ref("");
const loading = ref(false);
const errorMsg = ref("");

async function submitLogin(): Promise<void> {
  errorMsg.value = "";
  loading.value = true;
  try {
    await auth.login(email.value.trim(), password.value);
    await router.push({ name: "chat" });
  } catch (err) {
    errorMsg.value = (err as Error).message || "Falha ao autenticar.";
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <div
    class="min-h-screen flex flex-col items-center justify-center px-4 py-10 relative bg-[#F4F7FE] dark:bg-[#0B0F1A]"
  >
    <button
      type="button"
      class="absolute top-5 right-5 w-9 h-9 rounded-full border border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31] text-[#475569] dark:text-[#CBD5E1] flex items-center justify-center shadow-xs hover:bg-[#F8FAFC] dark:hover:bg-[#1E293B] transition cursor-pointer"
      :title="theme === 'dark' ? 'Mudar para Light Mode' : 'Mudar para Dark Mode'"
      @click="toggleTheme"
    >
      <svg
        v-if="theme === 'dark'"
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v2" />
        <path d="M12 20v2" />
        <path d="m4.93 4.93 1.41 1.41" />
        <path d="m17.66 17.66 1.41 1.41" />
        <path d="M2 12h2" />
        <path d="M20 12h2" />
        <path d="m6.34 17.66-1.41 1.41" />
        <path d="m19.07 4.93-1.41 1.41" />
      </svg>
      <svg
        v-else
        width="16"
        height="16"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
      </svg>
    </button>

    <form class="ui-card w-full max-w-[420px] p-8" @submit.prevent="submitLogin">
      <div class="flex items-center gap-3.5 mb-7">
        <span
          class="w-11 h-11 rounded-xl bg-[#121B3F] dark:bg-[#2563EB] text-white flex items-center justify-center shadow-sm shrink-0"
          aria-hidden="true"
        >
          <svg
            width="22"
            height="22"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            stroke-width="2.2"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
            <path d="M12 12l8-4.5" />
            <path d="M12 12v9" />
            <path d="M12 12L4 7.5" />
          </svg>
        </span>
        <div>
          <h1 class="text-xl font-bold m-0 text-[#1B2559] dark:text-[#F8FAFC]">RAG Analytics</h1>
          <p class="text-xs text-[#64748B] dark:text-[#94A3B8] mt-0.5 m-0">
            Documentação inteligente e analytics
          </p>
        </div>
      </div>

      <div v-if="errorMsg" class="ui-alert-error mb-4">
        {{ errorMsg }}
      </div>

      <div class="space-y-4">
        <label class="ui-label">
          E-mail
          <input
            v-model="email"
            type="email"
            class="ui-input"
            required
            autocomplete="username"
            placeholder="voce@empresa.com"
          />
        </label>

        <label class="ui-label">
          Senha
          <input
            v-model="password"
            type="password"
            class="ui-input"
            required
            autocomplete="current-password"
            placeholder="••••••••••"
          />
        </label>
      </div>

      <button type="submit" class="ui-btn w-full mt-6 py-2.5" :disabled="loading">
        {{ loading ? "Entrando..." : "Entrar" }}
      </button>
    </form>
  </div>
</template>
