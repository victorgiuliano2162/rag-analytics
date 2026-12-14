import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { apiFetch } from "../api/http";
import type { ProjectOut, PromptProfile, UserMeOut } from "../types/api";

export const useAuthStore = defineStore("auth", () => {
  const user = ref<UserMeOut | null>(null);
  const initialized = ref(false);
  const activeProjectSlug = ref<string>(
    sessionStorage.getItem("rag_active_project") ?? "",
  );
  const previewAsClient = ref(false);

  const isAuthenticated = computed(() => user.value !== null);
  const isAdmin = computed(() => user.value?.role === "admin");
  const isSupportOrAdmin = computed(
    () => user.value?.role === "admin" || user.value?.role === "suporte",
  );
  const canRotateSecrets = computed(() => user.value?.role === "admin");
  const canDeleteProjects = computed(() => user.value?.role === "admin");
  const canAccessAnalytics = computed(
    () => user.value?.role === "admin" || user.value?.role === "suporte",
  );

  const projects = computed<ProjectOut[]>(() => user.value?.projects ?? []);

  const activeProject = computed<ProjectOut | null>(() => {
    const list = projects.value;
    if (list.length === 0) return null;
    const found = list.find((p) => p.slug === activeProjectSlug.value);
    return found ?? list[0] ?? null;
  });

  const effectivePromptProfile = computed<PromptProfile>(() => {
    if (!user.value || user.value.role === "cliente") return "cliente";
    return previewAsClient.value ? "cliente" : "suporte";
  });

  function setActiveProject(slug: string): void {
    activeProjectSlug.value = slug;
    sessionStorage.setItem("rag_active_project", slug);
  }

  function applyUser(me: UserMeOut | null): void {
    user.value = me;
    if (me && me.projects.length > 0) {
      const exists = me.projects.some((p) => p.slug === activeProjectSlug.value);
      if (!exists && me.projects[0]) {
        setActiveProject(me.projects[0].slug);
      }
    }
  }

  async function fetchMe(): Promise<void> {
    try {
      const me = await apiFetch<UserMeOut>("/api/auth/me");
      applyUser(me);
    } catch {
      applyUser(null);
    } finally {
      initialized.value = true;
    }
  }

  async function login(email: string, password: string): Promise<void> {
    const me = await apiFetch<UserMeOut>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    initialized.value = true;
    applyUser(me);
  }

  async function logout(): Promise<void> {
    try {
      await apiFetch<{ ok: boolean }>("/api/auth/logout", { method: "POST" });
    } finally {
      applyUser(null);
    }
  }

  function clearSession(): void {
    applyUser(null);
  }

  return {
    user,
    initialized,
    activeProjectSlug,
    previewAsClient,
    isAuthenticated,
    isAdmin,
    isSupportOrAdmin,
    canRotateSecrets,
    canDeleteProjects,
    canAccessAnalytics,
    projects,
    activeProject,
    effectivePromptProfile,
    setActiveProject,
    fetchMe,
    login,
    logout,
    clearSession,
  };
});
