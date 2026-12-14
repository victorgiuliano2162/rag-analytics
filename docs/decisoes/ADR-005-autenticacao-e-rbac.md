# ADR-005: Sessões Server-Side `HttpOnly`, Senhas `bcrypt` e Segredos Fernet

## Contexto
A plataforma exige login simples e seguro em Python/FastAPI + Vue, 3 roles (`admin`, `suporte`, `cliente`), rotação da chave Gemini pela interface e credenciais de nuvem (S3/GCS) por projeto.

## Decisão
- **Sessão server-side no PostgreSQL:** token opaco (`secrets.token_urlsafe(32)`) enviado em cookie `HttpOnly` + `SameSite=Lax`, salvando apenas `sha256(token)` na tabela `sessions` (revogação instantânea e imunidade a roubo de token por XSS), combinado com verificação CSRF (`X-Requested-With: fetch`).
- **Senhas de usuários:** hash irreversível com **`bcrypt`** (`pwdlib[bcrypt]`, política de 10 a 72 bytes).
- **Chaves de API e credenciais de nuvem:** criptografia simétrica autenticada reversível com **Fernet** (`APP_SECRET_KEY` fora do banco), retornando na API apenas `key_hint` mascarado e registrando toda alteração em `audit_logs`.

## Consequências
- Revogação imediata ao desativar conta ou alterar role/projeto, zero exposição de segredos na UI/logs e *hot-reload* da chave Gemini sem reiniciar o servidor.
