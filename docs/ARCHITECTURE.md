# Arquitetura do JobFinder

O JobFinder combina um **core Python em camadas** (100% biblioteca padrão), uma **camada de entrega REST em FastAPI** (`/api/v1`) e **dois SPAs em React + TypeScript + Vite + MUI** (portal público e painel interno).

## Camadas e direção de dependências

```mermaid
flowchart TD
    WEB["web/ (React 19 + Vite + MUI)"]
    CLI["cli (entrypoints e composição)"]
    API["api (FastAPI, Pydantic, SEO, SPA)"]
    ING["ingestion (catálogo, fila, ATS, descoberta)"]
    ACC["accounts (contas, sessões, histórico, comentários)"]
    INFRA["infra (db, http_client, rate_limit, turnstile, mailer, backup)"]
    DOM["domain (models, ports, text, taxonomy, evidence)"]

    WEB -->|"HTTP /api/v1"| API
    CLI --> API
    CLI --> ING
    CLI --> ACC
    CLI --> INFRA
    CLI --> DOM
    API --> ACC
    API --> ING
    API --> INFRA
    API --> DOM
    ING --> INFRA
    ING --> DOM
    ACC --> INFRA
    ACC --> DOM
    INFRA --> DOM
```

## Fronteira de dependências

| Camada | Dependências permitidas |
|---|---|
| `jobfinder/domain/` | stdlib pura (zero I/O, rede ou BD) |
| `jobfinder/infra/` | stdlib + `domain` |
| `jobfinder/accounts/` | stdlib + `infra` + `domain` |
| `jobfinder/ingestion/` | stdlib + `infra` + `domain` |
| `jobfinder/api/` | stdlib + `fastapi`/`pydantic`/`starlette`/`uvicorn` + `accounts`/`ingestion` (RO)/`infra`/`domain` |
| `jobfinder/cli/` | todas as camadas (lazy import por subcomando) |
| `web/` | React 19, TypeScript, Vite, MUI, React Router (compilado para `web/dist/`) |

## Topologia de execução (containers)

```mermaid
flowchart LR
    BROWSER["Navegador"] --> CF["Cloudflare Tunnel"]
    CF --> CADDY["Caddy (auth / proxy)"]
    CADDY --> SITE["site (FastAPI + SPA pública)"]
    CADDY --> DASH["dashboard (FastAPI + SPA painel)"]
    CAT["catalog (stdlib pura)"] -->|R/W| JDB[("jobfinder.sqlite3")]
    SITE -->|RO| JDB
    DASH -->|RO| JDB
    SITE -->|R/W| UDB[("users.sqlite3")]
    BKP["backup (stdlib pura)"] -->|RO backup API| UDB
```

## Pontos de entrada do front-end (`web/`)

- `web/index.html` → Portal público (`src/main.tsx`, `src/App.tsx`): busca reativa com debounce, layout mestre-detalhe no desktop, filtros `UF → Cidade` instantâneos, empresas, autenticação por cookie + CSRF, histórico e comentários.
- `web/dashboard.html` → Painel interno (`src/dashboard.tsx`, `src/features/dashboard/DashboardApp.tsx`): KPIs, barras de distribuição por estado, rodadas recentes e 5 tabelas paginadas com filtro.

Documentos relacionados: [`DOMAIN-MODEL.md`](DOMAIN-MODEL.md) · [`GUARDRAILS.md`](GUARDRAILS.md) · [`ROADMAP.md`](ROADMAP.md) · [`adr/`](adr/README.md) · [`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md).
