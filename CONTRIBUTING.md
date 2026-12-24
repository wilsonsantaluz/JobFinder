# Como Contribuir com o JobFinder

Obrigado pelo interesse em contribuir! O projeto prioriza simplicidade, código limpo, zero dependências externas e respeito às fontes oficiais.

## Pré-requisitos

- Python 3.11+ (nenhum `pip install` é necessário para código ou testes).
- Git.

## Fluxo de contribuição

1. Abra uma issue antes de iniciar mudanças grandes (especialmente novos coletores, alterações de schema ou novas camadas).
2. Leia [`AGENTS.md`](AGENTS.md) e [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
3. Crie uma branch descritiva a partir de `main` (`feat/...`, `fix/...`, `refactor/...`, `docs/...`).
4. Faça alterações pequenas, coesas e acompanhadas de testes com dados sintéticos (sem bater em APIs reais).
5. Se a mudança alterar uma decisão arquitetural importante, registre uma ADR em [`docs/adr/`](docs/adr/).
6. Execute os checks obrigatórios:
   ```bash
   python tools/check_guardrails.py
   python -m unittest discover -s tests -v
   ```
7. Abra um Pull Request preenchendo o checklist de `.github/pull_request_template.md`.

## Padrões de código e commits

- Mensagens de commit no padrão Conventional Commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`).
- Funções curtas (`≤ 80` linhas), módulos enxutos (`≤ 400` linhas), nomes claros e sem código morto.
- Preservar UTF-8 em todos os arquivos.
- **Não** enviar segredos, bancos SQLite (`*.sqlite3*`), logs ou dados pessoais.
