# ADR-0005: API REST FastAPI e Front-ends em React + TypeScript + Vite + MUI

- **Status:** Aceita
- **Data:** 2026-12-23
- **Substitui parcialmente:** [ADR-0001](0001-stdlib-only-runtime.md) (apenas na camada de entrega HTTP e front-end)

## Contexto

O HTML concatenado em strings Python sobre `http.server` garantiu um MVP seguro e barato, mas limitava a experiência do usuário (reloads completos a cada filtro, ausência de layout mestre-detalhe, painel estático) e dificultava evoluir o roadmap (`v1.0–v1.2`) com contratos de API tipados.

## Decisão

1. **Core stdlib preservado:** `jobfinder/domain/`, `jobfinder/infra/`, `jobfinder/accounts/` e `jobfinder/ingestion/` permanecem **100% biblioteca padrão Python 3.11+** (zero dependências externas).
2. **Camada de entrega FastAPI (`jobfinder/api/`):** substitui o antigo `jobfinder/web/`, expondo:
   - API pública REST `/api/v1/*` com schemas Pydantic v2, OpenAPI (`/docs`) e alias legado `/api/vagas`;
   - API do painel interno `/api/v1/dashboard/*` + `/api/metrics`;
   - Injeção server-side de `<title>`, OpenGraph (`og:*`), `canonical` e `JSON-LD JobPosting` nas rotas SPA `/vaga/{id}` e `/`;
   - Autenticação mantida com cookies `HttpOnly`/`SameSite=Lax`/`Secure` + cabeçalho `X-CSRF-Token` (sem JWT em `localStorage`).
3. **Front-end moderno (`web/`):** projeto único React 19 + TypeScript + Vite + MUI (paleta Índigo claro/escuro) com dois entrypoints (`index.html` para o portal público e `dashboard.html` para o painel interno), compilado via build Docker multi-stage (`node:22-alpine` → imagem final Python sem Node.js em produção).

## Consequências

- **Positivas:** UX moderna e reativa (filtros UF→Cidade instantâneos, mestre-detalhe, skeletons, tema claro/escuro manual), API documentada com OpenAPI e painel operacional escalável.
- **Trade-offs / riscos:** build Docker multi-stage mais longo, `mem_limit` de `site` e `dashboard` elevado para `384m` e CSP HTML ajustada para `'unsafe-inline'` em estilos (Emotion/MUI), enquanto endpoints `/api/*` mantêm `default-src 'none'`.
- **Guardrails afetados:** `deps-boundary` e `api-readonly` em `tools/check_guardrails.py`.
