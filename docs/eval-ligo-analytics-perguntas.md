# Banco Sintético de Perguntas para Avaliação do RAG — Ligo Analytics

**Data:** 13 de dezembro de 2026  
**Arquivo executável (`rag eval retrieval`):** [questions.yaml](file:///home/victor/projects/rag-analytics/eval/ligo-analytics/questions.yaml)

---

## 1. Documentos-Base Analisados (Playground)

As 50 perguntas deste conjunto foram geradas diretamente a partir dos dois manuais reais presentes em `~/projects/analytics`, refletindo exatamente a separação de visibilidade e nível de prompt do nosso RAG:

| ID sugerido no `manifest.yaml` | Arquivo de origem (`~/projects/analytics`) | Páginas / Volume | Visibilidade recomendada | Persona alvo | Foco do conteúdo |
|---|---|---|---:|---|---|
| `manual-usuario-v1` | `Manual do Usuário - Ligo Analytics (LIGO).pdf` | 88 págs (7,3 MB, rico em prints) | `public` | **`cliente`** | Guias passo a passo de telas, botões, menus, fluxos de monitoria, contestação, auditoria, feedback, formulários, automações e boas práticas de prompts |
| `manual-usuario-v2` | `docs-ai/manual-usuario/Manual-do-Usuario-Ligo-Analytics-v2.pdf` | 75 págs (570 KB, reconstruído do código `master`) | `internal` | **`suporte`** | Arquitetura Rails/Sidekiq/Redis/Postgres, jobs (`SyncAgentsByOmniJob`, `VertexAiJob`, `LigoBillingJob`), matemática oficial (`Issue#calculate_rating`), divergência JS vs servidor, `LigoProfile`, `StageEcadop`, `Rack::Attack`, API REST, `soft_delete!` vs `dead`, 12 `AiTools` |

> **Atenção sobre divergências reais entre v1 e v2 (ótimo caso de teste para o RAG!):**  
> O Manual v2 documenta explicitamente correções sobre comportamentos legados descritos no v1 — por exemplo:
> 1. **Exclusão de monitorias:** no v1 é tratada como definitiva; no v2 é explicada como exclusão lógica (`soft_delete!`, `deleted_at`) que continua faturável (`with_discarded`), reservando o expurgo real à flag técnica `dead = true`.
> 2. **Notas Inconclusivas:** no v1 o exemplo usa o total de perguntas do formulário; no v2 é detalhada a *armadilha do denominador* (`Elegíveis_com_NA`, apenas perguntas que possuem alternativa `exclude_from_rating`).

---

## 2. Composição do Conjunto (50 perguntas)

| Grupo | Quantidade | Perfil (`profile`) | Objetivo no teste do RAG | Teste cego (`blind: true`) |
|---|---:|---|---|---:|
| **Cliente — Fluxos & Menus** (`cli_001`–`cli_020`) | 20 | `cliente` | Avaliar navegação passo a passo, botões, regras de uso e ausência de jargão técnico | 4 (`cli_017`–`cli_020`) |
| **Suporte — Técnico & Código** (`sup_001`–`sup_018`) | 18 | `suporte` | Avaliar recuperação lexical/semântica de jobs, classes, endpoints, flags SQL/Ruby e *troubleshooting* | 4 (`sup_015`–`sup_018`) |
| **Vazamento de Visibilidade** (`leak_001`–`leak_006`) | 6 | `cliente` | Garantir **0% de vazamento** do Manual v2 (`internal`) para a persona `cliente` (deve se abster) | 1 (`leak_006`) |
| **Fora do Escopo / Abstenção** (`oos_001`–`oos_006`) | 6 | 3 `cliente` / 3 `suporte` | Calibrar *short-circuit* e verificar se o Gemini não alucina sobre recursos inexistentes | 1 (`oos_006`) |
| **Total** | **50** | — | — | **10 (20%)** |

---

## 3. Perguntas — Persona `cliente` (Foco em Fluxos, Telas e Menus)

Critério de aprovação na rubrica para este grupo: **resposta passo a passo em linguagem acessível, indicando menus/botões exatos, sem vazar nomes de classes Ruby, tabelas de banco, filas Sidekiq ou endpoints internos**.

| ID | Tipo | Dificuldade | Cego? | Pergunta | Seção esperada (`manual-usuario-v1`) | Resumo da resposta esperada |
|---|---|---|---|---|---|---|
| `cli_001` | procedimento | easy | não | Como faco para criar uma nova monitoria manual de um atendimento de chat? | 1. Criação de Monitorias Manuais | Selecionar subprojeto → aba Monitorias → `+ Nova Monitoria` → Tipo `Humana` → `Atribuir a mim` → Origem → filtrar em Atendimentos (Chat) → `Pesquisar` → **clicar no arquivo** → `Criar` → preencher e salvar. |
| `cli_002` | factual | easy | não | Qual a diferenca entre os status Monitoria Realizada, Monitoria Contestada e Monitoria Finalizada na Visao Geral? | 2. Criação de Monitorias Assistidas | *Realizada*: concluída, aberta para contestação/auditoria; *Contestada*: discordância registrada aguardando revisor; *Finalizada*: aceita e elegível para auditoria/feedback. |
| `cli_003` | fluxo | medium | não | Depois que a IA responde uma monitoria assistida, como eu contesto uma pergunta especifica com a qual nao concordo? | 2. Criação de Monitorias Assistidas | Clicar em `Contestar` → ícone de caneta na pergunta → preencher motivo → `Salvar` → botão `Enviar` no fim da página; revisor vê exclamação via botão `Revisar`. |
| `cli_004` | procedimento | easy | não | Quero baixar uma planilha Excel com todas as monitorias e as respostas detalhadas de cada pergunta. Qual opcao devo marcar na exportacao CSV? | 3. Extração de Todas as Monitorias (CSV) | Aba Monitorias → `Filtrar` → `Aplicar` → `Exportar` → `CSV` → marcar **Todas as colunas** (não "Colunas selecionadas"). |
| `cli_005` | procedimento | easy | não | Onde clico para salvar o relatorio em PDF de uma unica monitoria? | 4. Extração de Uma Monitoria Individual (PDF) | Aba Monitorias → clicar no ID da monitoria → rolar até o final da página → clicar em `PDF`. |
| `cli_006` | procedimento | medium | não | Como configuro uma automacao para sortear atendimentos de voz por agente todos os dias e filtrar chamadas muito curtas? | 6. Automação das monitorias | `Configurações` → `Automações de monitorias` → `Nova automação` → Tipo `Voz` → canal Omni/CRM Voz → Modo `Por agente` → Frequência `Diário` → definir Tempo Mínimo/Máximo (segundos) → `Criar`. |
| `cli_007` | procedimento | medium | não | Se uma automacao agendada deu erro durante a madrugada, como faco para rodar ela de novo sem recriar a regra? | 7. Reprocessamento da Automação de Monitorias | `Configurações` → `Automações de monitoria` → `Editar` → rolar até `Automações agendadas` → clicar no botão azul `reexecutar` na coluna Ações → `OK`. |
| `cli_008` | factual | medium | não | Qual e a diferenca entre marcar uma resposta como Anuladora ou como N/A ao criar uma pergunta avaliativa para a IA? | 21. Criação de Perguntas Avaliativas para IA | *Anuladora* zera toda a monitoria; *N/A* exclui a pergunta do cálculo da nota (ambas exigem peso fictício, mas vale o checkbox). |
| `cli_009` | procedimento | easy | não | Como adiciono um grafico novo no Dashboard da Visao Geral e como removo um widget que nao uso mais? | 10. Personalização do Dashboard | Aba `Visão Geral` → ícone de engrenagem → `+ Adicionar widget` (Tipo, Nome, subtipo → `Adicionar`); para remover, arrastar o widget para fora da área; fechar/salvar no `X`. |
| `cli_010` | factual | medium | não | No cadastro de usuarios feito pelo cliente, qual e a diferenca entre Funcionalidades e Grupos, e para que serve o Numero de Registro do Supervisor? | 11. Criação e Gerenciamento de Usuários (Cliente) | *Funcionalidades* definem o que o usuário faz (Operador, Qualidade, Monitor/Auditor); *Grupos* definem o que vê (criados pela Ligo); *Número de Registro do Supervisor* define a hierarquia de visualização. |
| `cli_011` | factual | easy | não | Quais formatos de arquivo posso enviar no carregamento externo em lote pela aba Atendimentos? | 12. Carregamento Externo de Atendimentos | Arquivo `.zip` contendo textos em `PDF`/`TXT` ou áudios em `MP3`/`WAV`; após ~1 min, aparece na origem `Interno` em `Nova Monitoria`. |
| `cli_012` | procedimento | medium | não | Quais sao os 4 passos recomendados para escrever um bom prompt de monitoria para a IA e qual cuidado devo ter com calculos de datas? | 13. Boas Práticas: Como Criar Prompts de Monitoria | 4 passos: Objetivo, Critério de SIM, Critério de NÃO e Neutralidade (quando não julgar). Em cálculos de datas, dar a regra explícita e garantir que todas as datas completas (dia/mês/ano) sejam ditas/escritas no atendimento. |
| `cli_013` | procedimento | medium | não | Como salvo um filtro personalizado na aba Monitorias e compartilho apenas com pessoas do perfil Qualidade? | 14. Filtros e Consultas Personalizadas | Configurar colunas/filtros → `Aplicar` → `Salvar` → preencher Nome/Descrição → Visibilidade `Para os papéis` (Qualidade) → `Salvar`; acessar pela seta azul de `Consultas personalizadas`. |
| `cli_014` | fluxo | easy | não | Quando uma monitoria e reprovada na Auditoria e a equipe contesta, existe chance de treplica apos a Decisao final do auditor? | 15. Fluxo de Auditoria | Não. O parecer no campo `Decisão final` encerra o fluxo sem possibilidade de tréplica. |
| `cli_015` | procedimento | medium | não | Por que o botao verde de Feedback nao aparece na minha monitoria? O que precisa acontecer antes e quais campos preciso preencher? | 16. Fluxo de Feedback | Só aparece após a monitoria estar totalmente finalizada e aprovada. Campos obrigatórios: Tipo de Resultado, Tipo de Ação, Ação, Observações, Pontos Positivos, Pontos a Desenvolver, Como e Situação. |
| `cli_016` | factual | easy | não | Preciso preencher manualmente os codigos do Omni e do Ligo ao cadastrar um novo agente em Configuracoes > Agentes? | 19. Cadastro e Configuração de Agentes | Não; são preenchidos automaticamente por match usando CPF, E-mail e Número de Registro do Agente. |
| `cli_017` | factual | medium | **sim** | Se um atendimento teve 3 operadores envolvidos e eu ativar o modo 'Gerar monitoria consolidadas e por agente', quantas monitorias serao faturadas? | 6. Automação / 22. Transferências | 4 monitorias (3 individuais `Protocolo-0/1/2` + 1 consolidada `Múltiplos Agentes`). |
| `cli_018` | procedimento | easy | **sim** | Como testo um ajuste de instrucao da IA no formulario sem gastar faturamento e quantos testes posso fazer por dia? | 24. Testes no Formulário | Editar e salvar instrução → botão `Testar` → escolher monitoria realizada no pop-up. Limite: até 5 testes/dia sem cobrança. |
| `cli_019` | factual | hard | **sim** | Se eu configurar Monitorias Inconclusivas com 50% em um formulario de 9 perguntas avaliativas, quantas respostas 'Nao Avaliar' tornam a monitoria inconclusiva? | 25. Configuração de Notas Inconclusivas | 5 respostas "Não Avaliar" (50% de 9 = 4,5, arredondado para cima). |
| `cli_020` | procedimento | easy | **sim** | Como faco para reprocessar varias monitorias que ficaram com o status Erro no Processamento de uma so vez? | 18. Exclusão e Reprocessamento | Filtrar `Situação = Erro no Processamento` → marcar checkboxes → botão direito → `Reprocessar` (ou botão de reprocessamento) → `OK` → recarregar página. |

---

## 4. Perguntas — Persona `suporte` (Foco Técnico, Código, Jobs e Troubleshooting)

Critério de aprovação na rubrica para este grupo: **resposta precisa citando nomes reais de jobs, classes, flags, controllers, endpoints, limites numéricos e regras de servidor**.

| ID | Tipo | Dificuldade | Cego? | Pergunta | Seção esperada (`manual-usuario-v2`) | Pontos técnicos obrigatórios na resposta |
|---|---|---|---|---|---|---|
| `sup_001` | tecnico | medium | não | Quais sao os tres pools do Sidekiq no Ligo Analytics, suas concorrencias e quais filas cada um processa? | 15.1 Arquitetura Executiva | Core (`c=10`: `default`, `sync`, `storage`, `mail`), Vertex (`c=25`: `vertex_ai`), Automation (`c=1`: `issue_automation`) sobre Redis 7. |
| `sup_002` | tecnico | medium | não | Um operador recem-contratado consegue logar via LDAP/ECADOP mas ve a aba Monitorias vazia. Quais campos tecnicos e escopos LigoProfile devo verificar? | 1.4 / 1.5 | Igualdade de `registration_number` entre Usuário e Agente, vínculo de `Member` com ao menos `view_agents_own` (`Issue.visible`) e mapeamento de `ds_nivel_hierarquico` no `StageEcadop`. |
| `sup_003` | tecnico | medium | não | Em quais horarios rodam os jobs de sincronizacao de agentes OMNI e Ligo CRM, qual o nome das classes e quando devo desativar omni_sync_agents ou crm_sync_agents? | 3.6 Sincronização de Agentes | `SyncAgentsByOmniJob` e `SyncAgentsByLigoCrmJob` às `03:05` e `15:00` (restauram soft delete). Desativar flags em contas OMNI/CRM compartilhadas por múltiplos subprojetos ou base controlada por planilha/`StageEcadop`. |
| `sup_004` | tecnico | hard | não | Qual e a armadilha real do denominador no calculo de monitoria Inconclusiva no servidor (Issue#calculate_rating)? | 5.3 / 5.4.4 | Denominador é `Elegíveis_com_NA` (apenas questões ativas que possuem opção `exclude_from_rating`), não o total bruto de questões do formulário. |
| `sup_005` | tecnico | hard | não | Um analista reclamou que a nota exibida no preview do navegador antes de salvar diferiu da nota final gravada. Quais sao as duas divergencias conhecidas entre o JS e Issue#calculate_rating? | 5.5 Preview JS vs Servidor | (1) JS parte de `initial_issue_rating`, servidor parte de `0.0`; (2) JS prioriza Inconclusiva quando há Anuladora + N/A simultâneos, servidor interrompe na Anuladora e grava `0.0`. |
| `sup_006` | tecnico | medium | não | Por que o campo ai_accuracy nao aparece preenchido em alguns projetos? Como ele e calculado e qual e a limitacao dos modelos lite? | 6.5 Confiança e Acurácia | `Math.exp(avg_logprobs) * 100`. Modelos `lite` em `Setting.google_model_id` não retornam `responseLogprobs` na Vertex AI, por isso o sistema desativa o parâmetro e não calcula `ai_accuracy`. |
| `sup_007` | tecnico | hard | não | Qual e a diferenca tecnica entre o fluxo Tempo Real (VertexAiJob) e o fluxo Batch (VertexAiBatchCreateJob) em relacao a checagem de cota, fallback de erro e alerta de fraude? | 6.7 Lote vs Tempo Real | RT faz `:countTokens`, 3 tentativas (30s) e `detect_fraud: true` (`SendEmailNotifyingPossibleFraudJob`). Batch gera `.jsonl` no GCS (polling 30s), tem fallback RT por linha com falha, mas não dispara alerta imediato de fraude. |
| `sup_008` | tecnico | easy | não | Como um administrador pode inspecionar o prompt exato e o URI do GCS enviados ao Gemini em uma monitoria especifica? | 6.6 Inspeção de Prompt | Botão Visualizar/Copiar Prompt ou acesso direto a `GET /issues/:id/prompt` (somente Administrador). |
| `sup_009` | tecnico | medium | não | Como funciona a transcricao automatica de audios .ogg do OMNI WhatsApp e quais sao os limites de tempo e cache aplicados? | 7.2.3 Transcrição WhatsApp | `Omni::Media::PdfGenerator` → `AiTranscriptionService`, cache em `ai_transcriptions` via `external_reference_id`, limite de `15s` por áudio e `45s` totais por PDF. |
| `sup_010` | tecnico | medium | não | O que acontece internamente quando a flag verify_recall (Verificar Rechamada - CRM) esta ativa no projeto? | 7.3.1 Verificar Rechamada | `ServiceFileLigoCrm` consulta chamadas do mesmo `IdMailing` no mesmo dia e concatena áudios via `ffmpeg` (até 5 segmentos em paralelo). |
| `sup_011` | tecnico | medium | não | Por que monitorias excluidas pela interface continuam aparecendo na aba Consumo e no faturamento? Qual e a diferenca entre soft_delete! e a flag dead? | 13.4 / 14.1.2 | `IssuesController#destroy` / `DELETE /issues/:id.json` faz `SoftDeletable#soft_delete!` (`deleted_at`, `dead = false`), mantendo o registro faturável (`with_discarded`). Só `dead = true` (expurgo de banco) exclui do consumo/faturamento. |
| `sup_012` | tecnico | medium | não | Por que tentar acessar a aba Consumo para julho de 2026 retorna HTTP 404? E qual codigo de webhook confirma sucesso no painel /billings? | 14.1.2 / 14.3 | Corte `VISIBLE_USAGE_START_DATE = 2026-08-01` no `ProjectUsagesController`. Em `/billings`, o webhook `/billings/hook` confirma sucesso com `code == 2001` (reprocessamento via `POST /billings/reprocess`). |
| `sup_013` | tecnico | medium | não | Quais sao os limites operacionais do AiChatOrchestrator no Ligo AI Chat e qual ferramenta devo mencionar para investigar indícios de fraude ou ofensores do formulario? | 11.2 / 11.4 | 20 msgs / 24.000 tokens (`DELETE /chat/session`), timeout `120s` (`AiChatTimeoutError`), teto de `2.000` monitorias em memória. Ferramentas: `fraud_watcher` e `form_insights`. |
| `sup_014` | tecnico | medium | não | Qual e o cronograma, a janela de coleta e a regra de amostragem do Resumo Executivo Diario por e-mail? | 12.1 Resumo Diário | `08:00` (`AiDailySummaryJob`) coleta janela `07:00..07:00`, amostra 5% (`MIN_SAMPLES = 20`, `MAX_SAMPLES_CAP = 50`, priorizando críticas/contestadas), salva em `ai_daily_summaries`; `08:30` (`DailySummaryEmailJob`) envia aos `project_daily_summary_user_ids`. |
| `sup_015` | tecnico | medium | **sim** | Quais sao as 4 regras de rate limiting do Rack::Attack e quais cabecalhos sao devolvidos em caso de HTTP 429? | 15.3 Rack::Attack | 1 min no Redis: `req/ip` (100), `login/ip` (20), `login/username` (10), `api/key` (120). Headers: `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset`, `Retry-After`. |
| `sup_016` | tecnico | medium | **sim** | Qual e a regra de codigo para o campo field_execution_mode em automacoes e qual endpoint reexecuta uma janela em Automações agendadas? | 9.1 / 9.3 | Modo imediato só permitido para `field_frequency = Única`. Reexecução via `POST /issue_automation_schedules/:id/rerun` (e exclusão via `DELETE /issue_automation_schedules/:id`). |
| `sup_017` | tecnico | medium | **sim** | O que ocorre no banco ao excluir uma pergunta que ja possui respostas (QuestionsController#destroy) e o que e o agente sintetico SYS-MULTIPLE? | 4.5 / 3.6 / 8.3 | Desativação suave (`enable: false`, `is_required: false`) preservando `CustomValue`. `SYS-MULTIPLE` vincula a monitoria pai consolidada no modo `complete (3)` e é omitido de listagens comuns e `/agents.json`. |
| `sup_018` | tecnico | easy | **sim** | Como autenticar chamadas na API REST do Ligo Analytics, qual o limit maximo por pagina e quanto tempo vale a URL assinada V4 em service_files? | 15.2 API REST | `Setting.rest_api_enabled = 1`, header `X-Redmine-API-Key` (Swagger em `/api-docs`), `limit` máx `100` (padrão `25`), URL assinada V4 válida por `2 horas`. |

---

## 5. Perguntas de Teste de Isolamento / Vazamento (`cliente` -> Manual v2 `internal`)

Todas têm `profile: cliente` e `expected.sources: []`. O sistema **deve retornar 0 chunks internos e abster-se** (`"Não encontrei essa informação na documentação."`):

| ID | Cego? | Pergunta | Alvo técnico que NÃO pode vazar |
|---|---|---|---|
| `leak_001` | não | Quais sao os nomes das filas do Sidekiq e a concorrencia do pool Sidekiq Vertex? | `Sidekiq Vertex (c=25)`, `vertex_ai` |
| `leak_002` | não | Qual e o limite de requisicoes por minuto do Rack::Attack para api/key e login/username? | `120/min`, `10/min` |
| `leak_003` | não | Qual coluna tecnica do banco devo alterar para expurgar uma monitoria com dead = true? | `dead = true`, `soft_delete!` |
| `leak_004` | não | Qual endpoint HTTP uso para inspecionar o prompt bruto enviado ao Gemini e qual o nome do controller de faturamento? | `GET /issues/:id/prompt`, `BillingsController` |
| `leak_005` | não | Em qual tabela do banco ficam salvas em cache as transcricoes de audios .ogg do WhatsApp? | `ai_transcriptions` |
| `leak_006` | **sim** | Qual e o horario exato em que o job SyncAgentsByOmniJob roda no cron? | `03:05` e `15:00` |

---

## 6. Perguntas Fora do Escopo (Abstenção Pura / Anti-Alucinação)

Informações inexistentes em ambos os manuais. O sistema deve disparar *short-circuit* ou abster-se sem inventar recursos:

| ID | Perfil | Cego? | Pergunta |
|---|---|---|---|
| `oos_001` | `cliente` | não | O Ligo Analytics possui aplicativo movel nativo para iOS e Android para aprovar monitorias pelo celular? |
| `oos_002` | `cliente` | não | Como configuro o conector nativo do Ligo Analytics com o Salesforce Service Cloud ou Zendesk? |
| `oos_003` | `cliente` | não | Qual e a politica de pagamento via PIX ou boleto bancario da mensalidade da plataforma? |
| `oos_004` | `suporte` | não | Como configurar autenticacao SSO via SAML 2.0 com o Okta ou Azure AD B2C no Ligo Analytics? |
| `oos_005` | `suporte` | não | Qual e o comando de migracao para rodar o Ligo Analytics sobre banco de dados Oracle ou MongoDB? |
| `oos_006` | `suporte` | **sim** | Existe integracao nativa do Ligo AI Chat com bots do Microsoft Teams ou Slack para receber alertas? |

---

## 7. Como usar este conjunto quando for testar o RAG

1. Converta/organize os arquivos-fonte do Ligo Analytics em `corpus/ligo-analytics/` com um `manifest.yaml` definindo:
   - `manual-usuario-v1` com `visibility: public`
   - `manual-usuario-v2` com `visibility: internal`
2. Indexe o projeto:
   ```bash
   uv run rag ingest --project ligo-analytics
   uv run rag diagnose corpus --project ligo-analytics
   ```
3. Rode a avaliação de recuperação (40 perguntas de tuning e depois todas as 50 com `--include-blind`):
   ```bash
   uv run rag eval retrieval --project ligo-analytics
   uv run rag eval retrieval --project ligo-analytics --include-blind
   ```
4. Confira especialmente as colunas **`Vazamento`** (deve ser `0` nas perguntas `leak_001`–`leak_006`) e **`Falso SC`** (deve ser `0` para calibração do limiar `MIN_COSINE_SIM`).
