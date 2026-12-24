# ADR-0004: Pacote em camadas com Clean Architecture e guardrails automatizados

- **Status:** Aceita
- **Data:** 2026-12-23

## Contexto

O protótipo evoluiu rapidamente com 12 scripts `.py`, arquivos CSS e JSON soltos na raiz, dificultando onboarding, reuso e proteção contra acoplamentos indevidos conforme o projeto cresce.

## Decisão

Organizar o código em um pacote Python único (`jobfinder/`) seguindo Clean Architecture em 6 camadas (`domain`, `infra`, `accounts`, `ingestion`, `web`, `cli`), com:
- contratos explícitos em `jobfinder/domain/ports.py` e modelos imutáveis em `jobfinder/domain/models.py`;
- ponto de entrada único `python -m jobfinder <subcomando>`;
- caminhos centralizados em `jobfinder/paths.py`;
- verificação automática de fronteiras, ciclos, pureza de domínio, stdlib-only e limites Clean Code via `tools/check_guardrails.py` (rodado em testes, CI e `docker build`).

## Consequências

- **Positivas:** fronteiras claras, evolução segura ao longo do roadmap e prevenção automática de regressões estruturais.
- **Trade-offs / riscos:** pequena cerimônia adicional ao adicionar novos recursos (registro em módulos dedicados e atualização de docs/testes).
- **Guardrails afetados:** todos os checks de `tools/check_guardrails.py` e `tests/test_architecture.py`.
