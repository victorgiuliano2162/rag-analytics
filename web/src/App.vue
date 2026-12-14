<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { useAuthStore } from "./stores/auth";

const auth = useAuthStore();
const router = useRouter();

const userInitials = computed(() => {
  const name = auth.user?.name?.trim() || "U";
  const parts = name.split(/\s+/);
  if (parts.length >= 2) {
    return `${parts[0]?.[0] ?? ""}${parts[parts.length - 1]?.[0] ?? ""}`.toUpperCase();
  }
  return name.slice(0, 2).toUpperCase();
});

function roleLabel(role?: string): string {
  if (role === "admin") return "Admin";
  if (role === "suporte") return "Suporte";
  if (role === "cliente") return "Cliente";
  return role ?? "";
}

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
  <div class="app-shell" :class="{ 'no-topbar': !auth.isAuthenticated }">
    <header v-if="auth.isAuthenticated" class="topbar">
      <div class="topbar-left">
        <RouterLink to="/" class="brand-link">
          <span class="brand-mark" aria-hidden="true">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
              <path d="M12 12l8-4.5" />
              <path d="M12 12v9" />
              <path d="M12 12L4 7.5" />
            </svg>
          </span>
          <span class="brand-name">RAG Analytics</span>
        </RouterLink>

        <span class="topbar-divider" aria-hidden="true"></span>

        <select
          v-if="auth.isSupportOrAdmin || auth.projects.length > 1"
          class="select topbar-project-select"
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

      <nav class="topbar-nav" aria-label="Navegação principal">
        <RouterLink to="/" class="nav-item">Chat</RouterLink>
        <RouterLink v-if="auth.canAccessAnalytics" to="/analytics" class="nav-item">
          Dashboard
        </RouterLink>
        <RouterLink v-if="auth.isSupportOrAdmin" to="/admin/projects" class="nav-item">
          Projetos
        </RouterLink>
        <RouterLink v-if="auth.isSupportOrAdmin" to="/admin/users" class="nav-item">
          Usuários
        </RouterLink>
        <RouterLink v-if="auth.canRotateSecrets" to="/admin/settings" class="nav-item">
          Configurações
        </RouterLink>
      </nav>

      <div class="topbar-right">
        <div class="user-chip">
          <span class="avatar">{{ userInitials }}</span>
          <div class="user-meta">
            <span class="user-name">{{ auth.user?.name }}</span>
            <span class="user-role">{{ roleLabel(auth.user?.role) }}</span>
          </div>
        </div>
        <button type="button" class="btn-ghost btn-sm" @click="handleLogout">
          Sair
        </button>
      </div>
    </header>

    <main class="app-main">
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.topbar-project-select {
  width: auto;
  min-width: 175px;
  padding: 0.36rem 0.65rem;
  font-size: 0.84rem;
  font-weight: 500;
}
</style>
