<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { apiFetch } from "../api/http";
import { useAuthStore } from "../stores/auth";
import type { ProjectOut, UserOut, UserRole } from "../types/api";

const auth = useAuthStore();

const users = ref<UserOut[]>([]);
const projects = ref<ProjectOut[]>([]);
const errorMsg = ref("");
const infoMsg = ref("");
const search = ref("");

const showModal = ref(false);
const editingUser = ref<UserOut | null>(null);
const formEmail = ref("");
const formName = ref("");
const formPassword = ref("");
const formRole = ref<UserRole>("cliente");
const formActive = ref(true);
const formProjects = ref<string[]>([]);

const filteredUsers = computed(() => {
  const q = search.value.trim().toLowerCase();
  if (!q) return users.value;
  return users.value.filter(
    (u) => u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q),
  );
});

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length >= 2) {
    return `${parts[0]?.[0] ?? ""}${parts[parts.length - 1]?.[0] ?? ""}`.toUpperCase();
  }
  return name.slice(0, 2).toUpperCase();
}

function roleLabel(role: UserRole): string {
  if (role === "admin") return "Administrador";
  if (role === "suporte") return "Suporte";
  return "Cliente";
}

async function loadData(): Promise<void> {
  const [uList, pList] = await Promise.all([
    apiFetch<UserOut[]>("/api/users"),
    apiFetch<ProjectOut[]>("/api/projects"),
  ]);
  users.value = uList;
  projects.value = pList;
}

function openCreateModal(): void {
  editingUser.value = null;
  formEmail.value = "";
  formName.value = "";
  formPassword.value = "";
  formRole.value = "cliente";
  formActive.value = true;
  formProjects.value = projects.value[0] ? [projects.value[0].slug] : [];
  errorMsg.value = "";
  showModal.value = true;
}

function startEdit(u: UserOut): void {
  editingUser.value = u;
  formEmail.value = u.email;
  formName.value = u.name;
  formPassword.value = "";
  formRole.value = u.role;
  formActive.value = u.is_active;
  formProjects.value = [...u.project_slugs];
  errorMsg.value = "";
  showModal.value = true;
}

async function saveUser(): Promise<void> {
  errorMsg.value = "";
  infoMsg.value = "";
  try {
    if (!editingUser.value) {
      await apiFetch<UserOut>("/api/users", {
        method: "POST",
        body: JSON.stringify({
          email: formEmail.value.trim(),
          name: formName.value.trim(),
          password: formPassword.value,
          role: auth.isAdmin ? formRole.value : "cliente",
          project_slugs: formRole.value === "cliente" ? formProjects.value : [],
        }),
      });
      infoMsg.value = "Conta criada com sucesso.";
    } else {
      const patchBody: Record<string, unknown> = {
        name: formName.value.trim(),
        is_active: formActive.value,
        project_slugs:
          (auth.isAdmin ? formRole.value : editingUser.value.role) === "cliente"
            ? formProjects.value
            : [],
      };
      if (auth.isAdmin) {
        patchBody.role = formRole.value;
      }
      if (formPassword.value.trim()) {
        patchBody.password = formPassword.value;
      }
      await apiFetch<UserOut>(`/api/users/${editingUser.value.id}`, {
        method: "PATCH",
        body: JSON.stringify(patchBody),
      });
      infoMsg.value = "Usuário atualizado com sucesso.";
    }
    showModal.value = false;
    await loadData();
  } catch (err) {
    errorMsg.value = (err as Error).message;
  }
}

onMounted(async () => {
  await loadData();
});
</script>

<template>
  <div class="max-w-7xl mx-auto px-4 lg:px-8 py-7 space-y-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold m-0">Usuários</h2>
        <p class="text-sm text-[#64748B] dark:text-[#94A3B8] mt-1 mb-0">
          Contas cadastradas e permissões por projeto
        </p>
      </div>
      <button type="button" class="ui-btn" @click="openCreateModal">
        + Nova conta
      </button>
    </div>

    <div v-if="errorMsg" class="ui-alert-error">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="ui-alert-success">{{ infoMsg }}</div>

    <section class="ui-card overflow-hidden">
      <div
        class="p-4 border-b border-[#E2E8F0] dark:border-[#1E293B] flex flex-wrap items-center justify-between gap-3"
      >
        <input
          v-model="search"
          class="ui-input max-w-xs"
          placeholder="Buscar por nome ou e-mail..."
        />
        <span class="text-xs font-medium text-[#64748B] dark:text-[#94A3B8] tabular-nums">
          {{ filteredUsers.length }} conta(s)
        </span>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse text-sm">
          <thead>
            <tr
              class="border-b border-[#E2E8F0] dark:border-[#1E293B] bg-[#F8FAFC] dark:bg-[#151E31] text-xs font-semibold uppercase tracking-wider text-[#64748B] dark:text-[#94A3B8]"
            >
              <th class="px-5 py-3">Usuário</th>
              <th class="px-5 py-3">Perfil</th>
              <th class="px-5 py-3">Projetos</th>
              <th class="px-5 py-3">Status</th>
              <th class="px-5 py-3 text-right">Ações</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[#E2E8F0] dark:divide-[#1E293B]">
            <tr
              v-for="u in filteredUsers"
              :key="u.id"
              class="hover:bg-[#F8FAFC]/80 dark:hover:bg-[#151E31]/60 transition"
            >
              <td class="px-5 py-3.5">
                <div class="flex items-center gap-3">
                  <span
                    class="w-9 h-9 rounded-full bg-[#EFF6FF] dark:bg-[#2563EB]/20 text-[#2563EB] dark:text-[#60A5FA] text-xs font-bold flex items-center justify-center shrink-0"
                  >
                    {{ initials(u.name) }}
                  </span>
                  <div>
                    <strong class="font-semibold text-[#1B2559] dark:text-[#F8FAFC]">
                      {{ u.name }}
                    </strong>
                    <div class="text-xs text-[#64748B] dark:text-[#94A3B8]">{{ u.email }}</div>
                  </div>
                </div>
              </td>
              <td class="px-5 py-3.5">
                <span
                  class="ui-badge"
                  :class="
                    u.role === 'admin'
                      ? 'ui-badge-primary'
                      : u.role === 'suporte'
                        ? 'ui-badge-warn'
                        : ''
                  "
                >
                  {{ roleLabel(u.role) }}
                </span>
              </td>
              <td class="px-5 py-3.5 text-xs text-[#64748B] dark:text-[#94A3B8]">
                <span v-if="u.role !== 'cliente'">Todos</span>
                <span v-else>{{ u.project_slugs.join(", ") || "Nenhum" }}</span>
              </td>
              <td class="px-5 py-3.5">
                <span class="ui-badge" :class="u.is_active ? 'ui-badge-success' : 'ui-badge-danger'">
                  {{ u.is_active ? "Ativo" : "Inativo" }}
                </span>
              </td>
              <td class="px-5 py-3.5 text-right">
                <button type="button" class="ui-btn-ghost ui-btn-sm" @click="startEdit(u)">
                  Editar
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- MODAL CARD DE CADASTRO / EDIÇÃO DE USUÁRIO -->
    <div v-if="showModal" class="ui-modal-backdrop" @click.self="showModal = false">
      <form class="ui-modal-card" @submit.prevent="saveUser">
        <div
          class="flex items-start justify-between gap-4 pb-4 mb-5 border-b border-[#E2E8F0] dark:border-[#1E293B]"
        >
          <div>
            <h3 class="text-lg font-semibold m-0">{{ editingUser ? "Editar conta" : "Nova conta" }}</h3>
            <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">
              {{ editingUser ? editingUser.email : "Defina os dados e o nível de acesso" }}
            </span>
          </div>
          <button type="button" class="ui-btn-ghost ui-btn-sm" @click="showModal = false">
            Fechar
          </button>
        </div>

        <div class="space-y-4">
          <label class="ui-label">
            Nome
            <input v-model="formName" class="ui-input" placeholder="Nome completo" required autofocus />
          </label>

          <label v-if="!editingUser" class="ui-label">
            E-mail
            <input
              v-model="formEmail"
              type="email"
              class="ui-input"
              placeholder="nome@empresa.com"
              required
            />
          </label>

          <label class="ui-label">
            {{ editingUser ? "Nova senha" : "Senha" }}
            <input
              v-model="formPassword"
              type="password"
              class="ui-input"
              :required="!editingUser"
              minlength="10"
              maxlength="72"
              :placeholder="editingUser ? 'Deixe em branco para manter' : 'Mínimo de 10 caracteres'"
            />
          </label>

          <div v-if="auth.isAdmin" class="ui-label">
            <span>Perfil de acesso</span>
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <button
                type="button"
                class="rounded-xl border p-3 text-left transition cursor-pointer"
                :class="
                  formRole === 'cliente'
                    ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20'
                    : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31] hover:border-[#CBD5E1]'
                "
                @click="formRole = 'cliente'"
              >
                <strong class="block text-sm text-[#1B2559] dark:text-[#F8FAFC]">Cliente</strong>
                <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">Projetos vinculados</span>
              </button>
              <button
                type="button"
                class="rounded-xl border p-3 text-left transition cursor-pointer"
                :class="
                  formRole === 'suporte'
                    ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20'
                    : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31] hover:border-[#CBD5E1]'
                "
                @click="formRole = 'suporte'"
              >
                <strong class="block text-sm text-[#1B2559] dark:text-[#F8FAFC]">Suporte</strong>
                <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">Chat técnico e analytics</span>
              </button>
              <button
                type="button"
                class="rounded-xl border p-3 text-left transition cursor-pointer"
                :class="
                  formRole === 'admin'
                    ? 'border-[#2563EB] bg-[#EFF6FF] dark:bg-[#2563EB]/20'
                    : 'border-[#E2E8F0] dark:border-[#26334D] bg-white dark:bg-[#151E31] hover:border-[#CBD5E1]'
                "
                @click="formRole = 'admin'"
              >
                <strong class="block text-sm text-[#1B2559] dark:text-[#F8FAFC]">Admin</strong>
                <span class="text-xs text-[#64748B] dark:text-[#94A3B8]">Acesso total</span>
              </button>
            </div>
          </div>

          <label
            v-if="editingUser"
            class="flex items-center gap-2 text-sm text-[#334155] dark:text-[#CBD5E1] cursor-pointer"
          >
            <input v-model="formActive" type="checkbox" class="rounded border-[#CBD5E1]" />
            Conta ativa
          </label>

          <div v-if="formRole === 'cliente'" class="ui-label">
            <span>Projetos vinculados</span>
            <div
              class="flex flex-col gap-2 p-3 rounded-xl border border-[#E2E8F0] dark:border-[#26334D] bg-[#F8FAFC] dark:bg-[#0B0F1A]"
            >
              <label
                v-for="p in projects"
                :key="p.slug"
                class="flex items-center gap-2 text-sm font-normal cursor-pointer"
              >
                <input v-model="formProjects" type="checkbox" :value="p.slug" class="rounded border-[#CBD5E1]" />
                <span>{{ p.name }}</span>
              </label>
            </div>
          </div>
        </div>

        <div class="flex justify-end gap-2.5 mt-6 pt-4 border-t border-[#E2E8F0] dark:border-[#1E293B]">
          <button type="button" class="ui-btn-ghost" @click="showModal = false">
            Cancelar
          </button>
          <button type="submit" class="ui-btn">
            {{ editingUser ? "Salvar alterações" : "Criar conta" }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>
