# JobFinder

Crawler de vagas diretamente nos canais de contratação de empresas, com validação conservadora e histórico persistente. O objetivo é não gerar currículos para anúncios fechados ou falsamente classificados como ativos.

## Protótipo v0.1

- Python 3.11+, biblioteca padrão, SQLite; sem dependências externas.
- Catálogo editável de três empregadores identificados. Adaptador Greenhouse usa a [Job Board API pública](https://docs.greenhouse.io/job-board); a lista de vagas é consultada em cada execução e não depende de motores de busca.
- Validação de cada candidata por detalhe da API e página de candidatura. Mensagem de encerramento prevalece sobre qualquer formulário. HTTP 404/410 é sinal de indisponibilidade; falhas de acesso, páginas JavaScript e formulários não detectados ficam **uncertain**, nunca confirmados por suposição. Mesmo confirmed é evidência observacional, não garantia de que o empregador ainda contrata.
- Identificação de cargos generalistas, histórico por empresa+ID, data de observação, deduplicação e relatório JSON. Se a listagem oficial completa não contém uma vaga anterior, ela fica not_listed. Falhas de rede não encerram vagas em massa.
- Domínios excluídos: Gupy, BairesDev, Jobol e Sólides, inclusive redirecionamentos detectados. Requisições espaçadas, robots.txt respeitado para páginas HTML.
- Nenhuma candidatura é enviada, nenhum dado pessoal é necessário, nenhum login ou captcha é automatizado.

## Executar (Windows/PowerShell ou Linux)

    python jobfinder.py
    python -m unittest discover -s tests -v

O comando cria jobfinder.sqlite3 e report.json no diretório atual. Use --catalog para outro catálogo, --db para outro banco, --report para outro destino. --max-checks 5 é útil para teste rápido; o padrão não limita o número de anúncios.

O relatório distingue confirmed, uncertain, closed_or_not_listed e stale (histórico de fonte não consultada com sucesso nesta rodada). Cargos e localização são pré-filtros, não seleção de aderência profissional. Confirme modalidade e país antes de agir. O protótipo não executa JavaScript; não confunda uncertain com encerrada.

## Evolução

Leia CODEX_PROMPT.md para evolução por etapas. Não publique currículos, credenciais, configurações pessoais ou dados de candidatura no repositório público. Mantenha os arquivos locais em private/ ou fora do projeto.
