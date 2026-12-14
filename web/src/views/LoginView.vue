<script setup lang="ts">
import { ref } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "../stores/auth";

const auth = useAuthStore();
const router = useRouter();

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
  <div class="login-wrapper">
    <form class="card login-card" @submit.prevent="submitLogin">
      <div class="login-brand">
        <span class="brand-mark" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
            <path d="M12 12l8-4.5" />
            <path d="M12 12v9" />
            <path d="M12 12L4 7.5" />
          </svg>
        </span>
        <div>
          <h1 class="login-title">RAG Analytics</h1>
          <p class="login-subtitle">Documentação inteligente e analytics</p>
        </div>
      </div>

      <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">
        {{ errorMsg }}
      </div>

      <label class="lbl login-field">
        E-mail
        <input
          v-model="email"
          type="email"
          class="input"
          required
          autocomplete="username"
          placeholder="voce@empresa.com"
        />
      </label>

      <label class="lbl login-field">
        Senha
        <input
          v-model="password"
          type="password"
          class="input"
          required
          autocomplete="current-password"
          placeholder="••••••••••"
        />
      </label>

      <button type="submit" class="btn login-submit" :disabled="loading">
        {{ loading ? "Entrando..." : "Entrar" }}
      </button>
    </form>
  </div>
</template>

<style scoped>
.login-wrapper {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 1.5rem;
  background: radial-gradient(circle at top, var(--primary-soft), transparent 55%), var(--bg);
}
.login-card {
  width: 100%;
  max-width: 410px;
  padding: 2rem;
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-lg);
}
.login-brand {
  display: flex;
  align-items: center;
  gap: 0.85rem;
  margin-bottom: 1.65rem;
}
.login-title {
  margin: 0;
  font-size: 1.3rem;
}
.login-subtitle {
  margin: 0.15rem 0 0;
  color: var(--text-muted);
  font-size: 0.85rem;
}
.login-field {
  margin-bottom: 1rem;
}
.login-submit {
  width: 100%;
  margin-top: 0.5rem;
  padding: 0.65rem 1rem;
}
</style>
