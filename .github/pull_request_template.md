## Resumo

Descreva de forma objetiva o que mudou e por quê.

## Checklist de Arquitetura e Guardrails

- [ ] A mudança respeita a direção de dependências em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (`cli -> web/ingestion/accounts -> infra -> domain`).
- [ ] Nenhum I/O, rede ou BD foi adicionado em `jobfinder/domain/`.
- [ ] Nenhum SQL de escrita no catálogo foi adicionado em `jobfinder/web/`.
- [ ] Zero dependências externas de runtime (apenas stdlib Python 3.11+).
- [ ] Mudança estrutural/arquitetural relevante registrada em ADR em `docs/adr/` (ou não aplicável).
- [ ] `python tools/check_guardrails.py` passou sem violações.
- [ ] `python -m unittest discover -s tests -v` passou sem falhas.
- [ ] Nenhum segredo, banco SQLite ou dado pessoal foi adicionado ao repositório.
