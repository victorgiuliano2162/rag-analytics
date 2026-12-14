import { createRouter, createWebHistory } from "vue-router";
import { useAuthStore } from "../stores/auth";
import type { UserRole } from "../types/api";

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/login",
      name: "login",
      component: () => import("../views/LoginView.vue"),
      meta: { public: true },
    },
    {
      path: "/",
      name: "chat",
      component: () => import("../views/ChatView.vue"),
    },
    {
      path: "/analytics",
      name: "analytics",
      component: () => import("../views/AnalyticsView.vue"),
      meta: { roles: ["admin", "suporte"] as UserRole[] },
    },
    {
      path: "/admin/projects",
      name: "admin-projects",
      component: () => import("../views/ProjectsAdminView.vue"),
      meta: { roles: ["admin", "suporte"] as UserRole[] },
    },
    {
      path: "/admin/users",
      name: "admin-users",
      component: () => import("../views/UsersAdminView.vue"),
      meta: { roles: ["admin", "suporte"] as UserRole[] },
    },
    {
      path: "/admin/settings",
      name: "admin-settings",
      component: () => import("../views/SettingsView.vue"),
      meta: { roles: ["admin"] as UserRole[] },
    },
  ],
});

router.beforeEach(async (to) => {
  const auth = useAuthStore();
  if (!auth.initialized) {
    await auth.fetchMe();
  }
  if (to.meta.public) {
    if (auth.isAuthenticated) {
      return { name: "chat" };
    }
    return true;
  }
  if (!auth.isAuthenticated) {
    return { name: "login" };
  }
  const allowedRoles = to.meta.roles as UserRole[] | undefined;
  if (allowedRoles && auth.user && !allowedRoles.includes(auth.user.role)) {
    return { name: "chat" };
  }
  return true;
});

export default router;
