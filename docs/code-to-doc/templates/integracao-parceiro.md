# Integração: [Nome do Parceiro / Sistema Externo]

<!-- visibility: internal -->

- **Produto / Projeto:** `[slug]`
- **Direção:** `[Entrada (webhook/API) | Saída (HTTP client) | Bidirecional]`
- **Autenticação:** `[Bearer / API Key / OAuth / Basic — onde fica configurada]`
- **Última verificação no código:** `[YYYY-MM-DD]` (commit `[hash curto]`)

## Visão geral do fluxo

[Quando a integração é disparada (botão, cron, webhook, callback) e qual o objetivo.]

## Endpoints e payloads

### `[MÉTODO] [URL / Path]`
- **Disparado por:** `[Controller / Job / Cron]`
- **Parâmetros / Headers obrigatórios:** `[...]`
- **Mapeamento de campos (Origem → Destino):**

| Campo no Parceiro | Campo / Tabela interna | Transformação / Regra | Obrigatório? |
| --- | --- | --- | --- |
| `external_id` | `tabela.coluna` | `[ex.: strip/lowercase]` | Sim |

## Resiliência, erros e reprocessamento

- **Timeouts:** `[connect / read timeout]`
- **Retries / Backoff:** `[quantas tentativas, em qual fila/job]`
- **Tratamento por status HTTP / erro:** `[4xx, 5xx, rate limit, payload inválido]`
- **Idempotência / Deduplicação:** `[chave única usada para evitar duplicidade]`

## Configurações e variáveis de ambiente

| Chave / Setting | Onde configurar (`.env` / UI Admin) | Padrão | Efeito |
| --- | --- | --- | --- |
| `VAR_EXEMPLO` | `.env` | — | `[...]` |

## Rastreabilidade no código

- **Client / Service:** `caminho/client`
- **Webhook / Controller:** `caminho/controller`
- **Jobs / Cron:** `caminho/job`
