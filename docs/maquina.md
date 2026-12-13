# Especificações da máquina de referência

Registrado em **13/12/2026** (Etapa 01).

| Item | Valor |
|---|---|
| **Sistema operacional** | CachyOS Linux (`7.3.7-2-cachyos`, `x86_64`) |
| **Processador** | 11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz |
| **Núcleos / Threads** | 4 núcleos físicos / 8 threads |
| **RAM total** | 23 GiB (+ 23 GiB Swap) |
| **Python / uv** | Python 3.14.10 / `uv` 0.13.9 |
| **Node / npm** | Node.js v22.23.2 / npm 10.9.8 |
| **Docker / Compose** | Docker 29.10.1 / Docker Compose v5.8.1 |
| **Ollama** | Contêiner local `ollama/ollama:latest` em `127.0.0.1:11434` (embeddings `bge-m3`) |
| **Conversor `.docx`** | `pandoc` (via `pandoc` do sistema ou binário embutido `pypandoc-binary`) |
