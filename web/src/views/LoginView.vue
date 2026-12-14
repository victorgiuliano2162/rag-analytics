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
      <h1 style="margin: 0 0 0.25rem; font-size: 1.35rem">RAG Analytics</h1>
      <p style="margin: 0 0 1.25rem; color: var(--text-muted); font-size: 0.9rem">
        Acesse a documentação inteligente da plataforma
      </p>

      <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">
        {{ errorMsg }}
      </div>

      <label class="field">
        <span>E-mail</span>
        <input
          v-model="email"
          type="email"
          class="input"
          required
          autocomplete="username"
          placeholder="voce@empresa.com"
        />
      </label>

      <label class="field">
        <span>Senha</span>
        <input
          v-model="password"
          type="password"
          class="input"
          required
          autocomplete="current-password"
          placeholder="••••••••••"
        />
      </label>

      <button type="submit" class="btn" style="width: 100%; margin-top: 0.5rem" :disabled="loading">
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
  padding: 1rem;
}
.login-card {
  width: 100%;
  max-width: 400px;
}
.field {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  margin-bottom: 0.9rem;
  font-size: 0.88rem;
  font-weight: 500;
}
</style>
