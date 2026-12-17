<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { useTheme } from "./composables/useTheme";
import { useAuthStore } from "./stores/auth";

const auth = useAuthStore();
const router = useRouter();
const { theme, toggleTheme } = useTheme();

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
  <div class="min-h-screen flex flex-col bg-[#F4F7FE] dark:bg-[#0B0F1A]">
    <header
      v-if="auth.isAuthenticated"
      class="sticky top-0 z-40 h-16 w-full bg-[#121B3F] dark:bg-[#090D16] border-b border-white/10 dark:border-[#1E293B] text-white px-4 lg:px-6 flex items-center justify-between gap-4 shadow-sm"
    >
      <div class="flex items-center gap-3 min-w-0">
        <RouterLink
          to="/"
          class="flex items-center gap-2.5 text-white no-underline shrink-0 group"
        >
          <span
            class="w-8 h-8 rounded-lg bg-[#2563EB] flex items-center justify-center text-white shadow-xs group-hover:bg-[#3B82F6] transition"
            aria-hidden="true"
          >
            <svg
              width="17"
              height="17"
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
          <span class="font-semibold tracking-tight text-[15px] font-['Plus_Jakarta_Sans']">
            RAG Analytics
          </span>
        </RouterLink>

        <span class="hidden sm:block h-5 w-px bg-white/15" aria-hidden="true"></span>

        <select
          v-if="auth.isSupportOrAdmin || auth.projects.length > 1"
          class="rounded-full bg-[#1E2A5E] dark:bg-[#151E31] border border-white/15 text-white text-xs sm:text-[13px] font-medium px-3.5 py-1.5 min-w-[165px] max-w-[230px] focus:outline-none focus:ring-2 focus:ring-[#3B82F6] cursor-pointer"
          :value="auth.activeProject?.slug ?? ''"
          aria-label="Projeto ativo"
          @change="onProjectChange"
        >
          <option
            v-for="p in auth.projects"
            :key="p.slug"
            :value="p.slug"
            class="bg-[#121B3F] text-white"
          >
            {{ p.name }}
          </option>
        </select>
        <span
          v-else-if="auth.activeProject"
          class="rounded-full bg-[#1E2A5E] border border-white/15 px-3 py-1 text-xs font-medium text-white/90"
        >
          {{ auth.activeProject.name }}
        </span>
      </div>

      <nav class="hidden md:flex items-center gap-1" aria-label="Navegação principal">
        <RouterLink
          to="/"
          class="px-3.5 py-1.5 rounded-full text-sm font-medium text-white/75 hover:text-white hover:bg-white/10 transition no-underline"
          active-class="!bg-[#2563EB] !text-white shadow-xs"
        >
          Chat
        </RouterLink>
        <RouterLink
          v-if="auth.canAccessAnalytics"
          to="/analytics"
          class="px-3.5 py-1.5 rounded-full text-sm font-medium text-white/75 hover:text-white hover:bg-white/10 transition no-underline"
          active-class="!bg-[#2563EB] !text-white shadow-xs"
        >
          Dashboard
        </RouterLink>
        <RouterLink
          v-if="auth.isSupportOrAdmin"
          to="/admin/projects"
          class="px-3.5 py-1.5 rounded-full text-sm font-medium text-white/75 hover:text-white hover:bg-white/10 transition no-underline"
          active-class="!bg-[#2563EB] !text-white shadow-xs"
        >
          Projetos
        </RouterLink>
        <RouterLink
          v-if="auth.isSupportOrAdmin"
          to="/admin/users"
          class="px-3.5 py-1.5 rounded-full text-sm font-medium text-white/75 hover:text-white hover:bg-white/10 transition no-underline"
          active-class="!bg-[#2563EB] !text-white shadow-xs"
        >
          Usuários
        </RouterLink>
        <RouterLink
          v-if="auth.canRotateSecrets"
          to="/admin/settings"
          class="px-3.5 py-1.5 rounded-full text-sm font-medium text-white/75 hover:text-white hover:bg-white/10 transition no-underline"
          active-class="!bg-[#2563EB] !text-white shadow-xs"
        >
          Configurações
        </RouterLink>
      </nav>

      <div class="flex items-center gap-2.5 shrink-0">
        <div
          class="hidden sm:flex items-center gap-2 rounded-full bg-[#1E2A5E]/80 dark:bg-[#151E31] border border-white/10 pl-1.5 pr-3 py-1"
        >
          <span
            class="w-7 h-7 rounded-full bg-[#2563EB] text-white text-xs font-semibold flex items-center justify-center"
          >
            {{ userInitials }}
          </span>
          <div class="flex flex-col leading-tight">
            <span class="text-xs font-medium text-white">{{ auth.user?.name }}</span>
            <span class="text-[10.5px] text-white/65">{{ roleLabel(auth.user?.role) }}</span>
          </div>
        </div>

        <button
          type="button"
          class="w-8 h-8 rounded-full bg-white/10 hover:bg-white/20 text-white flex items-center justify-center transition cursor-pointer"
          :title="theme === 'dark' ? 'Mudar para Light Mode' : 'Mudar para Dark Mode'"
          :aria-label="theme === 'dark' ? 'Mudar para Light Mode' : 'Mudar para Dark Mode'"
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

        <button
          type="button"
          class="rounded-full bg-white/10 hover:bg-white/20 px-3 py-1.5 text-xs font-medium text-white transition cursor-pointer"
          @click="handleLogout"
        >
          Sair
        </button>
      </div>
    </header>

    <!-- Navegação mobile -->
    <nav
      v-if="auth.isAuthenticated"
      class="flex md:hidden items-center gap-1 overflow-x-auto bg-[#121B3F] dark:bg-[#090D16] border-b border-white/10 px-3 py-2"
      aria-label="Navegação mobile"
    >
      <RouterLink
        to="/"
        class="px-3 py-1 rounded-full text-xs font-medium text-white/75 hover:text-white whitespace-nowrap no-underline"
        active-class="!bg-[#2563EB] !text-white"
      >
        Chat
      </RouterLink>
      <RouterLink
        v-if="auth.canAccessAnalytics"
        to="/analytics"
        class="px-3 py-1 rounded-full text-xs font-medium text-white/75 hover:text-white whitespace-nowrap no-underline"
        active-class="!bg-[#2563EB] !text-white"
      >
        Dashboard
      </RouterLink>
      <RouterLink
        v-if="auth.isSupportOrAdmin"
        to="/admin/projects"
        class="px-3 py-1 rounded-full text-xs font-medium text-white/75 hover:text-white whitespace-nowrap no-underline"
        active-class="!bg-[#2563EB] !text-white"
      >
        Projetos
      </RouterLink>
      <RouterLink
        v-if="auth.isSupportOrAdmin"
        to="/admin/users"
        class="px-3 py-1 rounded-full text-xs font-medium text-white/75 hover:text-white whitespace-nowrap no-underline"
        active-class="!bg-[#2563EB] !text-white"
      >
        Usuários
      </RouterLink>
      <RouterLink
        v-if="auth.canRotateSecrets"
        to="/admin/settings"
        class="px-3 py-1 rounded-full text-xs font-medium text-white/75 hover:text-white whitespace-nowrap no-underline"
        active-class="!bg-[#2563EB] !text-white"
      >
        Configurações
      </RouterLink>
    </nav>

    <main class="flex-1 min-w-0">
      <RouterView />
    </main>
  </div>
</template>
