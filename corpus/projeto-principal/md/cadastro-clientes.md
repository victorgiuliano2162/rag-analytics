# Cadastro e Gestão de Clientes

## 1. Novo Cadastro de Cliente

Para cadastrar um novo cliente na aplicação, navegue pelo caminho **Menu Principal > Cadastros > Clientes > Novo Cliente**.

Preencha os campos obrigatórios abaixo antes de clicar em **Salvar**:

| Campo | Obrigatório | Regra de preenchimento |
|---|---|---|
| Nome / Razão Social | Sim | Mínimo de 3 caracteres |
| CPF / CNPJ | Sim | Validação automática de dígitos verificadores e unicidade |
| E-mail Financeiro | Sim | Receberá boletos e notas fiscais automaticamente |
| Telefone | Não | Formato com DDD `(XX) XXXXX-XXXX` |

## 2. Bloqueio e Inativação

Para suspender temporariamente novos pedidos de um cliente inadimplente, acesse **Menu Principal > Cadastros > Clientes > Pesquisar**, abra a ficha do cliente, vá até a aba **Situação Financeira** e altere o campo **Status** para **Bloqueado**.

## 3. Detalhes Técnicos e Tabelas do Banco

Os dados cadastrais são persistidos na tabela `crm_customers` (chave primária `customer_id`) e auditados na tabela `crm_customer_events`. A sincronização noturna com o módulo contábil é executada pelo job `sync_customers_erp_nightly` às 02:00 UTC.
