# ADR-0003: Isolamento de escrita em dois bancos SQLite separados

- **Status:** Aceita
- **Data:** 2026-12-23

## Contexto

SQLite em modo WAL permite múltiplos leitores simultâneos com um gravador, mas compartilhar o mesmo arquivo entre crawler contínuo e contas de usuário misturaria dados reconstruíveis (vagas) com dados pessoais insubstituíveis (contas, histórico, comentários) e aumentaria contenção de escrita e raio de impacto de bugs na camada web.

## Decisão

1. **`jobfinder.sqlite3`** (catálogo e vagas): gravado exclusivamente pelo serviço `catalog` (`jobfinder/ingestion/`). O site público e o painel abrem em modo somente leitura (`mode=ro` + `PRAGMA query_only=ON`).
2. **`users.sqlite3`** (contas, sessões, histórico, comentários e denúncias): gravado exclusivamente pelo processo `site` (`jobfinder/accounts/`), com backup diário automatizado (`jobfinder backup`) e `PRAGMA integrity_check`.

## Consequências

- **Positivas:** backups pequenos e rápidos do que é insubstituível, menor superfície de erro na web pública e concorrência previsível.
- **Trade-offs / riscos:** não há `JOIN` SQL direto entre os dois bancos (o cruzamento de `posting_id` acontece em memória na camada de apresentação).
- **Guardrails afetados:** `web-readonly` em `tools/check_guardrails.py`.
