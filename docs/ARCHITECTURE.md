# Arquitetura do JobFinder

O JobFinder combina um **core Python em camadas** (100% biblioteca padrão), uma **camada de entrega REST em FastAPI** (`/api/v1`) e **dois SPAs em React + TypeScript + Vite + MUI** (portal público e painel interno).

## Camadas e direção de dependências

```mermaid
flowchart TD
    WEB["web/ (React 19 + Vite + MUI)"]
    CLI["cli (entrypoints e composição)"]
    API["api (FastAPI, Pydantic, SEO, SPA)"]
    ING["ingestion (catálogo, fila, ATS, descoberta, render, extração por IA)"]
    ACC["accounts (contas, sessões, histórico, comentários, perfil mestre)"]
    INFRA["infra (db, http_client, rate_limit, llm, turnstile, mailer, backup)"]
    DOM["domain (models, ports, text, taxonomy, evidence, profile)"]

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
| `jobfinder/infra/` | stdlib + `domain` (inclui o cliente de LLM, via `urllib`) |
| `jobfinder/accounts/` | stdlib + `infra` + `domain` |
| `jobfinder/ingestion/` | stdlib + `infra` + `domain`; o navegador entra por injeção: `ingestion/rendering.py` recebe um renderizador e nunca importa Playwright |
| `jobfinder/api/` | stdlib + `fastapi`/`pydantic`/`starlette`/`uvicorn` + `accounts`/`ingestion` (RO)/`infra`/`domain` |
| `jobfinder/cli/` | todas as camadas (import sob demanda por subcomando); Playwright só em `render.py` (import tardio) e `render_browser.py` |
| `web/` | React 19, TypeScript, Vite, MUI, React Router (compilado para `web/dist/`) |

## Topologia de execução (containers)

```mermaid
flowchart LR
    BROWSER["Navegador"] --> CF["Cloudflare Tunnel"]
    CF --> CADDY["Caddy (auth / proxy)"]
    CADDY --> SITE["site (FastAPI + SPA pública)"]
    CADDY --> DASH["dashboard (FastAPI + SPA painel)"]
    CAT["catalog (stdlib pura)"] -->|R/W| JDB[("jobfinder.sqlite3")]
    REN["render (Chromium + IA, 03:00 BRT)"] -->|R/W| JDB
    LLM["DeepSeek / Groq"] -.->|"plano B, verificado"| REN
    SITE -->|RO| JDB
    DASH -->|RO| JDB
    SITE -->|R/W| UDB[("users.sqlite3")]
    BKP["backup (stdlib pura)"] -->|RO backup API| UDB
```

| Container | Imagem / estágio | Papel |
|---|---|---|
| `catalog` | `jobfinder` (`app`) | Ciclos de 15 min: diretórios, visita a empresas, ATS, sondagem |
| `render` | `jobfinder-render` (`render`) | Job noturno: renderiza páginas de carreira com Chromium, achando ATS e vagas que dependem de JavaScript; IA só como plano B. Credenciais em `/edge/llm.json` |
| `site` | `jobfinder` (`app`) | API pública, SPA, contas e comentários; único gravador de `users.sqlite3` |
| `dashboard` | `jobfinder` (`app`) | Painel interno somente leitura (inclui a aba **IA e crescimento**) |
| `backup` | `jobfinder` (`app`) | Cópia diária do `users.sqlite3`, 7 mais recentes |
| `auth`, `cloudflared`, `runner` | imagens públicas / `deploy/runner` | Borda (Caddy e túnel) e runner do GitHub Actions |

`catalog` e `render` são os dois gravadores de `jobfinder.sqlite3`, ambos em `ingestion/`; o SQLite em modo WAL coordena a escrita. O `render` grava apenas no pseudo-ATS `rendered`, que nunca encerra vagas por falha de renderização.

## Pontos de entrada do front-end (`web/`)

- `web/index.html` → Portal público (`src/main.tsx`, `src/App.tsx`): busca reativa com debounce, layout mestre-detalhe no desktop, filtros `UF → Cidade` instantâneos, empresas, autenticação por cookie + CSRF, histórico e comentários.
- `web/dashboard.html` → Painel interno (`src/dashboard.tsx`, `src/features/dashboard/DashboardApp.tsx`): KPIs, barras de distribuição por estado, rodadas recentes, 5 tabelas paginadas com filtro e a aba **IA e crescimento** (chamadas de IA contra o teto diário, resultado do job noturno e origem das vagas novas).

Documentos relacionados: [`DOMAIN-MODEL.md`](DOMAIN-MODEL.md) · [`GUARDRAILS.md`](GUARDRAILS.md) · [`ROADMAP.md`](ROADMAP.md) · [`adr/`](adr/README.md) · [`DESIGN-SYSTEM.md`](DESIGN-SYSTEM.md).
