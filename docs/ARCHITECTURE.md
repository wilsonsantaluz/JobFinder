# Arquitetura do JobFinder

O JobFinder é um pacote Python em camadas (`jobfinder/`) que segue **Clean Architecture**, **Clean Code** e **SOLID**, sem dependências externas em runtime — apenas biblioteca padrão do Python 3.11+.

## Visão geral das camadas

```mermaid
flowchart TD
    CLI["cli (entrypoints e composição)"]
    WEB["web (site público, painel, static)"]
    ING["ingestion (catálogo, fila, ATS, descoberta)"]
    ACC["accounts (contas, sessões, histórico, comentários)"]
    INFRA["infra (db, http_client, rate_limit, mailer, backup)"]
    DOM["domain (models, ports, text, taxonomy, evidence)"]

    CLI --> WEB
    CLI --> ING
    CLI --> ACC
    CLI --> INFRA
    CLI --> DOM
    WEB --> ACC
    WEB --> ING
    WEB --> INFRA
    WEB --> DOM
    ING --> INFRA
    ING --> DOM
    ACC --> INFRA
    ACC --> DOM
    INFRA --> DOM
```

> A direção das setas é verificada automaticamente por [`tools/check_guardrails.py`](../tools/check_guardrails.py) e [`tests/test_architecture.py`](../tests/test_architecture.py).

## Matriz de dependências permitidas

| Camada | Pode importar | Nunca importa |
|---|---|---|
| `domain/` | stdlib pura (sem I/O, rede ou BD) | `infra`, `accounts`, `ingestion`, `web`, `cli` |
| `infra/` | stdlib, `domain` | `accounts`, `ingestion`, `web`, `cli` |
| `accounts/` | stdlib, `infra`, `domain` | `ingestion`, `web`, `cli` |
| `ingestion/` | stdlib, `infra`, `domain` | `web`, `cli` |
| `web/` | stdlib, `accounts`, `ingestion` (somente leitura/constantes), `infra`, `domain` | `cli` |
| `cli/` | todas as camadas (ponto de composição) | — |

## Topologia de execução (containers)

```mermaid
flowchart LR
    WEB["Navegador"] --> CF["Cloudflare Tunnel"]
    CF --> CADDY["Caddy (auth / proxy)"]
    CADDY --> SITE["site (jobfinder site)"]
    CADDY --> DASH["dashboard (jobfinder dashboard)"]
    CAT["catalog (jobfinder catalog run)"] -->|R/W| JDB[("jobfinder.sqlite3")]
    SITE -->|RO| JDB
    DASH -->|RO| JDB
    SITE -->|R/W| UDB[("users.sqlite3")]
    BKP["backup (jobfinder backup)"] -->|RO backup API| UDB
```

## SOLID aplicado ao código real

| Princípio | Onde está aplicado |
|---|---|
| **S — Single Responsibility** | `domain/taxonomy.py` só classifica; `domain/evidence.py` só avalia HTML; `ingestion/queue.py` só gerencia fila/leases; `web/public/actions.py` isola cada ação POST em função curta; `web/public/queries.py` isola SQL de leitura; `web/public/ui.py` isola primitivos HTML. |
| **O — Open/Closed** | Novos ATS entram via função `fetch_<nome>` registrada em `ADAPTERS` (`ingestion/ats/adapters.py`) sem alterar `scan_board`. Novas tarefas de diretório entram via `_extract_directory_task` (`ingestion/catalog.py`). Novas ações POST entram via funções dedicadas em `web/public/actions.py`. |
| **L — Liskov Substitution** | `DiscoveryClient` estende `Client` preservando o contrato `HttpClientPort` (`get`, `json`, `page`), permitindo que testes usem clientes falsos (`Fake`) em qualquer adaptador ou crawler. |
| **I — Interface Segregation** | `domain/ports.py` define contratos pequenos e coesos (`ClockPort`, `HttpClientPort`, `AtsAdapter`, `RateLimiterPort`, `TurnstileVerifierPort`, `MailerPort`), evitando interfaces gigantes. |
| **D — Dependency Inversion** | `SiteRuntime` (`web/public/app.py`) recebe `accounts`, `verify`, `sender`, `limiter`, `cache` e `mail` por injeção. `Accounts`, `scan_board` e `process` recebem `clock` e `client` injetados. |

## Onde colocar código novo?

```mermaid
flowchart TD
    Q1{"É regra pura sem rede, arquivo ou BD?"}
    Q1 -->|Sim| DOM["jobfinder/domain/"]
    Q1 -->|Não| Q2{"É acesso técnico genérico (HTTP, SQLite, SMTP, backup, limite)?"}
    Q2 -->|Sim| INFRA["jobfinder/infra/"]
    Q2 -->|Não| Q3{"Pertence a contas, sessões, histórico ou comentários?"}
    Q3 -->|Sim| ACC["jobfinder/accounts/"]
    Q3 -->|Não| Q4{"Coleta, descobre empresas ou grava no catálogo?"}
    Q4 -->|Sim| ING["jobfinder/ingestion/"]
    Q4 -->|Não| Q5{"Renderiza HTML, API JSON, Atom ou rota HTTP?"}
    Q5 -->|Sim| WEB["jobfinder/web/"]
    Q5 -->|Não| CLI["jobfinder/cli/"]
```

## Diretórios de apoio na raiz

| Caminho | Conteúdo |
|---|---|
| `config/` | Fontes e sementes versionadas (`discovery_sources.json`, `ats_seeds.json`, `companies.json`) |
| `assets/` | Identidade visual (`brand.svg`) |
| `deploy/` | Encaminhador TCP, templates Caddy/cloudflared, runner CI e units systemd |
| `docs/` | Arquitetura, modelagem, guardrails, roadmap, design system e ADRs |
| `tests/` | Testes unitários, integração HTTP e verificação arquitetural |
| `tools/` | `check_guardrails.py`, `probe_seeds.py`, `visual_check.py` |

## Isolamento de persistência e caminhos

- **`jobfinder.sqlite3`**: gravado exclusivamente por `jobfinder/ingestion/`. A camada `web/` abre com `mode=ro` + `PRAGMA query_only=ON`.
- **`users.sqlite3`**: gravado exclusivamente pelo processo `site` via `jobfinder/accounts/`.
- **Caminhos**: todos os caminhos de assets, CSS e configurações padrão ficam em `jobfinder/paths.py`.

Documentos relacionados: [`DOMAIN-MODEL.md`](DOMAIN-MODEL.md) · [`GUARDRAILS.md`](GUARDRAILS.md) · [`ROADMAP.md`](ROADMAP.md) · [`adr/`](adr/README.md) · [`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md).
