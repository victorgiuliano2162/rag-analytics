# Runbook Operacional — RAG Analytics

Guia rápido de diagnóstico e recuperação para incidentes comuns em operação.

---

## 1. Verificação geral de saúde

Sempre comece executando:

```bash
uv run rag doctor
```

O comando valida conexão ao PostgreSQL, extensões `vector` e `unaccent`, servidor Ollama, modelo `bge-m3` (1024 dimensões), binário do `pandoc`, `APP_SECRET_KEY` (Fernet) e presença da chave do Gemini.

---

## 2. Cota do Gemini (free tier) esgotada ou chave revogada

**Sintomas:** respostas no chat falham com `llm_rate_limited` (*"Cota diária do Gemini esgotada"*) ou `llm_auth_failed`.

**Ação imediata (sem reiniciar o servidor):**
1. Acesse a interface com uma conta **`admin`** em **Configurações → Provedor de IA (Gemini)**.
2. Gere uma nova chave gratuita no Google AI Studio (em projeto **sem faturamento vinculado**; lembre-se de que a cota do free tier é por projeto do Google Cloud, não por chave dentro do mesmo projeto).
3. Clique em **Testar chave** e depois em **Salvar e rotacionar chave**. O cliente em memória é atualizado instantaneamente (*hot-reload*) e o evento fica registrado na aba **Auditoria**.
4. **Contingência offline opcional:** caso precise operar temporariamente sem Gemini, defina `LLM_PROVIDER=auto` ou `ollama` no `.env` e baixe um modelo leve no contêiner Ollama (`docker compose exec -T ollama ollama pull gemma3:4b`).

---

## 3. Ollama não responde (falha em embeddings ou indexação)

**Sintomas:** `retrieval_failed` no chat ou erro de conexão em `rag ingest`.

**Ação:**
```bash
docker compose ps
docker compose up -d ollama
docker compose exec -T ollama ollama list
# Se o volume foi recriado do zero:
docker compose exec -T ollama ollama pull bge-m3
```

---

## 4. Falha na sincronização ou reindexação de documentos (Local / S3 / GCS)

**Sintomas:** `Reindexação` na tela de Projetos termina com status `failed`.

**Ação:**
- **Origem Local:** confirme que a pasta existe dentro de `CORPUS_DIR` (`./corpus/<slug>`) e que `manifest.yaml` possui sintaxe YAML válida (`uv run rag inventory --project <slug>`).
- **Origem em Nuvem (S3 / GCS):**
  1. Certifique-se de que as dependências extras de nuvem estão instaladas (`uv sync --extra cloud`).
  2. Em **Configurações → Origem dos Documentos**, selecione o projeto e clique em **Testar conexão**.
  3. Utilize sempre credenciais *read-only* no bucket (`s3:GetObject` + `s3:ListBucket` ou `Storage Object Viewer` no GCS).

---

## 5. Usuário perdeu a senha ou precisa ter sessão encerrada

Para redefinir a senha via terminal e **revogar imediatamente todas as sessões ativas** do usuário:

```bash
uv run rag users reset-password --email usuario@empresa.com
```

Pela interface web, contas `admin` podem redefinir senhas e desativar qualquer usuário em **Usuários** (contas `suporte` podem fazê-lo apenas para usuários `cliente`).

---

## 6. Backup, restauração e `APP_SECRET_KEY`

Embora a tabela `chunks` possa ser reconstruída reindexando o corpus, as tabelas `users`, `projects`, `user_projects`, `project_sources`, `app_secrets`, `audit_logs` e `query_logs` contêm dados operacionais críticos.

**Backup do banco:**
```bash
docker compose exec -T db pg_dump -U rag -Fc rag > backup-$(date +%F).dump
```

**Restauração:**
```bash
docker compose exec -T db pg_restore -U rag -d rag --clean --if-exists < backup-AAAA-MM-DD.dump
```

> **Importante:** guarde uma cópia segura da variável `APP_SECRET_KEY` em um cofre de senhas separado do dump do banco. Se `APP_SECRET_KEY` for perdida, o servidor continuará iniciando normalmente, mas a chave do Gemini e as credenciais S3/GCS salvas em `app_secrets` precisarão ser recadastradas na tela de Configurações.
