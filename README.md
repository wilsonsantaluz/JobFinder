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

O novo módulo importa 32 empresas iniciais com evidência de origem (ABFintechs e sites institucionais de ERP, WMS e agronegócio). O catálogo inicial não significa que elas estão contratando. O adaptador de associados ABFintechs extrai somente links explicitamente rotulados como sites de empresas, em português ou inglês, e amplia o catálogo automaticamente. A versão 0.3 acrescenta o adaptador de paginação/perfis ACATE e o de tabela ASSESPRO-BA. Consulte o serviço contínuo abaixo.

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

## Serviço contínuo de expansão v0.3

O serviço consulta diretórios de empresas, não sites de vagas. A fila de tarefas SQLite registra páginas, perfis, leases, tentativas, backoff e próximas verificações. É possível executar continuamente em uma VPS ou em rodadas por cron. O processo não envia candidaturas.

```bash
python catalog_service.py init
python catalog_service.py run --once --tasks 30 --visits 30
python catalog_service.py status
python catalog_service.py export --output companies_export.csv
# Serviço contínuo, com revisita de empresas a cada 48 horas:
python catalog_service.py run --interval 900 --tasks 20 --visits 30 --revisit-hours 48
```

Para só ampliar o catálogo, use `--visits 0`. O limite é por rodada, não por total. O arquivo SQLite antigo é preservado; são acrescentadas quatro tabelas (sem dados pessoais):

- `catalog_tasks`: fila persistente e deduplicada de fontes/páginas/perfis, lease para retomada e next_due.
- `catalog_events`: histórico de resultados, falhas, quantidades e motivos.
- `company_leads`: perfis empresariais observados, com site encontrado ou revisão pendente.
- `catalog_cycles`: métricas de rodadas e progresso.

### Fontes da expansão

| Fonte | Tratamento |
|---|---|
| [ABFintechs](https://abfintechs.com.br/associados) | Links rotulados de associados |
| [ACATE](https://www.acate.com.br/associados/) | Links de perfis e páginas observados; seguir apenas no domínio institucional; extrair site explicitamente identificado |
| [ASSESPRO-BA](https://assespro-ba.org.br/tabela-empresas-associadas/) | Tabela com colunas de associada e site |
| Porto Digital e Sindinformática Goiás | Cadastradas para revisão, não coletadas ainda |

Os adaptadores foram testados com fixtures representativas, não com uma coleta integral ao vivo. O diretório ACATE apresentou erros ocasionais na consulta pública; páginas vazias ou malformadas entram em retry, e perfis sem destino inequívoco ficam como needs_review. Sites de empresas continuam sendo candidatos, não confirmação de que contratam. A mesma origem pode repetir empresas de outro diretório; deduplicação é por hostname normalizado (não identifica automaticamente controladoras, marcas, aliases ou CNPJ).

### Executar em Linux

Use o exemplo `deploy/jobfinder-catalog.service` com Python 3.11+ e um usuário sem privilégios. Ajuste os caminhos e permissões antes de instalar; não exponha o SQLite ou credenciais publicamente. O serviço foi projetado para um único worker por banco. Leases evitam perder tarefas após interrupção, mas o isolamento de rede do crawler exige egress restrito. Não contorna robots, CAPTCHA, bloqueios ou autenticação. Respeita Retry-After quando o servidor retorna 429/503 e aplica backoff. O serviço é entregue como código, não foi implantado nem iniciado em uma VPS.

## v0.4 — Dashboard e implantação

O painel local somente leitura mostra cobertura de empresas, fila, rodadas, fontes oficiais e histórico de vagas, com busca, estados e paginação. O banco é consultado diretamente em modo SQLite somente leitura; nenhum dado de candidatura é publicado e nenhum e-mail é enviado.

```bash
python catalog_service.py init
python dashboard.py
# Acesse http://127.0.0.1:18765
```

O painel só aceita loopback. Em uma VPS use túnel SSH ou proxy com HTTPS e autenticação. Não exponha diretamente a porta. O instalador em [deploy/install.sh](deploy/install.sh) e o guia [deploy/README.md](deploy/README.md) auxiliam a instalação Linux com systemd sem modificar sites existentes.

Foi acrescentado o adaptador ABRAMAN, voltado a empresas industriais, energia e manutenção, que exige o rótulo explícito “Site do associado” após o nome da empresa. ASSESPRO-AL e ABRALOG estão cadastradas para revisão (não coletadas até validar a estrutura). O adaptador foi testado com HTML sintético representativo, não homologado em coleta ao vivo.


## v0.5 — busca pública de vagas de tecnologia

Evolução de crawler de verificação para ferramenta de busca para profissionais de tecnologia (dev, dados, IA, DevOps/SRE, segurança, QA, arquitetura, liderança técnica).

| Módulo | Função |
|---|---|
| `ats.py` | Adaptadores de APIs/páginas públicas: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee e Gupy (página pública da empresa, `robots.txt` respeitado). Registra vagas em `postings`, com `first_seen`, `last_seen`, `posted_at`, `closed_at`. Descobre boards automaticamente a partir das páginas de carreira e por sondagem de slugs das empresas do catálogo (com verificação de identidade). |
| `taxonomy.py` | Classificação determinística: é vaga de tecnologia?, área, senioridade, modalidade, país, tecnologias. Sem IA. |
| `publicsite.py` + `site.css` | Site público somente leitura: busca sem acento, filtros, detalhe, empresas, feed Atom, API JSON, limite de requisições por IP. |
| `ats_seeds.json` | 57 boards verificados ao vivo (gerados por `tools/probe_seeds.py`). |

### Frescor

- Cada board é relido a cada 6 h (24 h se vazio). Uma vaga só é encerrada quando a listagem oficial foi lida com sucesso e ela não aparece mais. Falhas de rede e HTTP 5xx nunca encerram. Listagem vazia exige 3 leituras seguidas. Board com 404 duas vezes é marcado `gone`.
- O site só mostra vagas vistas nos últimos 3 dias. O selo "Nova" só vale para vagas surgidas depois da primeira leitura da empresa.
- Gupy, Solides, BairesDev e Jobol deixaram de ser bloqueados por decisão do proprietário; limites por host e `robots.txt` continuam valendo.

### Execução

    python catalog_service.py run --boards 40 --probes 25      # descoberta + vagas, contínuo
    python publicsite.py --db jobfinder.sqlite3 --port 18770   # site público
    docker compose up -d catalog dashboard site                # produção (ver docker-compose.yml)

Não implementado: Playwright para sites que dependem de JavaScript (exige imagem muito maior e mais memória; os ATS acima cobrem a maior parte das vagas por API) e contas de usuário (próxima etapa).
