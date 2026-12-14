<script setup lang="ts">
import { useRouter } from "vue-router";
import { useAuthStore } from "./stores/auth";

const auth = useAuthStore();
const router = useRouter();

async function handleLogout(): Promise<void> {
  await auth.logout();
  await router.push({ name: "login" });
}

function onProjectChange(evt: Event): void {
  const val = (evt.target as HTMLSelectElement).value;
  auth.setActiveProject(val);
}
</script>

<template>
  <div class="app-layout">
    <header v-if="auth.isAuthenticated" class="topbar">
      <div class="topbar-left">
        <span class="brand">RAG Analytics</span>
        <!-- Seletor de projeto: sempre visível para Admin/Suporte ou Cliente com > 1 projeto -->
        <select
          v-if="auth.isSupportOrAdmin || auth.projects.length > 1"
          class="select"
          style="width: auto; min-width: 190px; padding: 0.35rem 0.6rem"
          :value="auth.activeProject?.slug ?? ''"
          aria-label="Projeto ativo"
          @change="onProjectChange"
        >
          <option v-for="p in auth.projects" :key="p.slug" :value="p.slug">
            {{ p.name }}
          </option>
        </select>
        <span v-else-if="auth.activeProject" class="badge badge-primary">
          {{ auth.activeProject.name }}
        </span>
      </div>

      <nav class="topbar-nav">
        <RouterLink to="/" class="nav-link">Chat</RouterLink>
        <RouterLink v-if="auth.canAccessAnalytics" to="/analytics" class="nav-link">
          Analytics
        </RouterLink>
        <RouterLink v-if="auth.isSupportOrAdmin" to="/admin/projects" class="nav-link">
          Projetos
        </RouterLink>
        <RouterLink v-if="auth.isSupportOrAdmin" to="/admin/users" class="nav-link">
          Usuários
        </RouterLink>
        <RouterLink v-if="auth.canRotateSecrets" to="/admin/settings" class="nav-link">
          Configurações
        </RouterLink>
      </nav>

      <div class="topbar-right">
        <span class="badge" :class="auth.isAdmin ? 'badge-primary' : 'badge-success'">
          {{ auth.user?.role }}
        </span>
        <span style="font-size: 0.85rem; color: var(--text-muted)">
          {{ auth.user?.name }}
        </span>
        <button type="button" class="btn-ghost btn-sm" @click="handleLogout">
          Sair
        </button>
      </div>
    </header>

    <main>
      <RouterView />
    </main>
  </div>
</template>
