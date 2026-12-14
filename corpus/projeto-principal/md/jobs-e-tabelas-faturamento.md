# Jobs e Tabelas de Faturamento

## 1. Rotinas Agendadas (Jobs)

- **`sync_billing_status`** (a cada 15 minutos): consulta webhooks pendentes do gateway de pagamentos e atualiza o status das faturas na tabela `billing_invoices`.
- **`issue_nfe_batch`** (a cada 5 minutos): lê pedidos com `status = 'PAID'` na tabela `sales_orders` e transmite o XML para a SEFAZ, gravando a chave de acesso em `fiscal_documents`.

## 2. Estrutura de Tabelas Principais

| Tabela | Chave Primária | Responsabilidade |
|---|---|---|
| `billing_invoices` | `invoice_id` | Faturas, vencimentos, linha digitável e conciliação bancária |
| `sales_orders` | `order_id` | Cabeçalho de pedidos e status operacional |
| `fiscal_documents` | `nfe_id` | Notas fiscais eletrônicas emitidas e protocolo SEFAZ |
