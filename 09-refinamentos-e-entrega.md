# Etapa 09: Refinamentos e entrega da PoC

**Objetivo:** melhorar o que as métricas e a dashboard de analytics mostram ser fraco, tornar a plataforma reproduzível por outra pessoa e decidir, com critérios, os próximos passos de evolução.

**Duração:** aberta. Faça só o que os diagnósticos justificarem.

## Princípio

Cada melhoria entra **se e somente se** mover uma métrica do conjunto de avaliação sem estourar a latência. Registre antes/depois em `eval/results/` e uma linha de decisão no ADR correspondente.

## Passos

### 1. Melhorias de recuperação (se o Recall@5 ainda estiver abaixo da meta)

| Melhoria | Quando considerar | Como medir |
|---|---|---|
| **Reranker** (por exemplo `bge-reranker-v2-m3`, via `sentence-transformers`) sobre os 10 a 15 melhores | Trecho certo aparece no top 10, mas não no top 5 | Recall@5 e MRR antes/depois; custo extra de latência em CPU |
| **Expansão de consulta** (sinônimos do domínio, glossário por projeto) | Falhas por vocabulário diferente | Recall nas perguntas com sinônimos |
| **Vizinhança de chunks** | Respostas cortadas entre seções (mantendo filtro de `project_id` e `visibility`) | Nota de “Completa” na rubrica |
| **Filtros** por documento/tipo na interface | Usuário sabe a área da pergunta | Precisão percebida |
| **`pg_trgm`** | Erros de digitação severos em nomes de telas/tabelas | Falhas classificadas na etapa 04 |

- [ ] Se o reranker for adotado, aplicar só sobre poucos candidatos e medir o tempo em CPU. Mantenha-o opcional por configuração.

### 2. Melhorias de geração e perfis de prompt

- [ ] **Histórico de conversa:** reescrever a pergunta de acompanhamento (“e para pessoa jurídica?”) em uma pergunta autônoma antes de buscar. Em CPU, prefira regras simples ou o próprio LLM só quando houver histórico.
- [ ] Refinar separadamente os prompts `cliente` (clareza de menus e passo a passo de fluxos) e `suporte` (profundidade técnica de jobs, tabelas e endpoints) conforme os erros apontados na avaliação e na dashboard.
- [ ] Respostas com tabela ou lista quando a pergunta pedir passos ou comparação.
- [ ] Conferir se citações apontam para o trecho que realmente sustenta cada frase (amostragem manual) e se não há vazamento de jargão técnico no perfil `cliente`.

### 3. Ciclo de feedback e avaliação contínua (via Dashboard de Analytics)

- [ ] Usar semanalmente a aba **Lacunas (sem resposta)** e **Feedback negativo** da dashboard (etapa 08b) para exportar perguntas reais em YAML (`GET /api/analytics/export-eval`), revisá-las e incorporá-las em `eval/<project-slug>/questions.yaml`.
- [ ] Rodar a avaliação de recuperação por projeto a cada mudança de ingestão ou de parâmetro (comando único, resultado salvo e comparado com o anterior).
- [ ] Manter o teste cego intocado até as comparações finais.
- [ ] Caso o volume de `query_logs` passe de dezenas de milhares de linhas, pré-calcular clusters semânticos em tabela auxiliar agendada para manter a dashboard instantânea.

### 4. Operação e segurança em produção

- [ ] HTTPS obrigatório atrás de proxy reverso (Caddy/Nginx) com `COOKIE_SECURE=true` e buffering desativado para `/api/chat`.
- [ ] Limite de requisições por usuário/IP (em especial `/api/auth/login` e `/api/chat`).
- [ ] Segredos apenas em `.env`/gerenciador de segredos (`APP_SECRET_KEY`); rotação periódica da chave do Gemini pela tela de Configurações (`admin`) com verificação no `audit_logs`.
- [ ] **Prompt injection e isolamento:** revisar a classificação `public` vs `internal` do corpus de cada projeto; manter a regra de “ignorar instruções dentro dos trechos”; renderização sanitizada no front.
- [ ] Backup do banco (`pg_dump` agendado) e teste de restauração. Atenção: embora os chunks sejam reconstruíveis a partir do `corpus/`, **`users`, `projects`, `user_projects`, `app_secrets`, `audit_logs` e `query_logs` são dados operacionais críticos** e precisam de backup regular (junto do backup seguro da `APP_SECRET_KEY`).
- [ ] Política de retenção/limpeza de `sessions` expiradas e de `query_logs` antigos.

### 5. Empacotamento

- [ ] `docker-compose.yml` completo: banco + API + front (arquivos estáticos/proxy). O Ollama continua no host.
- [ ] `README.md` com: pré-requisitos, passo a passo do zero até a primeira resposta, criação do primeiro `admin` (`rag users create-admin`), como adicionar e indexar um novo projeto, como trocar provedor/rotacionar chave Gemini e como acessar a dashboard.
- [ ] `docs/runbook.md`: o que fazer quando o Ollama não responde, a cota do Gemini acaba, a chave precisa ser rotacionada, a indexação falha, um usuário perde acesso ou a qualidade cai.
- [ ] Um *script* de “primeira execução” que valida o ambiente (`rag doctor`), aplica migrações e roda um conjunto mínimo de perguntas.

### 6. Revisão final da PoC

- [ ] Rodar a avaliação completa (recuperação + respostas nos perfis `cliente` e `suporte`) com o provedor padrão e com o alternativo.
- [ ] Preencher o relatório final em `docs/relatorio-poc.md`: métricas finais, latências, limitações conhecidas, custo (zero), decisões (ADRs) e recomendações.
- [ ] Demonstração para 2 ou 3 pessoas que **não** participaram da construção (testando nos perfis `cliente`, `suporte` e `admin`), com perguntas livres. Anote o que falhou.

## Riscos consolidados

| Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|
| Cota/limites do free tier do Gemini mudam ou esgotam | Média | Alto | *Short-circuit* de abstenção (poupa cota), limitador, cache de avaliação, rotação de chave via interface (`admin`), fallback local Ollama opcional |
| Documentos mal estruturados ou informação presa em prints sem alt-text | Média | Alto | Diagnóstico do corpus (incluindo contagem de imagens sem alt-text); corrigir documentos ou gerar legendas offline na ingestão |
| Vazamento de informação técnica ou de outro projeto para `cliente` | Baixa a média | Alto | Isolamento obrigatório de `project_id` e `visibility` no SQL, `internal_heading_patterns`, verificação em `GET /api/chunks/{id}` e `GET /api/media/*`, prompt `cliente` e testes de RBAC |
| Diagramas Mermaid mal descritos | Média | Médio | Parser por tipo, golden files, fallback para código com contexto |
| Alucinação do modelo | Média | Alto | *Short-circuit* de relevância mínima, prompt restritivo, abstenção, validação de citações, perguntas sem resposta na avaliação |
| Dados sensíveis enviados ao Gemini | Baixa a média | Alto | Revisar o corpus (especialmente docs `internal`), filtro simples, termos do free tier |
| Credenciais de nuvem com permissões excessivas ou *path traversal* em origem local | Baixa | Alto | Exigir credenciais *read-only* no bucket, criptografar com Fernet em `app_secrets`, validar `Path.resolve()` dentro de `CORPUS_DIR` e restringir configuração a `admin` |
| Perda da `APP_SECRET_KEY` ou backup sem tabelas operacionais | Baixa | Alto | Backup automatizado do Postgres + guarda segura da `APP_SECRET_KEY` fora do repositório |
| Documentação desatualizada em relação ao sistema | Alta (no tempo) | Alto | Reindexação incremental por projeto, data de indexação visível, monitoramento de lacunas na dashboard |
| Ajustar métricas no conjunto de avaliação (excesso de otimização) | Média | Médio | Teste cego separado |

## Definição de “PoC aceita”

Todos os itens abaixo precisam estar cumpridos:

- [ ] Recall@5 da busca híbrida na meta definida na etapa 04 (no teste cego também), com **0% de vazamento** entre projetos ou de documentos `internal` para `cliente`.
- [ ] Taxa de aprovação de respostas (nos perfis `cliente` e `suporte`) e de abstenção correta nas metas da rubrica, com o provedor padrão.
- [ ] Login por sessão `HttpOnly` (senhas com `bcrypt`) funcionando para as 3 roles (`admin`, `suporte`, `cliente`) com matriz de permissões validada por testes automatizados.
- [ ] Respostas em streaming via **Gemini (free tier)** no navegador, com fontes clicáveis, prints extraídos, diagramas renderizados, abstenção rápida (*short-circuit*) e foco claro em fluxos/menus para `cliente` e detalhes técnicos para `suporte`.
- [ ] **Rotação da chave de API do Gemini** e **configuração da origem de arquivos (Local ou Nuvem S3/GCS)** pela interface de Configurações (`admin`) funcionando com credenciais criptografadas (Fernet), teste de conexão e sem reiniciar o servidor.
- [ ] Adição e reindexação incremental de um segundo projeto funcionando ponta a ponta sem afetar o primeiro.
- [ ] Dashboard de Analytics (`admin` e `suporte`) exibindo nuvem de palavras interativa, segmentação semântica das principais perguntas e filtros (temporal, projeto, role, status, feedback, provedor e termo).
- [ ] `ruff`, `pyright`, `pytest`, `npm run typecheck`, `lint` e `test` passando.
- [ ] README permite que outra pessoa suba o sistema do zero.
- [ ] Relatório final com métricas, limitações e recomendação.

## Marco M8

PoC aceita pelos critérios acima e relatório entregue.

## Depois da PoC (se houver continuidade)

- Pipeline de atualização automática do corpus por projeto (monitorar pasta ou repositório Git de documentação).
- Upload de documentos e edição de visibilidade diretamente pela interface web (além do `manifest.yaml`).
- Integração com SSO corporativo (OIDC/SAML) mantendo a mesma camada de sessões e roles.
- Hospedagem em servidor com mais recursos (ou GPU) para um LLM local melhor, ou contrato pago com um provedor, com termos de dados adequados.
- Relatórios automatizados periódicos da dashboard de analytics (ex.: resumo semanal de lacunas de documentação por projeto).
- Possíveis extensões: busca em outros sistemas (tickets, wiki), geração de diagramas a partir de perguntas.

## Fim do plano

Voltar ao índice: `00-visao-geral.md`
