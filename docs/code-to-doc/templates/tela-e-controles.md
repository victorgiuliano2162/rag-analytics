# [Nome da Tela / Funcionalidade] — Controles e Comportamento Técnico

<!-- visibility: internal -->

- **Produto / Projeto:** `[slug]`
- **Tela / Rota de acesso:** `[Caminho no menu / URL / Controller#action]`
- **Perfis com acesso:** `[Quem pode ver/editar esta tela]`
- **Última verificação no código:** `[YYYY-MM-DD]` (commit `[hash curto]`)

## Resumo objetivo

[2 a 3 frases descrevendo o propósito da tela/formulário e quais modelos/entidades principais ela altera.]

## Mapa de controles da interface (botões, checkboxes, dropdowns e campos)

| Rótulo na tela (UI) | Tipo | Campo / Parâmetro no código | Padrão (`default`) | Onde aparece / Condição de exibição | Efeito imediato na UI (JS) |
| --- | --- | --- | --- | --- | --- |
| `[Ex.: Requer justificativa]` | `checkbox` | `[requires_justification]` | `false` | `[Quais tipos/perfis veem]` | `[Ex.: Exibe/oculta campo X ou nenhum]` |

---

## Detalhamento por controle / funcionalidade

### [Rótulo exato na UI] (`nome_do_campo_no_codigo`)

- **O que faz quando ATIVADO (`true` / selecionado):**
  - [Descrever exatamente o efeito na UI, no banco, em serviços, prompts ou jobs.]
- **O que faz quando DESATIVADO (`false` / desmarcado):**
  - [Descrever o comportamento padrão e se oculta/ignora dados já salvos.]
- **Persistência e modelo de dados:**
  - Tabela/coluna, tipo, `null`, `default`, índices ou migrations relevantes.
- **Regras de negócio, validações e edge cases:**
  - [Listar condições `if/else`, limites, exceções e o que **não** é validado.]
- **Impacto em IA / Prompts / Jobs / Integrações (se aplicável):**
  - [Explicar exatamente se altera prompt, schema JSON, payload ou fila.]
- **Onde o resultado é exibido ou consumido:**
  - [Telas de visualização, listagens, filtros, exportações, e-mails, API.]

---

## Rastreabilidade no código

- **Views / Frontend:** `caminho/arquivo.erb` (linhas X–Y)
- **Controller / Rotas:** `caminho/controller.rb` (método `foo`)
- **Model / Schema:** `caminho/model.rb`, `db/migrate/...`
- **Services / Prompts / Jobs:** `caminho/service.rb` (método `bar`)
- **Helpers / Exibição:** `caminho/helper.rb` (método `baz`)
