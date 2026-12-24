# ADR-0001: Zero dependências externas em runtime (stdlib Python 3.11+)

- **Status:** Parcialmente substituída por [ADR-0005](0005-fastapi-and-react-mui-frontend.md) (core permanece stdlib pura; `api/` usa FastAPI/Uvicorn e `web/` usa React/Vite/MUI)
- **Data:** 2026-12-23

## Contexto

Um portal de vagas auto-hospedado precisa ser barato de manter, simples de auditar e com superfície de ataque mínima. Frameworks e dezenas de pacotes transitivos exigem atualizações constantes de segurança e aumentam drasticamente a imagem Docker.

## Decisão

Todo o runtime do JobFinder utiliza **exclusivamente a biblioteca padrão do Python 3.11+**: `sqlite3`, `http.server`, `html.parser`, `urllib`, `hashlib.scrypt`, `smtplib`, `re`, `dataclasses`, `typing` e `unittest`. Ferramentas opcionais de desenvolvimento (ex.: Playwright para inspeção visual) ficam fora da imagem de produção.

## Consequências

- **Positivas:** imagem Docker enxuta, build instantâneo, zero CVEs de dependências Python transitivas e execução local sem `pip install`.
- **Trade-offs / riscos:** código HTML/roteamento/SQL é escrito explicitamente; páginas que exigem JavaScript pesado ficam fora do escopo padrão.
- **Guardrails afetados:** `zero-deps` e `stdlib-only` em `tools/check_guardrails.py`.
