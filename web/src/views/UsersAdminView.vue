<script setup lang="ts">
import { onMounted, ref } from "vue";
import { apiFetch } from "../api/http";
import { useAuthStore } from "../stores/auth";
import type { ProjectOut, UserOut, UserRole } from "../types/api";

const auth = useAuthStore();

const users = ref<UserOut[]>([]);
const projects = ref<ProjectOut[]>([]);
const errorMsg = ref("");
const infoMsg = ref("");

const editingUser = ref<UserOut | null>(null);
const formEmail = ref("");
const formName = ref("");
const formPassword = ref("");
const formRole = ref<UserRole>("cliente");
const formActive = ref(true);
const formProjects = ref<string[]>([]);

async function loadData(): Promise<void> {
  const [uList, pList] = await Promise.all([
    apiFetch<UserOut[]>("/api/users"),
    apiFetch<ProjectOut[]>("/api/projects"),
  ]);
  users.value = uList;
  projects.value = pList;
}

function resetForm(): void {
  editingUser.value = null;
  formEmail.value = "";
  formName.value = "";
  formPassword.value = "";
  formRole.value = "cliente";
  formActive.value = true;
  formProjects.value = projects.value[0] ? [projects.value[0].slug] : [];
}

function startEdit(u: UserOut): void {
  editingUser.value = u;
  formEmail.value = u.email;
  formName.value = u.name;
  formPassword.value = "";
  formRole.value = u.role;
  formActive.value = u.is_active;
  formProjects.value = [...u.project_slugs];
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
    resetForm();
    await loadData();
  } catch (err) {
    errorMsg.value = (err as Error).message;
  }
}

onMounted(async () => {
  await loadData();
  resetForm();
});
</script>

<template>
  <div class="page-container">
    <h2 style="margin-top: 0">Gestão de Contas e Acessos</h2>

    <div v-if="errorMsg" class="alert-error" style="margin-bottom: 1rem">{{ errorMsg }}</div>
    <div v-if="infoMsg" class="alert-success" style="margin-bottom: 1rem">{{ infoMsg }}</div>

    <div class="users-grid">
      <form class="card" style="display: flex; flex-direction: column; gap: 0.75rem" @submit.prevent="saveUser">
        <h3 style="margin: 0">
          {{ editingUser ? `Editar ${editingUser.email}` : "Criar Nova Conta" }}
        </h3>

        <label class="lbl">
          Nome
          <input v-model="formName" class="input" required />
        </label>

        <label v-if="!editingUser" class="lbl">
          E-mail
          <input v-model="formEmail" type="email" class="input" required />
        </label>

        <label class="lbl">
          {{ editingUser ? "Nova senha (deixe em branco para manter)" : "Senha inicial (mín. 10 caracteres)" }}
          <input
            v-model="formPassword"
            type="password"
            class="input"
            :required="!editingUser"
            minlength="10"
            maxlength="72"
          />
        </label>

        <label v-if="auth.isAdmin" class="lbl">
          Role (Perfil)
          <select v-model="formRole" class="select">
            <option value="cliente">Cliente (somente projetos vinculados, prompt fluxos/menus)</option>
            <option value="suporte">Suporte (todos os projetos, prompt técnico, analytics)</option>
            <option value="admin">Admin (acesso total + chaves e origens de nuvem)</option>
          </select>
        </label>

        <label v-if="editingUser" style="display: flex; align-items: center; gap: 0.5rem; font-size: 0.9rem">
          <input v-model="formActive" type="checkbox" />
          Conta ativa
        </label>

        <div v-if="formRole === 'cliente'" class="lbl">
          <span>Projetos vinculados ao Cliente</span>
          <div class="proj-checks">
            <label
              v-for="p in projects"
              :key="p.slug"
              style="display: flex; align-items: center; gap: 0.45rem; font-weight: 400"
            >
              <input v-model="formProjects" type="checkbox" :value="p.slug" />
              {{ p.name }} (<code>{{ p.slug }}</code>)
            </label>
          </div>
        </div>

        <div style="display: flex; gap: 0.5rem; margin-top: 0.3rem">
          <button type="submit" class="btn">
            {{ editingUser ? "Salvar alterações" : "Criar conta" }}
          </button>
          <button v-if="editingUser" type="button" class="btn-ghost" @click="resetForm">
            Cancelar
          </button>
        </div>
      </form>

      <section class="card">
        <h3 style="margin-top: 0">Contas Cadastradas ({{ users.length }})</h3>
        <table class="table">
          <thead>
            <tr>
              <th>Usuário</th>
              <th>Role</th>
              <th>Projetos</th>
              <th>Status</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="u in users" :key="u.id">
              <td>
                <strong>{{ u.name }}</strong>
                <div style="font-size: 0.8rem; color: var(--text-muted)">{{ u.email }}</div>
              </td>
              <td>
                <span
                  class="badge"
                  :class="u.role === 'admin' ? 'badge-primary' : u.role === 'suporte' ? 'badge-warn' : 'badge'"
                >
                  {{ u.role }}
                </span>
              </td>
              <td style="font-size: 0.82rem">
                <span v-if="u.role !== 'cliente'" style="color: var(--text-muted)">Todos</span>
                <span v-else>{{ u.project_slugs.join(", ") || "Nenhum" }}</span>
              </td>
              <td>
                <span class="badge" :class="u.is_active ? 'badge-success' : 'badge-danger'">
                  {{ u.is_active ? "Ativo" : "Inativo" }}
                </span>
              </td>
              <td>
                <button type="button" class="btn-ghost btn-sm" @click="startEdit(u)">
                  Editar
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </div>
</template>

<style scoped>
.users-grid {
  display: grid;
  grid-template-columns: 370px 1fr;
  gap: 1rem;
}
@media (max-width: 920px) {
  .users-grid {
    grid-template-columns: 1fr;
  }
}
.lbl {
  display: flex;
  flex-direction: column;
  gap: 0.3rem;
  font-size: 0.86rem;
  font-weight: 600;
}
.proj-checks {
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
  padding: 0.6rem;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
}
</style>
