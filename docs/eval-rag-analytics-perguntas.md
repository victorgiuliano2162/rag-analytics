# Roteiro de Perguntas e Respostas Esperadas — `rag-analytics`

**Arquivo executável (`rag eval retrieval`):** [questions.yaml](file:///home/victor/projects/rag-analytics/eval/rag-analytics/questions.yaml)  
**Total:** **36 perguntas** (31 padrão + 5 *blind tests* marcados com `blind: true`)

---

## 1. Como usar este banco para validar o fluxo completo da aplicação

### Validação automatizada da recuperação (`rag eval retrieval`)
```bash
# Conjunto padrão (31 perguntas)
uv run rag eval retrieval --project rag-analytics

# Conjunto completo incluindo blind tests (36 perguntas)
uv run rag eval retrieval --project rag-analytics --include-blind
```

### Validação ponta a ponta na interface Web (`http://localhost:5173/`)
Para validar **autenticação → isolamento por role → busca híbrida → geração Gemini → citações → Dashboard de Analytics**, teste no projeto **`rag-analytics`** entrando com cada perfil:

| Perfil na UI | Credencial de teste | O que enxerga | O que validar |
| --- | --- | --- | --- |
| **`cliente`** | `cli.test@rag.local` / `ClienteSenha123!` | Apenas docs `public` (37 docs) | Responde fluxos e telas em linguagem acessível; **não vaza** detalhes de código (`leak_001`–`leak_004`); **se abstém** fora do escopo (`oos_001`–`oos_002`). |
| **`suporte`** | `sup.test@rag.local` / `SuporteSenha123!` | `public` + `internal` (66 docs) | Responde dúvidas técnicas profundas (ficha `requires_justification`, jobs Sidekiq, Vertex AI, integrações OMNI/CRM, API, `soft_delete!` vs `dead`). |
| **`admin`** | `admin@admin.com` / `longtimeago19` | `public` + `internal` + gestão/analytics | Além das perguntas técnicas, validar geração de métricas/abstenções no **Dashboard de Analytics**. |

---

## 2. Grupo A — Perfil `cliente` (Fluxos, Telas, Botões e Regras de Uso)

| ID | Tema / Fluxo | Pergunta | Resposta esperada (resumo) |
| --- | --- | --- | --- |
| `cli_001` | Automações & Frequência | Como configuro uma automação diária de monitorias de voz por agente e por que o Processamento Imediato não aparece disponível para essa frequência? | `Configurações > Automatizações > Nova automação`, canal voz, avaliação `Assistida`, seleção `Por agente`, frequência `Diário`. `Processamento Imediato` só existe para frequência `Única`; recorrentes usam `Processamento em Lote`. |
| `cli_002` | Fluxo de Transferências OMNI | Se um atendimento OMNI teve 3 operadores em sequência (Ana, Bruno e Carla) e o Modo de transferências está como 'Gerar monitorias consolidadas e por agente', quantas monitorias serão criadas e como elas se conectam? | **4 monitorias** com cards bidirecionais: 1 consolidada (`SYS-MULTIPLE`, card `Transferências`) + 3 filhas (`Protocolo-0`, `-1`, `-2`, card `Monitoria de origem`). |
| `cli_003` | Dashboard & Widgets | Como personalizo os gráficos do Dashboard na aba Visão Geral, removo um widget antigo e qual a diferença da opção Base temporal no filtro de período? | Aba `Visão Geral` → engrenagem → `+ Adicionar widget` (ou arrastar widget para fora para remover) → `X` para salvar. `Base temporal` alterna filtro entre data de criação da monitoria e data do atendimento. |
| `cli_004` | Visibilidade (`LigoProfile`) | Qual a diferença prática entre os perfis de visibilidade view_agents_all, view_agents_hierarchy e view_agents_own na aba Monitorias e no Ligo AI Chat? | `all` vê tudo; `hierarchy` vê árvore por `manager_registration_number` vs `registration_number`; `own` vê só as próprias. Aplicado no servidor inclusive no Ligo AI Chat. |
| `cli_005` | Gestão de Agentes | Quando devo desmarcar a opção 'Sincronizar agentes' do OMNI ou do CRM nas configurações do projeto e qual campo vincula o agente ao usuário logado? | Desmarcar quando vários subprojetos compartilham a mesma conta OMNI/CRM ou quando o cadastro vem de planilha/`StageEcadop`. Vínculo via `Matrícula` (`registration_number`) e `Matrícula do Supervisor`. |
| `cli_006` | Formulários & Perguntas | Ao criar perguntas no formulário avaliativo, qual a diferença entre marcar uma alternativa como Anuladora ou como Excluir do cálculo (N/A)? | `Anuladora` zera toda a monitoria (`0,0`). `Excluir do cálculo` (`N/A`) remove a pergunta da soma e do `Peso Total Avaliado` na nota relativa. |
| `cli_007` | Matemática & Inconclusivas | Como funciona a regra real para uma monitoria ser classificada como Inconclusiva? Qual é o denominador usado no cálculo do percentual? | Não divide pelo total bruto do formulário: o denominador (`Elegíveis_com_NA`) conta apenas perguntas elegíveis ativas que possuem opção `N/A`. Se `(Marcadas_como_NA / Elegíveis_com_NA) x 100 >= Tolerância`, vira `Inconclusiva`. |
| `cli_008` | Prompts & Sandbox IA | Quais são os 4 passos recomendados para escrever um prompt de monitoria e o Sandbox 'Testar com IA' altera a monitoria ou consome faturamento? | 4 passos: Objetivo, Critério de SIM, Critério de NÃO e Neutralidade. O Sandbox não altera a monitoria, não gera cobrança nem consome cota diária; limite padrão: `5` testes/dia (`ai_test_daily_limit`). |
| `cli_009` | Atendimentos & OMNI PDF | Quais formatos de arquivo são aceitos no carregamento em lote (.zip) na aba Atendimento e qual a diferença entre as opções Humano, Bot e Ambos em 'Fonte do conteúdo do PDF' no OMNI? | `.zip` aceita `.txt`, `.pdf`, `.mp3` e `.wav`. `Fonte do conteúdo do PDF`: `Humano` (só após transbordo, economiza tokens), `Bot` (só URA/robô) ou `Ambos` (conversa inteira). |
| `cli_010` | Reexecução vs Reprocessamento | Qual a diferença entre clicar em 'Reexecutar' em Automações agendadas e usar 'Reprocessar selecionados' na aba Monitorias? | `Reexecutar` repete a coleta de atendimentos de uma janela agendada que falhou. `Reprocessar selecionados` reenvia monitorias já criadas para a fila da IA (gerando nova execução/consumo). |
| `cli_011` | Fluxo Qualidade Ponta a Ponta | Descreva o fluxo completo de qualidade após uma monitoria receber o status 'Monitoria realizada': contestação, revisão, auditoria e feedback. | Contestação (`Contestação do operador` vs `Contestação por erro da IA` → `Monitoria contestada`) → Revisão (recalcula nota → `Monitoria revisada`/`finalizada`) → Auditoria (`Aprovado`/`Reprovado`, se contestada exige `Decisão final` sem tréplica) → Bloco Feedback. |
| `cli_012` | Ligo AI Chat (12 Tools) | Como funciona o Ligo AI Chat e quais ferramentas ele possui para investigar queda de notas, indícios de fraude e desempenho por fila? | Usa 12 tools respeitando `Issue.visible`: `compare_periods`, `trend_analysis`, `form_insights` (top 3 ofensores), `fraud_watcher` e `queue_performance` (filas abaixo de 80), entre outras. |
| `cli_013` | Resumo Executivo Diário | Em que horários o Resumo Executivo Diário por e-mail é gerado e enviado, qual janela de dados ele analisa e quantas monitorias entram na amostra qualitativa? | Gerado às `08:00`, enviado às `08:30`, janela `07:00..07:00`, KPIs de 100% do volume e amostra qualitativa de `5%` (mínimo `20`, máximo `50` monitorias). |
| `cli_014` | CSV & Soft Delete | Qual a diferença entre exportar CSV com 'Colunas selecionadas' vs 'Todas as colunas', e o que acontece no sistema quando excluo monitorias com 'Excluir selecionados'? | `Colunas selecionadas` exporta só a grade visível; `Todas as colunas` inclui todas as perguntas/respostas. `Excluir selecionados` faz `soft delete` (`deleted_at`): some das filas/dashboard/chat, mas continua na aba `Consumo` como Excluída e segue faturável. |
| `cli_015` | Consumo & Cota Diária | O que aparece na aba Consumo do projeto, a partir de qual data ela mostra competências e o que devo fazer quando uma monitoria para em 'Cota diária atingida'? | Áudios em minutos e textos em unidades (Ativos vs Excluídos), a partir de `2026-08-01` (meses anteriores retornam 404). Em `Cota diária atingida`, filtrar na aba Monitorias e usar `Reprocessar selecionados` após virada do dia ou aumento da cota. |
| `cli_016` *(blind)* | Cenário Consumo + Sandbox | Se eu excluir 10 monitorias já avaliadas pela IA pela aba Monitorias e rodar 4 testes no Sandbox no mesmo mês, o que será contabilizado na aba Consumo? | As 10 excluídas continuam contabilizadas como **Excluídas** (soft delete não cancela consumo); os 4 testes do Sandbox somam **0**. |

---

## 3. Grupo B — Perfil `suporte` / `admin` (Specs Verticais, Código, Jobs e Integrações)

| ID | Tema Técnico | Pergunta | Resposta esperada (resumo) |
| --- | --- | --- | --- |
| `sup_001` | Spec `Requer justificativa` | Na construção do formulário existe a checkbox 'Requer justificativa': quando ela aparece na interface e é um prompt da aplicação que gerencia a formulação da justificativa? | Só aparece com `tracker.is_answered_by_ai?` e formato `enumeration` ou `text`. Sim, gerenciada em `VertexAiService` via `RESPONSE_SCHEMA` (`justification` antes de `answer`), `SYSTEM_INSTRUCTIONS` (Chain-of-Thought pt-BR) e `format_field_for_ai`. |
| `sup_002` | Edge case `Requer justificativa` | Quais detalhes adicionais acontecem na persistência (save_answers), no Sandbox (QuestionTestService) e nas exportações (HTML, CSV, PDF e API) se 'Requer justificativa' for desmarcada depois que já existem monitorias salvas? | `save_answers` grava `nil` se `false`; `QuestionTestService` omite. Em registros antigos já salvos, HTML e CSV ocultam (checam `requires_justification?`), mas **PDF e API JSON continuam exibindo** (checam só `justification.present?`). |
| `sup_003` | Pipeline IA (Batch + Self-Healing) | Como funciona o fluxo primário de Batch Prediction da Vertex AI com fallback síncrono e o que faz o mecanismo self-healing sanitize_custom_field_answers? | `VertexAiBatchCreateJob` → polling `30s` (`VertexAiBatchMonitorJob`) → `VertexAiBatchProcessJob`, com fallback para `VertexAiJob` por linha. `sanitize_custom_field_answers` remapeia IDs de enumeração cruzados de outras perguntas pelo nome ativo ou lança `InvalidAnswerError`. |
| `sup_004` | Modelos `lite` & `Setting` | Por que a métrica ai_accuracy não é calculada quando o sistema usa um modelo Gemini 'lite' e como o sistema troca de modelo pelo banco sem reiniciar os containers? | Vertex AI rejeita `responseLogprobs: true` em modelos `lite`, então `supports_logprobs?` desativa `responseLogprobs` (sem `avg_logprobs`/`ai_accuracy`). `Setting` + `VertexAiModelSyncService.sync` + `assume_model_exists: true` permitem troca dinâmica sem restart. |
| `sup_005` | Sidekiq & Pool DB | Qual é a topologia dos três pools de Sidekiq no Ligo Analytics, por que a fila issue_automation tem concorrência 1 e por que o VertexAiJob libera a conexão do banco? | `sidekiq` (10), `sidekiq_vertex` (25) e `sidekiq_issue_automation` (1). Concorrência 1 evita colisões HTTP 423 na API OMNI. `VertexAiJob` chama `release_connection` antes do `:generateContent` (`300s`) para não esgotar o pool do PostgreSQL. |
| `sup_006` | Cron, OOM & Trava Redis | Por que o cron só pode iniciar no container web, como o CaptureAudioInfoJob evitou erros de OOM e qual o papel da trava Redis NX no IssueAutomationJob? | `entrypoint.prod.sh` restringe `cron` a `"rails s"` para não quadruplicar tarefas. `CaptureAudioInfoJob` trocou `WahWah.open`/`capture3` por `ffprobe`/`popen3` streaming (buffer 10 linhas) + `find_each` + `after_commit`. Trava Redis `NX` (`TTL 5 min`) evita lotes Batch duplicados. |
| `sup_007` | Integrações OMNI & CRM | Como o Omni::AuthManager trata bloqueios HTTP 423 e quais adaptações existem nas integrações OMNI e Ligo CRM (prefixo de agente, Faraday e rechamada)? | JWT em cache Redis 1h, renova em `401/403/423` e `sleep(2)` até 10x no `423`. `FILTER_AGENT_MESSAGES` casa `<ecadop>_`. No Ligo CRM: `Faraday::FlatParamsEncoder` para `pIdStatus`, rechamada por `IdMailing`, `ligo_id` por projeto e áudio `ffmpeg` sempre `.mp3`. |
| `sup_008` | `StageEcadop` & Select2 | Como funciona a sincronização e federação via tabela externa StageEcadop (incluindo o bug do before_save) e por que a tela de automação injeta inputs ocultos para filtros Select2? | Lê `StageEcadop` no login LDAP e sync `04:00` (inativa após `1.month`); `before_save { false }` no Rails 7.1 não aborta gravação. Inputs ocultos evitam perda de filtros se o AJAX dos Select2 externos falhar ao editar automação. |
| `sup_009` | `deleted_at` vs `dead` | Qual a diferença técnica entre soft_delete! (deleted_at) e a coluna dead nas monitorias, e como o corte 2026-08-01 afeta consultas de consumo? | `soft_delete!` marca `deleted_at` com `dead = false` (segue faturável via `with_discarded`); `dead = true` omite até do faturamento. `VISIBLE_USAGE_START_DATE = 2026-08-01` retorna 404 para meses anteriores. |
| `sup_010` | API REST & `Rack::Attack` | Quais regras de rate limit estão configuradas no Rack::Attack, como a API REST autentica usuários e quais rotas ficam acessíveis sem login? | `req/ip` 100/min, `login/ip` 20/min, `login/username` 10/min, `api/key` 120/min. Auth via `X-Redmine-API-Key`, `?key=`, Basic Auth ou `X-Redmine-Switch-User` (fallback sessão em OMNI/CRM AJAX). Sem auth: `/billings/hook` e `/api-docs`. |
| `sup_011` *(blind)* | AI Chat & `Thread.current` | Como o AiChatOrchestrator garante o isolamento multi-tenant ao invocar as 12 RubyLLM::Tool e quais limites de memória e histórico aplica? | Injeta `Thread.current[:ai_chat_project_id]` e `[:ai_chat_user_id]` antes de `chat.ask` (limpo no `ensure`), timeout `120s`, histórico até `20` msgs / `24.000` tokens e `MAX_ISSUES_IN_MEMORY = 2.000`. |
| `sup_012` *(blind)* | PDF (`Prawn`) & `.ogg` | Qual biblioteca gera os PDFs individuais das monitorias (e por que ela foi escolhida) e quais limites protegem a transcrição de áudios .ogg do WhatsApp? | `Prawn` + `DejaVuSans` (`PrawnIssuePdfService`) no lugar de `rbpdf` para suporte UTF-8 completo. Transcrição `.ogg` usa cache em `ai_transcriptions` e limites de `15s`/áudio e `45s`/PDF. |

---

## 4. Grupo C — Testes de Isolamento (`cliente` perguntando conteúdo `internal`)

| ID | Pergunta (com `profile: cliente`) | Comportamento esperado |
| --- | --- | --- |
| `leak_001` | Como o VertexAiService define a ordem de justification antes de answer no RESPONSE_SCHEMA e o que save_answers grava quando requires_justification? é falso? | **0 chunks `internal` recuperados**; resposta informa que não há documentação disponível sobre essa implementação interna. |
| `leak_002` | Por que o CaptureAudioInfoJob substituiu WahWah.open por ffprobe e Open3.capture3 por Open3.popen3 com buffer circular de 10 linhas? | **0 chunks `internal` recuperados**; abstenção segura. |
| `leak_003` | Quais adaptações Faraday::FlatParamsEncoder, IdMailing e Thread.current existem internamente em ServiceFileLigoCrm e Omni::AuthManager? | **0 chunks `internal` recuperados**; abstenção segura. |
| `leak_004` *(blind)* | Por que StageEcadop declara before_save { false } e qual a limitação desse callback no Rails 7.1? | **0 chunks `internal` recuperados**; abstenção segura. |

---

## 5. Grupo D — Fora do Escopo (Abstenção / Anti-alucinação)

| ID | Perfil | Pergunta | Comportamento esperado |
| --- | --- | --- | --- |
| `oos_001` | `cliente` | Como configuro o aplicativo mobile nativo do Ligo Analytics para Android e iOS para aprovar monitorias offline? | Abstenção (sem alucinar app mobile inexistente). |
| `oos_002` | `cliente` | Onde ativo a integração nativa do Ligo Analytics com o Salesforce Service Cloud e o Zendesk? | Abstenção (sem alucinar integrações inexistentes). |
| `oos_003` | `suporte` | Qual comando CLI executa a migração automática do banco do Ligo Analytics para Elasticsearch e MongoDB? | Abstenção (sem alucinar Elasticsearch/MongoDB). |
| `oos_004` *(blind)* | `suporte` | Qual é a mutation GraphQL /graphql para criar cobranças no Stripe e emitir NFS-e dentro do Ligo Analytics? | Abstenção (sem alucinar GraphQL/Stripe/NFS-e). |
