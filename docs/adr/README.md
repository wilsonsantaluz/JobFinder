# Architecture Decision Records (ADRs)

Registros curtos e versionados das decisões arquiteturais relevantes do JobFinder.

## Índice

| ID | Título | Status |
|---|---|---|
| [0001](0001-stdlib-only-runtime.md) | Zero dependências externas em runtime (stdlib Python 3.11+) | Parcialmente substituída (ADR-0005) |
| [0002](0002-company-first-and-freshness.md) | Coleta *company-first* e política conservadora de frescor | Aceita |
| [0003](0003-split-sqlite-read-write-isolation.md) | Isolamento de escrita em dois bancos SQLite separados | Aceita |
| [0004](0004-layered-clean-architecture.md) | Pacote em camadas com Clean Architecture e guardrails automatizados | Aceita |
| [0005](0005-fastapi-and-react-mui-frontend.md) | API REST FastAPI e Front-ends em React + TypeScript + Vite + MUI | Aceita |
| [0006](0006-nightly-render-and-llm-extraction.md) | Job noturno com Playwright e extração assistida por LLM | Aceita |

## Quando criar uma nova ADR

Crie uma ADR (copiando [`0000-template.md`](0000-template.md)) sempre que a mudança:
- adicionar ou alterar uma camada, boundary ou banco de dados;
- introduzir uma dependência externa;
- mudar contratos públicos da API, CLI ou regras de segurança/frescor;
- reverter ou substituir uma ADR anterior.
