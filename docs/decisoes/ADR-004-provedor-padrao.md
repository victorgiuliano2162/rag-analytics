# ADR-004: Gemini Free Tier como Provedor Padrão de Geração

## Contexto
A máquina de referência opera apenas em CPU (Intel Core i5-1135G7, 4C/8T, 23 GiB RAM), onde LLMs locais têm latência elevada para uso interativo, enquanto embeddings `bge-m3` rodam em poucos segundos.

## Decisão
- Adotar **Gemini (free tier)** como provedor padrão (`LLM_PROVIDER=gemini`), mantendo **embeddings locais (`bge-m3` via Ollama)** e abstenção rápida (*short-circuit*) para preservar 100% da cota da API para respostas úteis.
- Manter provedor `OllamaLLM` (`num_ctx=4096`) disponível opcionalmente via `LLM_PROVIDER=auto` ou `ollama` para contingência offline.

## Consequências
- Latência baixa em streaming SSE com custo zero, sem sacrificar privacidade/cota na etapa de indexação.
