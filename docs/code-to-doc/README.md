# Kit Reutilizável: Code-to-Doc (Rastreamento Vertical) + Camadas de Visibilidade

Este kit define o padrão da empresa para transformar **conhecimento profundo do código-fonte** em documentação factual otimizada para o **RAG Analytics**, funcionando em **qualquer stack** (Ruby/Rails, Python, Node/TypeScript, PHP, Java, etc.).

## Por que este padrão existe?

Manuais de usuário e documentações arquiteturais (Diataxis/README) explicam *conceitos* e *fluxos macro*, mas abstraem detalhes que só o código responde — como o que uma checkbox, botão ou dropdown faz por baixo dos panos (validação, campo no banco, prompt enviado para IA, job disparado, tela onde o dado aparece).

Em vez de indexar código-fonte cru ou abrir um agente no repositório a cada pergunta:
1. **Investigação vertical offline (uma vez):** um agente percorre o código-fonte de ponta a ponta (UI → Controller/API → Model/DB → Service/Prompt/Job → Helpers/Relatórios) e escreve uma **Ficha Técnica Factual** em Markdown.
2. **Camadas de visibilidade automáticas:** a ficha vai para `md/specs/` e recebe `visibility: internal` automaticamente via `internal_path_patterns` no `manifest.yaml`.
   - **`cliente`:** enxerga apenas `public` (manuais e guias de uso).
   - **`suporte` e `admin`:** enxergam `public` + `internal` (fichas técnicas verticais, regras finas, integrações e rastreamento de código).

---

## 1. Estrutura padrão de pastas por produto (`corpus/<slug>/`)

```text
corpus/<slug>/
├── manifest.yaml
├── md/
│   ├── manual-usuario/              # visibility: public (clientes, suporte e admin)
│   └── specs/                       # visibility: internal (automático via manifest.yaml)
│       ├── telas-e-controles/       # Botões, checkboxes, dropdowns, abas e efeitos na UI/backend
│       ├── regras-de-negocio/       # Cálculos, validações, estados, flags e edge cases
│       ├── integracoes/             # Parceiros, webhooks, payloads, retries, timeouts
│       └── extracoes-e-relatorios/  # Exportações, queries, filtros, colunas calculadas
└── mermaid/                         # Fluxos visuais (public ou internal conforme o arquivo)
```

### Exemplo padrão de `manifest.yaml`

```yaml
project:
  slug: meu-produto
  name: "Meu Produto"
  description: "Documentação funcional e fichas técnicas verticais"
  default_visibility: public
  internal_path_patterns:
    - "^md/specs/"
    - "^md/audit/"
    - "^md/context/"
    - "^md/diataxis/reference/"
    - "^md/docs/"
  internal_heading_patterns:
    - "(?i)detalhes t[eé]cnicos"
    - "(?i)por baixo dos panos"
    - "(?i)rastreabilidade no c[óo]digo"
    - "(?i)tabelas? do banco"
    - "(?i)jobs?\\b"
```

> **Regra de precedência:** se um documento estiver listado explicitamente em `documents:` com `visibility: public` ou `visibility: internal`, o valor explícito prevalece sobre `internal_path_patterns`. Dentro de um `.md` público, você também pode marcar blocos pontuais com `<!-- visibility: internal -->` e `<!-- visibility: public -->`.

---

## 2. Templates disponíveis

Use o template adequado em `docs/code-to-doc/templates/`:

| Template | Quando usar |
| --- | --- |
| [tela-e-controles.md](templates/tela-e-controles.md) | Mapear telas, formulários, botões, checkboxes, dropdowns e o que ativar/desativar cada controle dispara na UI e no backend |
| [regra-de-negocio.md](templates/regra-de-negocio.md) | Regras finas, fórmulas de cálculo, máquinas de estado, flags e edge cases |
| [integracao-parceiro.md](templates/integracao-parceiro.md) | Integrações com parceiros externos, autenticação, payloads, mapeamento de campos, retries e tratamento de erro |
| [extracao-relatorio.md](templates/extracao-relatorio.md) | Extrações de dados, exportações (CSV/XLSX/PDF), filtros, consultas e permissões |

---

## 3. Prompt Mestre Reutilizável (para gerar fichas em qualquer repositório)

Abra o Antigravity (ou seu agente de código) dentro do repositório do produto e use o prompt abaixo, substituindo os colchetes `[...]`:

```markdown
Quero gerar uma Ficha Técnica Vertical (Code-to-Doc) para alimentar o RAG Analytics.

- **Alvo:** [Ex.: Tela de construção de perguntas / Checkbox "Requer justificativa" / Integração com Ligo CRM]
- **Template:** siga exatamente a estrutura de `docs/code-to-doc/templates/[tela-e-controles.md | regra-de-negocio.md | integracao-parceiro.md | extracao-relatorio.md]`.
- **Regras obrigatórias de investigação:**
  1. Comece pelo rótulo exato visível na interface (i18n/views/componentes) ou pelo endpoint/job de entrada.
  2. Rastreie o fluxo completo ponta a ponta no código:
     UI / JS (o que habilita, desabilita ou oculta) → Controller / API → Model / Validações / Schema do banco → Services / Prompts de IA / Jobs assíncronos → Helpers / Telas / Relatórios onde o dado é consumido.
  3. **Não resuma nem abstraia regras:** documente valores padrão (`default`), condições `if/else`, limites numéricos, formatos aceitos, textos exatos de prompts/mensagens e comportamentos quando a opção está LIGADA vs. DESLIGADA.
  4. Sempre inclua os **nomes literais** (rótulo em português na tela + nome do campo/coluna/função no código) para maximizar a busca híbrida (vetorial + FTS).
  5. Cite os arquivos e símbolos reais do repositório em uma seção final `## Rastreabilidade no código`.
  6. Não invente nada que não tenha sido verificado no código. Se algo não existir (ex.: não há validação obrigatória), declare explicitamente: "Não existe validação X no código atual".
- **Destino:** salve o arquivo em `corpus/<slug>/md/specs/<categoria>/<nome-do-arquivo>.md`.
```

---

## 4. Ciclo contínuo (fechando o loop com o Analytics)

1. Acompanhe no **Dashboard de Analytics** as perguntas com abstenção ou feedback negativo.
2. Para cada lacuna recorrente (ex.: *"o que o botão X faz?"*, *"como a flag Y afeta o prompt?"*), gere ou atualize a ficha correspondente em `corpus/<slug>/md/specs/`.
3. Rode a reindexação incremental:
   ```bash
   uv run rag inventory --project <slug>
   uv run rag ingest --project <slug>
   ```
4. Adicione a pergunta real na suíte de avaliação (`eval/`) e valide com `uv run rag eval retrieval --project <slug>`.
