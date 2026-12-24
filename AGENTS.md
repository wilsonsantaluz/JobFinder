# AGENTS.md — Contrato Arquitetural do JobFinder

Este documento define as regras inegociáveis para engenheiros e agentes de IA que evoluem o **JobFinder**. Leia-o antes de alterar código.

## Arquitetura obrigatória (Clean Architecture)

```text
cli  →  api / ingestion / accounts / infra / domain
api  →  accounts / ingestion (leitura) / infra / domain
ingestion → infra / domain
accounts  → infra / domain
infra     → domain
domain    → stdlib pura (sem I/O, rede ou BD)
```

Front-end separado em `web/` (React 19 + TypeScript + Vite + MUI), compilado para `web/dist/` e servido pela camada `jobfinder/api/` (sem Node.js em produção).

- **Core 100% stdlib:** `domain/`, `infra/`, `accounts/` e `ingestion/` **nunca** importam dependências externas (`fastapi`, `pydantic`, `uvicorn` são permitidos exclusivamente em `jobfinder/api/` e `jobfinder/cli/`).
- **Zero SQL de escrita em `jobfinder/api/`**: somente `jobfinder/ingestion/` grava em `jobfinder.sqlite3`; somente `jobfinder/accounts/` grava em `users.sqlite3`.
- **Nunca** adicione scripts `.py`, `.css` ou `.json` soltos na raiz.
- **Sempre** resolva caminhos de assets, configs e `web/dist` via `jobfinder/paths.py`.

## Clean Code e SOLID

- **SRP**: módulos com máx. `400` linhas e funções/métodos com máx. `80` linhas.
- **OCP**: novos ATS entram em `jobfinder/ingestion/ats/adapters.py` (`ADAPTERS`); novos endpoints entram em routers dedicados em `jobfinder/api/`.
- **LSP / ISP / DIP**: respeite os contratos de `jobfinder/domain/ports.py` e injete dependências (clientes HTTP, relógios, limitadores, verificador Turnstile).
- Sem `from x import *`, sem `except:` nu, sem `eval()`/`exec()`.

## Invariantes de segurança

- **Conservadorismo**: falhas de rede, 5xx, 429 ou JSON inválido **nunca** encerram vagas. Listagem vazia exige 3 leituras consecutivas.
- **SSRF**: HTTPS porta 443, DNS público validado, sem redirect entre domínios, `robots.txt` em HTML e rate limit por host.
- **Auth & API**: cookies `HttpOnly`/`Secure`/`SameSite=Lax`, CSRF via `X-CSRF-Token`, validação de `Origin` (sem confiar em `X-Forwarded-Host`), `default-src 'none'` em JSON/API.
- **Segredos**: nunca commitar `*.sqlite3*`, `turnstile.json`, `smtp.json`, credenciais Cloudflare, `.venv/` ou `node_modules/`.

## Validação obrigatória antes de concluir

```bash
python tools/check_guardrails.py
python -m unittest discover -s tests -v
cd web && npm run typecheck && npm run build
```

Consulte: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/DOMAIN-MODEL.md`](docs/DOMAIN-MODEL.md), [`docs/GUARDRAILS.md`](docs/GUARDRAILS.md), [`docs/ROADMAP.md`](docs/ROADMAP.md) e [`docs/adr/0005-fastapi-and-react-mui-frontend.md`](docs/adr/0005-fastapi-and-react-mui-frontend.md).
