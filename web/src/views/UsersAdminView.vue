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
  <div class="page-container">
    <div class="page-header">
      <div>
        <h2 style="margin: 0">Usuários</h2>
        <p class="page-subtitle">Contas cadastradas e permissões por projeto</p>
      </div>
      <button type="button" class="btn" @click="openCreateModal">
        + Nova conta
      </button>
    </div>

    <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="alert-success" style="margin-bottom: 1rem">{{ infoMsg }}</div>

    <section class="card">
      <div class="list-toolbar">
        <input
          v-model="search"
          class="input"
          style="max-width: 300px"
          placeholder="Buscar por nome ou e-mail..."
        />
        <span class="field-hint tabular-nums">{{ filteredUsers.length }} conta(s)</span>
      </div>

      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Usuário</th>
              <th>Perfil</th>
              <th>Projetos</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="u in filteredUsers" :key="u.id">
              <td>
                <div class="user-cell">
                  <span class="avatar">{{ initials(u.name) }}</span>
                  <div>
                    <strong>{{ u.name }}</strong>
                    <div class="field-hint">{{ u.email }}</div>
                  </div>
                </div>
              </td>
              <td>
                <span
                  class="badge"
                  :class="u.role === 'admin' ? 'badge-primary' : u.role === 'suporte' ? 'badge-warn' : ''"
                >
                  {{ roleLabel(u.role) }}
                </span>
              </td>
              <td class="field-hint">
                <span v-if="u.role !== 'cliente'">Todos</span>
                <span v-else>{{ u.project_slugs.join(", ") || "Nenhum" }}</span>
              </td>
              <td>
                <span class="badge" :class="u.is_active ? 'badge-success' : 'badge-danger'">
                  {{ u.is_active ? "Ativo" : "Inativo" }}
                </span>
              </td>
              <td style="text-align: right">
                <button type="button" class="btn-ghost btn-sm" @click="startEdit(u)">
                  Editar
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- MODAL CARD DE CADASTRO / EDIÇÃO DE USUÁRIO -->
    <div v-if="showModal" class="modal-backdrop" @click.self="showModal = false">
      <form class="modal-card" @submit.prevent="saveUser">
        <div class="modal-header">
          <div>
            <h3 style="margin: 0">{{ editingUser ? "Editar conta" : "Nova conta" }}</h3>
            <span class="field-hint">
              {{ editingUser ? editingUser.email : "Defina os dados e o nível de acesso" }}
            </span>
          </div>
          <button type="button" class="btn-ghost btn-sm" @click="showModal = false">
            Fechar
          </button>
        </div>

        <div style="display: flex; flex-direction: column; gap: 0.95rem">
          <label class="lbl">
            Nome
            <input v-model="formName" class="input" placeholder="Nome completo" required autofocus />
          </label>

          <label v-if="!editingUser" class="lbl">
            E-mail
            <input v-model="formEmail" type="email" class="input" placeholder="nome@empresa.com" required />
          </label>

          <label class="lbl">
            {{ editingUser ? "Nova senha" : "Senha" }}
            <input
              v-model="formPassword"
              type="password"
              class="input"
              :required="!editingUser"
              minlength="10"
              maxlength="72"
              :placeholder="editingUser ? 'Deixe em branco para manter' : 'Mínimo de 10 caracteres'"
            />
          </label>

          <div v-if="auth.isAdmin" class="lbl">
            <span>Perfil de acesso</span>
            <div class="choice-grid">
              <button
                type="button"
                class="choice-card"
                :class="{ selected: formRole === 'cliente' }"
                @click="formRole = 'cliente'"
              >
                <strong>Cliente</strong>
                <span>Projetos vinculados</span>
              </button>
              <button
                type="button"
                class="choice-card"
                :class="{ selected: formRole === 'suporte' }"
                @click="formRole = 'suporte'"
              >
                <strong>Suporte</strong>
                <span>Chat técnico e analytics</span>
              </button>
              <button
                type="button"
                class="choice-card"
                :class="{ selected: formRole === 'admin' }"
                @click="formRole = 'admin'"
              >
                <strong>Admin</strong>
                <span>Acesso total</span>
              </button>
            </div>
          </div>

          <label v-if="editingUser" class="check-inline">
            <input v-model="formActive" type="checkbox" />
            Conta ativa
          </label>

          <div v-if="formRole === 'cliente'" class="lbl">
            <span>Projetos vinculados</span>
            <div class="proj-checks">
              <label v-for="p in projects" :key="p.slug" class="check-inline">
                <input v-model="formProjects" type="checkbox" :value="p.slug" />
                <span>{{ p.name }}</span>
              </label>
            </div>
          </div>
        </div>

        <div style="display: flex; justify-content: flex-end; gap: 0.6rem; margin-top: 1.35rem">
          <button type="button" class="btn-ghost" @click="showModal = false">
            Cancelar
          </button>
          <button type="submit" class="btn">
            {{ editingUser ? "Salvar alterações" : "Criar conta" }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<style scoped>
.list-toolbar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin-bottom: 1rem;
}
.user-cell {
  display: flex;
  align-items: center;
  gap: 0.7rem;
}
.check-inline {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  font-size: 0.86rem;
  font-weight: 400;
  cursor: pointer;
}
.proj-checks {
  display: flex;
  flex-direction: column;
  gap: 0.45rem;
  padding: 0.75rem;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
}
</style>
