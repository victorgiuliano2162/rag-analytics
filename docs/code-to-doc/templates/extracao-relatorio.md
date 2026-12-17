# Extração / Relatório: [Nome da Consulta ou Exportação]

<!-- visibility: internal -->

- **Produto / Projeto:** `[slug]`
- **Formatos suportados:** `[Tela / CSV / XLSX / PDF / JSON]`
- **Permissão necessária:** `[Role / permissão exata]`
- **Última verificação no código:** `[YYYY-MM-DD]` (commit `[hash curto]`)

## Como é acionado

- **Tela / Botão:** `[Rótulo do botão/link e rota]`
- **Execução:** `[Síncrona na requisição | Assíncrona via job + e-mail/download]`

## Filtros disponíveis e comportamento

| Filtro na UI | Parâmetro | Padrão | Regra SQL / Escopo aplicado |
| --- | --- | --- | --- |
| `[Ex.: Período]` | `date_range` | `[Últimos 30 dias]` | `[WHERE created_at ...]` |

## Colunas extraídas e cálculos

| Coluna no relatório | Origem (tabela.coluna / helper) | Regra de formatação / cálculo |
| --- | --- | --- |
| `[Ex.: Justificativa]` | `custom_values.justification` | `[Só exibe se requires_justification?]` |

## Limites, escopo de visibilidade e performance

- **Isolamento de dados:** [Como filtra por projeto/equipe/hierarquia.]
- **Limites:** [Máximo de linhas, paginação, timeout.]

## Rastreabilidade no código

- **Query / Model:** `caminho/query`
- **Helper / Exporter:** `caminho/helper`
- **Controller / View:** `caminho/controller`
