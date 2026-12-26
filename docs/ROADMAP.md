# Roadmap Evolutivo — JobFinder

Este roadmap organiza a evolução incremental do JobFinder sem quebrar a Clean Architecture, os contratos de domínio ou os guardrails definidos em [`GUARDRAILS.md`](GUARDRAILS.md). As versões seguem o [`CHANGELOG.md`](../CHANGELOG.md).

```mermaid
flowchart LR
    V08["v0.8 Fundação Clean Arch (Concluída)"] --> V10["v1.0 API FastAPI + React/MUI (Concluída)"]
    V10 --> V11["v1.1 Job noturno + IA como plano B (Concluída)"]
    V11 --> V12["v1.2 Cobertura & Qualidade de Dados"]
    V12 --> V13["v1.3 Operação & Busca Avançada"]
    V13 --> V14["v1.4 Contas, Alertas & E-mail"]
    V14 --> V15["v1.5 Candidatura Assistida (dono)"]
```

## Concluído

### v0.8 — Fundação Clean Architecture

- Pacote em camadas `jobfinder/` (`domain`, `infra`, `accounts`, `ingestion`, `cli`).
- CLI unificada (`python -m jobfinder <subcomando>`), `pyproject.toml` e caminhos centralizados em `jobfinder/paths.py`.
- Modelos imutáveis (`domain/models.py`), contratos `typing.Protocol` (`domain/ports.py`).
- Guardrails automatizados (`tools/check_guardrails.py`), CI multi-versão (`ci.yml`), ADRs e documentação de modelagem.

### v1.0 — API FastAPI e front-end React + MUI

- Camada `jobfinder/api/` (FastAPI + Pydantic) com `/api/v1`, OpenAPI, SEO server-side (OpenGraph, `canonical`, JSON-LD) e contas, comentários e denúncias.
- Portal público e painel interno em React 19 + TypeScript + Vite + MUI, em `web/`, compilados para `web/dist/` e servidos pela API ([ADR-0005](adr/0005-fastapi-and-react-mui-frontend.md)).
- `Dockerfile` multi-stage; guardrails passam a vigiar `api/` (somente leitura no banco de vagas).

### v1.1 — Job noturno e IA como plano B

- Container `render` (Chromium + Playwright, 03:00 de Brasília) que lê páginas de carreira dependentes de JavaScript e grava no pseudo-ATS `rendered` ([ADR-0006](adr/0006-nightly-render-and-llm-extraction.md)).
- Interface de LLM (DeepSeek → Groq) com orçamento diário, cache e registro de uso; a IA só sugere links e o código verifica domínio e título.
- Aba **IA e crescimento** no painel, adaptadores InHire e Sólides, filtro **Exterior**, e perfil mestre visível só ao dono (`/conta/perfil`).

### Descoberta nacional de empresas (entregue após a v1.1)

- Container `cnpj`: importa mensalmente, dos dados abertos da Receita Federal, as empresas de tecnologia ativas do Brasil ([ADR-0007](adr/0007-cnpj-open-data-discovery.md)).
- Adaptador **TOTVS Atração de Talentos** e descoberta de empresas pelo portal Novo Trampo.

## Próximo — Ampliar a descoberta

| Item | Critério de aceite |
|---|---|
| **Ler o `sitemap.xml` e testar caminhos comuns** (`/carreiras`, `/trabalhe-conosco`, `vagas.<domínio>`) | Mais páginas de carreira achadas por empresa visitada, medido antes e depois |
| **Empregadores de TI fora dos CNAEs de tecnologia** (bancos, varejo, indústria), filtrados por porte | Só entram empresas de porte "demais"; medir quantas publicam vaga de tecnologia |
| **Visitas em paralelo** (a coleta já é contínua, mas visita uma empresa por vez) | Mais empresas por dia, mantendo o limite por host, sem travar o banco nem estourar a memória |
| **Limpeza do histórico de observações** | Banco para de crescer sem limite com a coleta contínua |
| **Indicadores da importação no painel** (mês importado, empresas, quantas têm página de vagas) | Somente leitura, com teste em `tests/test_dashboard.py` |

## Condicional — Migrar para PostgreSQL

Só se o SQLite passar a limitar a operação. Sinais: erros `database is locked` recorrentes nos logs, importação do CNPJ esperando para gravar, site ou painel lentos durante a coleta, ou visitas em paralelo presas na escrita.

A migração exige ADR própria: o núcleo hoje é só biblioteca padrão (um driver como `psycopg` muda essa regra), as consultas e migrações são específicas do SQLite e o backup precisa ser refeito.

## v1.2 — Cobertura de Fontes e Qualidade de Dados

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **Novos adaptadores ATS públicos** (ex.: Teamtailor, Pinpoint, BambooHR, Workday quando houver endpoint público sem login) | `jobfinder/ingestion/ats/adapters.py`, `discovery.py` | `AtsAdapter`, `HttpClientPort` | Respeitar `robots.txt`, HTTPS, rate limit por host, sem contornar bloqueios | Cada adaptador com testes sintéticos (normal, vazio, 404/429/5xx) em `tests/test_ats.py` |
| **Novos diretórios setoriais** (ex.: entidades regionais de GO, logística, indústria, saúde) | `jobfinder/ingestion/directories.py`, `config/discovery_sources.json` | `HttpClientPort` | Nunca importar links arbitrários; exigir rótulo explícito de associado | Testes de parser com HTML real anonimizado e casos negativos em `tests/test_catalog_service.py` |
| **Deduplicação de empresas por aliases/domínio canônico** | `jobfinder/ingestion/discovery.py`, `catalog.py` | Migração aditiva + teste de migração | Não perder evidências históricas (`company_evidence`) | Mesmo empregador com domínios/aliases conhecidos consolida sem apagar evidência |
| **Refino contínuo da taxonomia PT/EN** | `jobfinder/domain/taxonomy.py` | Domínio puro | `domain-purity` + `module-size <= 400` | Casos positivos e negativos reais em `tests/test_taxonomy.py` |

## v1.3 — Operação, Observabilidade e Busca Avançada

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **ETag / Last-Modified e cache condicional no crawler** | `jobfinder/infra/http_client.py`, `ingestion/ats/` | `HttpClientPort` | Falhas/304 nunca encerram vagas | Redução mensurável de tráfego com testes de `304 Not Modified` |
| **SQLite FTS5 opcional para busca textual mais rápida** | `jobfinder/ingestion/ats/sync.py`, `jobfinder/api/public/queries.py` | Migração aditiva mantendo fallback `LIKE` | `api-readonly` intacto | Busca sem acento, ordenação e testes de SQLi preservados |
| **Métricas estruturadas no painel** (taxa de erro por ATS, duração do ciclo, cobertura por setor/UF) | `jobfinder/api/dashboard/queries.py`, `web/src/features/dashboard/` | Apenas leitura sobre `jobfinder.sqlite3` | `api-readonly`, CSP estrita | Endpoint `/api/metrics` retrocompatível e testes em `tests/test_dashboard.py`. **Parcial:** a aba IA e crescimento já mostra uso da IA, resultado do job noturno e origem das vagas novas; faltam taxa de erro por ATS e duração do ciclo |
| **Filtros combinados por tag/tecnologia e exportação CSV/JSON** | `jobfinder/api/public/queries.py`, `web/src/features/jobs/` | `SearchFilters` | Escape contra formula injection no CSV | Testes de contrato em `tests/test_site.py` e `tests/test_public_ui.py` |

## v1.4 — Contas, Alertas e E-mail

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **Favoritos e buscas salvas** | `jobfinder/accounts/`, `jobfinder/api/public/account.py`, `web/src/features/account/` | Migração aditiva em `users.sqlite3` | CSRF, privacidade entre usuários, exportação/exclusão LGPD | Cobertura completa em `tests/test_accounts.py` e `tests/test_site.py` |
| **Verificação e recuperação de senha por e-mail** (opcional quando SMTP ativo) | `jobfinder/accounts/`, `infra/mailer.py` | `MailerPort`, `ClockPort` | Tokens hashed, TTL curto, sem quebrar modo sem SMTP | Fallback por código de recuperação preservado quando SMTP desligado |
| **Alertas periódicos de novas vagas** | Novo comando `jobfinder alerts` em `jobfinder/cli/` + `jobfinder/accounts/` | `MailerPort`, `ClockPort` | Opt-in explícito, idempotência por vaga/usuário, descadastro simples | Testes com `MailerPort` falso verificando deduplicação e falhas SMTP |

## v1.5 — Candidatura Assistida (somente dono) e Ranking Explicável

O perfil mestre (JSON validado, `jobfinder/accounts/profile.py`) já existe desde a v1.1. Esta fase constrói em cima dele, sempre com o usuário no controle e sem enviar nada em seu nome.

| Item | Camada / Pacote alvo | Ports / Contratos | Guardrails inegociáveis | Critério de aceite |
|---|---|---|---|---|
| **Currículo e carta sob medida por vaga** | `jobfinder/accounts/` + `infra/llm.py`, ADR obrigatória | `LlmClient` com orçamento e cache | Só reorganiza e destaca **fatos reais do perfil**; nunca inventa experiência, formação ou tecnologia; restrito ao dono | Testes com perfil e vaga fixos mostrando que cada afirmação do texto tem origem no perfil |
| **Auxiliar de candidatura local** (roda no navegador do usuário, não no servidor) | Novo componente fora da imagem pública, ADR obrigatória | Contrato com o perfil mestre | **Para antes de enviar**: o usuário revisa e clica; não contorna CAPTCHA nem login; dados pessoais não passam pelo servidor público | Preenche campos de formulários de teste e nunca aciona o envio |
| **Perfil privado local e matching determinístico por competências** | `jobfinder/domain/` (regras puras) | Novo `MatcherPort` em `domain/ports.py` | Nunca enviar dados pessoais para terceiros sem consentimento explícito | Score explicável com evidências literais do anúncio |
| **Ranqueamento opcional assistido por IA** | Novo adaptador em `jobfinder/infra/` atrás de `MatcherPort` | ADR obrigatória antes de adicionar | Conteúdo da web tratado como não confiável; IA nunca inventa status ou existência de vaga | Sistema 100% funcional com IA desligada |

## Checklist antes de avançar de fase

- [ ] Todos os itens da fase atual têm testes automatizados passando.
- [ ] `python tools/check_guardrails.py` passa sem exceções.
- [ ] Decisões estruturais registradas em `docs/adr/`.
- [ ] `CHANGELOG.md` e `docs/DOMAIN-MODEL.md` atualizados quando houver mudança de schema.
