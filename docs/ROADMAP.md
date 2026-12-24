# Roadmap Evolutivo — JobFinder

Este roadmap organiza a evolução incremental do JobFinder sem quebrar a Clean Architecture, os contratos de domínio ou os guardrails definidos em [`GUARDRAILS.md`](GUARDRAILS.md).

```mermaid
flowchart LR
    V08["v0.8 Fundação Clean Arch (Concluída)"] --> V09["v0.9 Cobertura & Qualidade de Dados"]
    V09 --> V10["v1.0 Operação & Busca Avançada"]
    V10 --> V11["v1.1 Contas, Alertas & E-mail"]
    V11 --> V12["v1.2 Ranking Explicável (Opcional)"]
```

## v0.8 — Fundação Clean Architecture (Concluída)

- Pacote em camadas `jobfinder/` (`domain`, `infra`, `accounts`, `ingestion`, `web`, `cli`).
- CLI unificada (`python -m jobfinder <subcomando>`), `pyproject.toml` e caminhos centralizados em `jobfinder/paths.py`.
- Modelos imutáveis (`domain/models.py`), contratos `typing.Protocol` (`domain/ports.py`), ações POST desacopladas (`web/public/actions.py`).
- Guardrails automatizados (`tools/check_guardrails.py`), CI multi-versão (`ci.yml`), ADRs e documentação de modelagem.

## v0.9 — Cobertura de Fontes e Qualidade de Dados

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **Novos adaptadores ATS públicos** (ex.: Teamtailor, Pinpoint, BambooHR, Workday quando houver endpoint público sem login) | `jobfinder/ingestion/ats/adapters.py`, `discovery.py` | `AtsAdapter`, `HttpClientPort` | Respeitar `robots.txt`, HTTPS, rate limit por host, sem contornar bloqueios | Cada adaptador com testes sintéticos (normal, vazio, 404/429/5xx) em `tests/test_ats.py` |
| **Novos diretórios setoriais** (ex.: entidades regionais de GO, logística, indústria, saúde) | `jobfinder/ingestion/directories.py`, `config/discovery_sources.json` | `HttpClientPort` | Nunca importar links arbitrários; exigir rótulo explícito de associado | Testes de parser com HTML real anonimizado e casos negativos em `tests/test_catalog_service.py` |
| **Deduplicação de empresas por aliases/domínio canônico** | `jobfinder/ingestion/discovery.py`, `catalog.py` | Migração aditiva + teste de migração | Não perder evidências históricas (`company_evidence`) | Mesmo empregador com domínios/aliases conhecidos consolida sem apagar evidência |
| **Refino contínuo da taxonomia PT/EN** | `jobfinder/domain/taxonomy.py` | Domínio puro | `domain-purity` + `module-size <= 400` | Casos positivos e negativos reais em `tests/test_taxonomy.py` |

## v1.0 — Operação, Observabilidade e Busca Avançada

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **ETag / Last-Modified e cache condicional no crawler** | `jobfinder/infra/http_client.py`, `ingestion/ats/` | `HttpClientPort` | Falhas/304 nunca encerram vagas | Redução mensurável de tráfego com testes de `304 Not Modified` |
| **SQLite FTS5 opcional para busca textual mais rápida** | `jobfinder/ingestion/ats/sync.py`, `web/public/queries.py` | Migração aditiva mantendo fallback `LIKE` | `web-readonly` intacto | Busca sem acento, ordenação e testes de SQLi preservados |
| **Métricas estruturadas no painel** (taxa de erro por ATS, duração do ciclo, cobertura por setor/UF) | `jobfinder/web/dashboard/queries.py`, `views.py` | Apenas leitura sobre `jobfinder.sqlite3` | `web-readonly`, CSP estrita | Endpoint `/api/metrics` retrocompatível e testes em `tests/test_dashboard.py` |
| **Filtros combinados por tag/tecnologia e exportação CSV/JSON** | `jobfinder/web/public/queries.py`, `pages.py` | `SearchFilters` | Escape contra formula injection no CSV | Testes de contrato em `tests/test_site.py` e `tests/test_public_ui.py` |

## v1.1 — Contas, Alertas e E-mail

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **Favoritos e buscas salvas** | `jobfinder/accounts/`, `web/public/actions.py`, `pages.py` | Migração aditiva em `users.sqlite3` | CSRF, privacidade entre usuários, exportação/exclusão LGPD | Cobertura completa em `tests/test_accounts.py` e `tests/test_site.py` |
| **Verificação e recuperação de senha por e-mail** (opcional quando SMTP ativo) | `jobfinder/accounts/`, `infra/mailer.py` | `MailerPort`, `ClockPort` | Tokens hashed, TTL curto, sem quebrar modo sem SMTP | Fallback por código de recuperação preservado quando SMTP desligado |
| **Alertas periódicos de novas vagas** | Novo comando `jobfinder alerts` em `jobfinder/cli/` + `jobfinder/accounts/` | `MailerPort`, `ClockPort` | Opt-in explícito, idempotência por vaga/usuário, descadastro simples | Testes com `MailerPort` falso verificando deduplicação e falhas SMTP |

## v1.2 — Ranking Explicável e Perfil do Candidato (Opcional)

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **Perfil privado local e matching determinístico por competências** | `jobfinder/domain/` (regras puras) + `jobfinder/cli/` | Novo `MatcherPort` em `domain/ports.py` | Nunca enviar dados pessoais para terceiros sem consentimento explícito | Score explicável com evidências literais do anúncio |
| **Ranqueamento opcional assistido por IA** | Novo adaptador em `jobfinder/infra/` atrás de `MatcherPort` | ADR obrigatória antes de adicionar | Conteúdo da web tratado como não confiável; IA nunca inventa status ou existência de vaga | Sistema 100% funcional com IA desligada |

## Checklist antes de avançar de fase

- [ ] Todos os itens da fase atual têm testes automatizados passando.
- [ ] `python tools/check_guardrails.py` passa sem exceções.
- [ ] Decisões estruturais registradas em `docs/adr/`.
- [ ] `CHANGELOG.md` e `docs/DOMAIN-MODEL.md` atualizados quando houver mudança de schema.
