# JobFinder

Crawler de vagas diretamente nos canais de contratação de empresas, com validação conservadora e histórico persistente. O objetivo é não gerar currículos para anúncios fechados ou falsamente classificados como ativos.

## Crawler de vagas v0.1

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


## CompanyDiscovery v0.2 — empresas antes de vagas

O novo módulo importa 32 empresas iniciais com evidência de origem (ABFintechs e sites institucionais de ERP, WMS e agronegócio). O catálogo inicial não significa que elas estão contratando. O adaptador de associados ABFintechs extrai somente links explicitamente rotulados como sites de empresas, em português ou inglês, e amplia o catálogo automaticamente. ACATE fica cadastrada como fonte a revisar: exige adaptador de paginação/perfis.

```bash
python company_discovery.py --limit 30 --page-budget 6
python company_discovery.py --limit 30 --scan-greenhouse
python -m unittest discover -s tests -v
```

As execuções compartilham jobfinder.sqlite3, preservando as tabelas antigas. Empresas sem visita recente são priorizadas; o orçamento é por rodada, não limite permanente de empresas. O arquivo discovery_report.json apresenta novas empresas, visitas, evidências, erros e vagas JSON-LD desta rodada. O crawler visita o site de cada empregador, identifica links de carreira dentro do domínio e ATS conhecidos; Greenhouse pode ser coletado opcionalmente. Outros ATS são registrados, não processados. Páginas nativas só entram como vagas quando têm JobPosting; validação conservadora, sem interpretar anúncio textual comum como vaga aberta. O HTML estático não substitui Playwright. Nenhum e-mail ou candidatura é enviado.

### Conhecimento persistente

| Tabela | Conteúdo |
|---|---|
| companies | Identidade candidata, domínio, origem setorial, última visita |
| company_evidence | Rastreabilidade das origens da descoberta |
| career_sources | Páginas de carreiras e adaptadores detectados |
| discovery_runs | Histórico e contagem de cada rodada |
| observations | URL, data, resultado e motivo de cada tentativa |
| native_jobs | Anúncio estruturado, validade, evidência, status |
| jobs, scans | Histórico original dos boards Greenhouse |

O banco é gerado localmente, não versionado. URLs não comprovadas e páginas indisponíveis nunca são consideradas vagas confirmadas. A exploração é limitada, respeita robots.txt para páginas, recusa domínios bloqueados, IPs diretos, DNS privado e redirecionamentos externos; não é um isolamento de rede completo (execute com egress e permissões restritas se estiver em servidor). Sites que exigem JavaScript, autenticação ou mudam de domínio precisam revisão. Não foi validada coleta real de ponta a ponta nesta entrega.
