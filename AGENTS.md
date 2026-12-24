# AGENTS.md — Contrato Arquitetural do JobFinder

Este documento define as regras inegociáveis para engenheiros e agentes de IA que evoluem o **JobFinder**. Leia-o antes de alterar código.

## Missão do repositório

O JobFinder descobre empresas reais, localiza seus canais oficiais de contratação (páginas de carreira e ATS) e exibe vagas de tecnologia com evidência de verificação — **sem dependências externas de runtime** (apenas biblioteca padrão Python 3.11+).

## Arquitetura obrigatória (Clean Architecture)

```text
cli  →  web / ingestion / accounts / infra / domain
web  →  accounts / ingestion (leitura) / infra / domain
ingestion → infra / domain
accounts  → infra / domain
infra     → domain
domain    → stdlib pura (sem I/O, rede ou BD)
```

- **Nunca** crie dependências inversas nem ciclos entre módulos.
- **Nunca** adicione scripts `.py`, `.css` ou `.json` soltos na raiz.
- **Nunca** adicione bibliotecas de terceiros em runtime (`pyproject.toml` deve manter `dependencies = []`).
- **Nunca** escreva SQL de modificação (`INSERT`/`UPDATE`/`DELETE`/`ALTER`/`CREATE`/`DROP`) em `jobfinder/web/`.
- **Sempre** resolva caminhos de assets, CSS e configs padrão via `jobfinder/paths.py`.

## Princípios Clean Code e SOLID

- **SRP**: módulos com responsabilidade única (máx. `400` linhas) e funções/métodos curtos (máx. `80` linhas).
- **OCP**: novos ATS entram como função `fetch_<nome>` em `jobfinder/ingestion/ats/adapters.py` registrada em `ADAPTERS`; novas ações POST entram em `jobfinder/web/public/actions.py`.
- **LSP**: qualquer implementação de `HttpClientPort`, `RateLimiterPort`, `AtsAdapter`, `TurnstileVerifierPort` ou `MailerPort` deve respeitar integralmente o contrato de `jobfinder/domain/ports.py`.
- **ISP**: não engorde protocols existentes; crie ports pequenos por caso de uso.
- **DIP**: injete dependências (clientes HTTP, relógios, limitadores, verificador Turnstile, remetente SMTP) em vez de instanciá-los diretamente dentro de lógica de negócio ou handlers.
- Sem `from x import *`, sem `except:` nu, sem `eval()`/`exec()`.

## Invariantes de segurança e coleta

- **Escrita isolada**: somente `jobfinder/ingestion/` grava em `jobfinder.sqlite3`; somente `jobfinder/accounts/` grava em `users.sqlite3`.
- **Conservadorismo**: falhas de rede, 5xx, 429 ou JSON inválido **nunca** encerram vagas. Listagem vazia exige 3 leituras consecutivas.
- **SSRF e cortesia**: HTTPS obrigatório na porta 443, DNS público validado, sem redirecionamento entre domínios, respeito a `robots.txt` em HTML e rate limit por host.
- **Web pública**: saída 100% escapada, CSP estrita (`default-src 'none'`), CSRF em todo POST, cookies `HttpOnly`/`Secure`/`SameSite=Lax`, sem JavaScript próprio na busca.
- **Segredos**: nunca commitar `*.sqlite3*`, `turnstile.json`, `smtp.json`, credenciais Cloudflare ou chaves privadas.

## Receitas rápidas para evoluções comuns

### Novo adaptador ATS
1. Adicionar `fetch_<nome>(client, board)` em `jobfinder/ingestion/ats/adapters.py` e registrar em `ADAPTERS` (e `PROBE_ORDER` se sondável).
2. Adicionar detecção de URL em `adapter_for` (`jobfinder/ingestion/discovery.py`) se aplicável.
3. Escrever testes unitários com payload sintético em `tests/test_ats.py`.

### Nova regra de taxonomia
1. Atualizar `jobfinder/domain/taxonomy.py` (sem I/O/rede).
2. Adicionar casos positivos **e** negativos em `tests/test_taxonomy.py`.

### Nova rota ou ação POST no site público
1. Consulta de leitura em `jobfinder/web/public/queries.py`.
2. Renderização HTML escapada em `jobfinder/web/public/pages.py` (usando primitivos de `ui.py`).
3. Ação POST coesa em `jobfinder/web/public/actions.py` com CSRF e validação de entrada.
4. Testes HTTP em `tests/test_site.py` ou `tests/test_public_extras.py`.

### Nova mudança estrutural
- Abra uma ADR em `docs/adr/` usando `docs/adr/0000-template.md`.

## Validação obrigatória antes de concluir

```bash
python tools/check_guardrails.py
python -m unittest discover -s tests -v
```

Consulte também: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/DOMAIN-MODEL.md`](docs/DOMAIN-MODEL.md), [`docs/GUARDRAILS.md`](docs/GUARDRAILS.md) e [`docs/ROADMAP.md`](docs/ROADMAP.md).
