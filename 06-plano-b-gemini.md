# Etapa 06: Geração com Gemini (provedor principal — free tier)

**Objetivo:** implementar o provedor principal de geração usando o free tier da Gemini API, com controle de taxa, retentativas, cache de avaliação, suporte a **rotação dinâmica de chave pela interface administrativa** (etapa 06b) e avaliação de qualidade nos perfis `cliente` e `suporte` (portões G2 e G3).

**Duração estimada:** 1 a 2 sessões.

## Contexto importante

- **Por que Gemini free tier como padrão:** elimina a latência elevada (20–40s+) e as limitações de qualidade de LLMs pequenos rodando em CPU, mantendo custo zero. Como os embeddings (`bge-m3`) rodam localmente e a abstenção rápida (*short-circuit*) filtra perguntas fora do escopo antes do LLM, 100% da cota do free tier é preservada para respostas úteis.
- A assinatura **Google AI Pro não vira chave de API.** Os benefícios dela valem na interface web do AI Studio; o uso por chave de API é gerenciado à parte.
- O **free tier da API** é suficiente para a PoC e uso inicial controlado: gera-se uma chave no AI Studio e, enquanto **nenhuma conta de faturamento estiver vinculada ao projeto**, o uso permanece gratuito, com limites de taxa rígidos.
- Limites, nomes de modelo e termos mudam com frequência. **Consulte sempre** a página de limites de taxa e a de termos no AI Studio/documentação da Gemini API na hora de configurar.
- Os trechos recuperados (e a pergunta) saem da sua máquina em cada chamada. Revise os termos sobre uso de dados no free tier e garanta que o corpus não contenha credenciais ou dados pessoais reais.

## Passos

### 1. Chave e configuração

- [ ] Gerar a chave no AI Studio (“Get API key”), em um projeto **sem faturamento vinculado**.
- [ ] Guardar inicialmente em `.env` como `GEMINI_API_KEY` (nunca no git; conferir o `.gitignore`). Na etapa 06b, essa chave passará a ser gerenciada e rotacionável via banco (criptografada com Fernet) pela interface de `admin`, mantendo `.env` como fallback para a CLI.
- [ ] Definir `LLM_PROVIDER=gemini` como padrão no `.env`.
- [ ] Anotar, na página de limites, os valores do modelo escolhido: requisições por minuto (RPM), por dia (RPD) e tokens por minuto (TPM). Eles alimentam o limitador do passo 4.

### 2. Escolha do modelo

- [ ] Na lista de modelos disponíveis no free tier, escolher o mais rápido e equilibrado em português (ex.: linha Flash / Flash-Lite vigente no AI Studio).
- [ ] Configurar em `GEMINI_MODEL` (não deixar fixo no código).
- [ ] Se o modelo tiver “raciocínio” (*thinking*) embutido, desativar ou limitar o orçamento de raciocínio na configuração da chamada, pois ele consome cota e aumenta a latência em perguntas diretas de documentação.

### 3. Provedor Gemini (`llm/gemini.py`) preparado para rotação de chave

- [ ] `uv add google-genai`.
- [ ] Projetar `GeminiLLM` com recarregamento atômico (`reload(api_key, model)`), permitindo trocar a chave em tempo de execução sem reiniciar a API (usado na etapa 06b/07):

```python
from collections.abc import AsyncIterator
import asyncio

from google import genai
from google.genai import types


class GeminiLLM:
    name = "gemini"

    def __init__(self, api_key: str, model: str) -> None:
        self._lock = asyncio.Lock()
        self._client = genai.Client(api_key=api_key)
        self.model = model

    async def reload(self, api_key: str, model: str | None = None) -> None:
        """Substitui o cliente em memória após rotação de chave pela interface."""
        async with self._lock:
            self._client = genai.Client(api_key=api_key)
            if model:
                self.model = model

    async def generate(self, system: str, user: str) -> AsyncIterator[str]:
        client = self._client
        model = self.model
        stream = await client.aio.models.generate_content_stream(
            model=model,
            contents=user,
            config=types.GenerateContentConfig(system_instruction=system, temperature=0.2),
        )
        async for chunk in stream:
            if chunk.text:
                yield chunk.text
```

- [ ] Adicionar método utilitário `validate_api_key(api_key: str, model: str) -> bool` (chamada mínima de teste com timeout curto) para que o `admin` valide a nova chave antes de ativá-la na rotação.
- [ ] Preencher `GenMetrics` (TTFT e total pelo cronômetro externo; tokens pelos metadados de uso, quando disponíveis).
- [ ] Tratar **resposta vazia ou bloqueada** (filtros de segurança, fim de geração anormal) e **chave inválida/expirada** (`401`/`403` → código de erro `llm_auth_failed`): devolver erro claro em vez de string vazia.

### 4. Limites e novas tentativas

- [ ] Limitador local: semáforo de concorrência e intervalo mínimo entre chamadas derivado do RPM do modelo escolhido.
- [ ] Novas tentativas com espera exponencial e *jitter* para erros 429 e 5xx (máximo de ~4 tentativas), respeitando o tempo de espera sugerido pela API quando houver.
- [ ] Cota diária esgotada: mensagem específica (“cota diária do Gemini esgotada”), sem insistir em novas tentativas (e sinalizando ao `admin` caso precise rotacionar chave/projeto ou aguardar renovação).
- [ ] Registrar o nº de requisições por dia (também visível na dashboard da etapa 08b), para não ser surpreendido.

### 5. Cache de respostas (economiza cota na avaliação)

- [ ] Tabela `answer_cache(key text primary key, project_id integer, prompt_profile text, provider text, model text, answer text, created_at timestamptz)`, com `key = sha256(modelo + prompt_profile + system + user)`.
- [ ] Ativado por flag (`--cache`) nos comandos de avaliação, desativado no uso normal.

### 6. Seleção de provedor e *fallback* opcional

- [ ] `LLM_PROVIDER=gemini | auto | ollama`.
- [ ] **Modo padrão (`gemini`):** usa diretamente o Gemini; se houver cota esgotada, devolve erro tratado `llm_rate_limited`.
- [ ] **Modo `auto` (opcional, se o fallback Ollama da etapa 05 foi configurado):** tenta o Gemini primeiro; se houver 429/cota esgotada ou falta de internet, cai para o Ollama local **antes do primeiro token** enviado ao usuário. Depois que o stream começou, não troque de provedor no meio da resposta.
- [ ] O provedor realmente usado (`gemini`, `ollama` ou `short_circuit`) aparece nas métricas da resposta (etapa 07) e nos logs de analytics (etapa 08b).

### 7. Privacidade (lista rápida)

- [ ] Ler os termos de uso de dados do free tier.
- [ ] Revisar se o corpus contém dados que não devem sair da máquina (senhas de exemplo, chaves, dados pessoais reais), especialmente nos documentos/seções `internal`. Se houver, remova do corpus ou adicione um filtro simples antes do envio (regex para e-mails, CPFs, tokens).
- [ ] Manter `GEMINI_API_KEY` (e qualquer chave rotacionada) estritamente fora de logs, stack traces e respostas da API.

### 8. Avaliação de qualidade nos perfis `cliente` e `suporte` (portões G2 e G3)

- [ ] Rodar `rag eval answers --project <slug> --provider gemini --cache` no conjunto de avaliação (respeitando o campo `profile` de cada pergunta).
- [ ] Avaliar manualmente com a **rubrica da etapa 04 (seção D)**, verificando especialmente:
  - **Fundamentada** (o Gemini não pode usar conhecimento genérico fora dos trechos);
  - **Adequação ao perfil** (`cliente` recebendo passos claros de menus/fluxos sem jargão técnico; `suporte` recebendo jobs, tabelas e endpoints);
  - **Abstenção** (incluindo quantas perguntas `sem_resposta` foram resolvidas via *short-circuit* sem gastar cota!).
- [ ] Preencher tabela de resultados:

| Critério | Gemini (modelo X) | *(Opcional)* Fallback local |
|---|---|---|
| Aprovação geral (%) | | |
| Aprovação perfil `cliente` (%) | | |
| Aprovação perfil `suporte` (%) | | |
| Abstenção correta (%) | | |
| Abstenções via *short-circuit* (cota poupada) | | |
| TTFT (mediana) | | |
| Tempo total (mediana) | | |
| Falhas (429, bloqueios) | | |

### 9. Testes

- [ ] Cliente falso que devolve 429 N vezes e depois sucesso: valida as novas tentativas.
- [ ] Gemini com cota esgotada em modo `auto`: cai para o Ollama antes do primeiro token (se habilitado).
- [ ] Resposta bloqueada e erro `401`/`403` viram erros tratados (`llm_blocked`, `llm_auth_failed`).
- [ ] `reload()` troca a chave/modelo em memória sem afetar chamadas futuras e sem vazar a chave em logs.

## Portões G2 e G3

- **G2:** o modelo Gemini escolhido atingiu as metas da rubrica (≥ 80% aprovação geral, ≥ 85% abstenção correta e adequação nos perfis `cliente` e `suporte`)? Se não, ajustar prompt/orçamento ou testar outro modelo do free tier.
- **G3:** confirmar `LLM_PROVIDER=gemini` (ou `auto` com fallback Ollama) e registrar em `docs/decisoes/ADR-004-provedor-padrao.md`.

## Entregáveis

- `llm/gemini.py` (com suporte a `reload` e validação de chave), limitador, novas tentativas, cache de avaliação, modos `LLM_PROVIDER`.
- Relatório de avaliação de respostas nos perfis `cliente` e `suporte`.
- ADR-004.

## Marco M5

- `rag ask --project <slug> --profile cliente ...` e `--profile suporte ...` respondem ponta a ponta via Gemini com fontes, citações e comportamento distinto por perfil.
- Recarregamento de chave em memória comprovado por testes.
- Avaliação registrada (G2) e configuração padrão definida (G3).

## Armadilhas

- **Limites e modelos mudam.** Revalide a página de limites antes de liberar o sistema para usuários.
- **A cota costuma valer por projeto no Google Cloud, não por chave.** Criar várias chaves no mesmo projeto não aumenta o limite; para trocar de cota ao rotacionar, a nova chave precisa ser de outro projeto.
- **Vincular faturamento por engano** tira o projeto do free tier. Confira o painel de uso do AI Studio.
- **Avaliação completa estoura a cota diária:** use `--cache` e rode o conjunto em partes.
- **Resposta “boa demais” vinda do Gemini:** modelos maiores tendem a completar informações usando conhecimento próprio. Verifique rigorosamente o critério *Fundamentada* e reforce a regra 1 do prompt se necessário.

## Próxima etapa

`06b-autenticacao-roles-e-gestao.md`
