#!/usr/bin/env bash
set -euo pipefail

echo "==> [1/5] Subindo PostgreSQL (pgvector) e Ollama..."
docker compose up -d db ollama

echo "==> [2/5] Garantindo modelo de embeddings bge-m3 no Ollama..."
docker compose exec -T ollama ollama pull bge-m3

echo "==> [3/5] Aplicando migrações SQL..."
uv run rag db migrate

echo "==> [4/5] Executando verificação de saúde (rag doctor)..."
uv run rag doctor

echo "==> [5/5] Indexando e avaliando corpus inicial (projeto-principal)..."
uv run rag ingest --project projeto-principal
uv run rag eval retrieval --project projeto-principal

echo ""
echo "Ambiente pronto! Crie seu primeiro admin com:"
echo "  uv run rag users create-admin --email admin@empresa.com --name 'Administrador'"
