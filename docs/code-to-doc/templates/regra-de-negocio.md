# [Nome da Regra de Negócio / Motor]

<!-- visibility: internal -->

- **Produto / Projeto:** `[slug]`
- **Domínio:** `[Ex.: Pontuação / Auditoria / Faturamento / Permissões]`
- **Última verificação no código:** `[YYYY-MM-DD]` (commit `[hash curto]`)

## Resumo objetivo

[Descrição direta da regra e quando ela é acionada.]

## Condições e fluxo de decisão

1. **Entrada:** [Quais dados/flags/estados entram na avaliação.]
2. **Condições exatas:**
   - Se `[condição A]` → `[resultado A]`
   - Se `[condição B]` → `[resultado B]`
   - Caso contrário → `[comportamento padrão]`
3. **Fórmulas / Constantes / Limites:**
   - `NOME_CONSTANTE = valor` — [significado e impacto].

## Efeitos colaterais

- **Banco de dados:** [Quais tabelas/colunas são criadas ou atualizadas.]
- **Jobs / Filas / Notificações:** [O que é enfileirado ou disparado.]
- **Auditoria / Logs:** [O que fica registrado.]

## Edge cases e limitações conhecidas

- [Comportamentos de borda verificados no código, valores nulos, concorrência, fallbacks.]

## Rastreabilidade no código

- `caminho/arquivo` — `Classe#metodo` (linhas X–Y)
