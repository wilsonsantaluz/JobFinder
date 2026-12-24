# ADR-0002: Coleta *company-first* e política conservadora de frescor

- **Status:** Aceita
- **Data:** 2026-12-23

## Contexto

Raspar agregadores de emprego gera vagas duplicadas, anúncios expirados e dependência de terceiros. Além disso, falhas transitórias de rede podem encerrar falsamente vagas ainda abertas.

## Decisão

1. **Empresa primeiro, vaga depois:** descobrir empregadores reais em diretórios setoriais, localizar páginas de carreira oficiais/ATS e só então coletar vagas direto da origem.
2. **Determinismo sem IA na existência/classificação:** regras e regex testadas definem se a vaga é de tecnologia, área, nível, modalidade e local.
3. **Conservadorismo de estado:** falhas de rede, timeouts, 429/5xx ou JSON inválido nunca encerram vagas. Listagem vazia exige 3 leituras consecutivas antes de fechar vagas. Boards 404/410 viram `gone` apenas na 2ª falha acumulada.

## Consequências

- **Positivas:** alta confiabilidade dos links e rastreabilidade completa de evidência por empresa e vaga.
- **Trade-offs / riscos:** menor cobertura inicial do mercado e sondagem conservadora para evitar homônimos.
- **Guardrails afetados:** testes de regressão em `tests/test_ats.py`, `tests/test_discovery.py` e `tests/test_taxonomy.py`.
