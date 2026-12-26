# JobFinder

**Vagas de tecnologia, direto da fonte.**

[![Acessar JobFinder](https://img.shields.io/badge/JobFinder-acessar%20site-5269D9?style=flat-square)](https://jobfinder.wrluz.com/)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)

[**Acessar o site**](https://jobfinder.wrluz.com/) · [Executar localmente](#executar-localmente) · [Arquitetura](docs/ARCHITECTURE.md) · [Modelagem](docs/DOMAIN-MODEL.md) · [Guardrails](docs/GUARDRAILS.md) · [Roadmap](docs/ROADMAP.md) · [ADRs](docs/adr/README.md) · [Contribuir](CONTRIBUTING.md)

## Por que o JobFinder?

Procurar trabalho em tecnologia frequentemente exige repetir a mesma pesquisa em dezenas de portais, filtrar anúncios republicados e descobrir se uma oportunidade ainda está disponível. O JobFinder propõe outro caminho: **descobrir empresas, localizar seus canais de contratação e acompanhar as vagas na origem**.

O catálogo é voltado a profissionais de tecnologia: desenvolvimento de software, dados, inteligência artificial, DevOps/SRE, segurança, QA, arquitetura e liderança técnica. A busca é pública, gratuita e não exige cadastro. Os números de oportunidades e empresas acompanhadas são atualizados na própria [página inicial](https://jobfinder.wrluz.com/).

- Busca por cargo, tecnologia, empresa ou cidade; filtros por área, senioridade, modalidade, localização e período.
- Encaminhamento ao anúncio oficial da empresa, sem intermediar candidaturas.
- Datas de primeira observação e última verificação da vaga, inclusive quando a fonte não informa a publicação.
- Descoberta contínua de novas empresas a partir de diretórios setoriais, sites institucionais e plataformas de recrutamento (ATS).
- Histórico, marcação manual de candidaturas e comentários mediante conta opcional.
- API JSON e feed Atom para integrações e experimentos.

> **Princípio central:** a disponibilidade é uma observação da fonte, não uma promessa de contratação. Erros transitórios não devem ser interpretados como encerramento; vagas antigas deixam de aparecer na busca. Confirme sempre no canal oficial antes de se candidatar.

O JobFinder é um projeto independente, em evolução, com código disponível neste repositório. A implementação privilegia simplicidade e fronteiras claras: um **core em Python 3.12 que usa só a biblioteca padrão** (coleta, banco, contas), uma **API FastAPI** fina na borda, **front-end React + MUI** e tudo empacotado em containers com deploy automático. A IA **nunca decide** se uma vaga existe ou se é de tecnologia: ela só ajuda a *encontrar links* em páginas que dependem de JavaScript, e o código verifica cada resposta (ver [Renderização noturna e IA](#renderização-noturna-e-ia)).

---

## Sumário

1. [Arquitetura](#arquitetura)
2. [Tecnologias](#tecnologias)
3. [Estrutura do repositório](#estrutura-do-repositório)
4. [Como a coleta funciona](#como-a-coleta-funciona)
5. [Frescor das vagas](#frescor-das-vagas)
6. [Modelo de dados](#modelo-de-dados)
7. [Classificação (taxonomia)](#classificação-taxonomia)
8. [Site público e API](#site-público-e-api)
9. [Executar localmente](#executar-localmente)
10. [Testes e guardrails](#testes-e-guardrails)
11. [Produção: containers, túnel e deploy contínuo](#produção-containers-túnel-e-deploy-contínuo)
12. [Segurança e conformidade de coleta](#segurança-e-conformidade-de-coleta)
13. [Limitações conhecidas e roteiro](#limitações-conhecidas-e-roteiro)
14. [Como contribuir](#como-contribuir)
15. [Histórico de versões](#histórico-de-versões)

---

## Arquitetura

O JobFinder separa três responsabilidades: **expandir o catálogo** de empregadores, **manter as vagas atualizadas** e **servir a consulta pública**. O código segue Clean Architecture em camadas, com o contrato descrito em [AGENTS.md](AGENTS.md).

### Camadas e direção das dependências

```mermaid
flowchart TD
    WEB["web/ — React 19 + TypeScript + Vite + MUI"]
    CLI["cli — entrypoints e composição"]
    API["api — FastAPI, Pydantic, SEO, SPA"]
    ING["ingestion — catálogo, fila, ATS, descoberta, render, IA"]
    ACC["accounts — contas, sessões, histórico, comentários, perfil"]
    INFRA["infra — db, http/SSRF, rate limit, LLM, turnstile, mailer, backup"]
    DOM["domain — models, ports, text, taxonomy, evidence, profile"]
    WEB -->|"HTTP /api/v1"| API
    CLI --> API & ING & ACC & INFRA & DOM
    API --> ACC & ING & INFRA & DOM
    ING --> INFRA & DOM
    ACC --> INFRA & DOM
    INFRA --> DOM
```

| Camada | Pode depender de | Regra inegociável |
|---|---|---|
| `domain/` | só stdlib | Sem I/O, rede ou banco: regras puras (taxonomia, texto, modelos, *ports*) |
| `infra/` | stdlib + `domain` | SQLite, cliente HTTP com SSRF, limitador, LLM, backup |
| `accounts/` | stdlib + `infra` + `domain` | **Único** que grava `users.sqlite3` |
| `ingestion/` | stdlib + `infra` + `domain` | **Único** que grava `jobfinder.sqlite3` |
| `api/` | FastAPI/Pydantic/uvicorn + as camadas acima | Nenhum SQL de escrita no banco de vagas; CSRF e `Origin` verificados |
| `cli/` | todas (import sob demanda) | Compõe os serviços; `backup` e `catalog` não carregam FastAPI |

`tools/check_guardrails.py` impõe essas fronteiras (pureza do domínio, core sem dependências externas, módulos ≤ 400 linhas, funções ≤ 80, sem `except:` nu, sem `eval`/`exec`) e roda durante o `docker build`.

### Topologia de execução

```mermaid
flowchart LR
    subgraph sources["Fontes"]
        D["Diretórios de associados"]
        S["Sites e páginas de carreira"]
        A["ATS: APIs públicas"]
        L["LLM (DeepSeek → Groq)"]
    end
    subgraph writers["Escritores (um por banco)"]
        CAT["catalog — ciclos de 15 min"]
        REN["render — Chromium, 03:00 BRT"]
        SITE["site — FastAPI + SPA pública"]
    end
    JDB[("jobfinder.sqlite3 — vagas")]
    UDB[("users.sqlite3 — contas")]
    DASH["dashboard — FastAPI + SPA do painel"]
    BKP["backup — diário, 7 cópias"]
    D --> CAT
    S --> CAT
    A --> CAT
    S --> REN
    L -.->|"plano B, verificado"| REN
    CAT -->|"grava"| JDB
    REN -->|"grava (pseudo-ATS rendered)"| JDB
    JDB -->|"somente leitura"| SITE
    JDB -->|"somente leitura"| DASH
    SITE <-->|"leitura e escrita"| UDB
    BKP -->|"API de backup do SQLite"| UDB
    SITE --> CADDY["Caddy (roteia por hostname)"]
    DASH -->|"basic auth"| CADDY
    CADDY --> TUN["Cloudflare Tunnel"] --> BR["Navegador"]
```

Os escritores do banco de vagas (`catalog`, `vagas`, `cnpj` e `render`) vivem na camada `ingestion/` e se coordenam pelo próprio SQLite em modo WAL; site e painel abrem o banco com `mode=ro` e `PRAGMA query_only`.

Quatro ideias de projeto sustentam o resto:

1. **Empresa primeiro, vaga depois.** Primeiro se descobre quem são os empregadores (diretórios setoriais), depois onde eles publicam vagas (página de carreira → ATS) e só então se coletam as vagas pela fonte oficial.
2. **Escrita isolada por responsabilidade.** Cada banco tem um único dono de escrita. A API pública nunca escreve no catálogo e só grava contas por meio do módulo `accounts`.
3. **Determinismo.** Classificação por regras e expressões regulares testadas. A IA não decide existência, abertura nem área da vaga; ela só sugere *quais links* de uma página parecem ser vagas, e o código confere domínio e título.
4. **Conservadorismo diante de falhas.** Rede, 5xx, 429 ou JSON inválido nunca encerram vagas (ver [Frescor](#frescor-das-vagas)).

---

## Tecnologias

### Core, persistência e API

| Tecnologia | Uso | Por quê |
|---|---|---|
| **Python 3.12** (imagem `python:3.12-slim`; compatível com 3.11+) | Todo o back-end | O core (`domain`, `infra`, `accounts`, `ingestion`) usa só `urllib`, `sqlite3`, `html.parser`, `re`, `unittest` |
| **SQLite** em modo **WAL** | Catálogo, fila, vagas, contas, histórico | Um arquivo por banco, transações ACID, leitura concorrente enquanto o crawler grava |
| **FastAPI** + **Pydantic v2** + **Uvicorn** | `jobfinder/api/` (site e painel) | Contratos tipados, OpenAPI em `/docs`, validação de entrada. Dependências permitidas **só** em `api/` e `cli/` |
| `html.parser.HTMLParser` | Links, tabelas, JSON-LD e `__NEXT_DATA__` | Parsing tolerante sem BeautifulSoup |
| `urllib.robotparser` | Respeito ao `robots.txt` | Biblioteca padrão |
| **httpx** (só em desenvolvimento) | `TestClient` dos testes de API | Fica fora da imagem de produção do core |

### Renderização noturna e IA

| Tecnologia | Uso | Por quê |
|---|---|---|
| **Playwright + Chromium headless** | Job `render`, 1x/dia (03:00 BRT), em container próprio | Lê páginas de carreira montadas com JavaScript; isolado em `jobfinder/cli/render_browser.py` |
| `RequestPolicy` | SSRF no navegador | HTTPS/443, DNS público e bloqueio de imagem/mídia/fonte em cada requisição |
| **LLM via API OpenAI-compatível** (DeepSeek, depois Groq) | Plano B de extração | Só devolve índices de links; o código verifica domínio e título. Orçamento diário e cache por hash |
| Perfil mestre (`accounts/profile.py`) | Base da futura candidatura assistida | JSON validado, visível só ao dono (`/edge/owner.json`) |

Comandos: `python -m jobfinder render status|run`, `python -m jobfinder llm test|usage`. O painel interno tem a aba **IA e crescimento** (`/api/v1/dashboard/ai`) com chamadas exatas de hoje contra o teto diário, restante, tokens e erros por provedor, últimos 7 dias, desempenho do job noturno e de onde vieram as vagas e boards das últimas 24h. Detalhes na [ADR-0006](docs/adr/0006-nightly-render-and-llm-extraction.md). Fluxo da rodada: abre cada empresa pendente no Chromium → procura links de ATS conhecidos e vagas (JSON-LD, links do próprio domínio) → só se nada for achado, consulta a IA (com teto diário e cache por hash do conteúdo) → o código aceita um link apenas se for do mesmo site e o título bater com o texto do link → grava no pseudo-ATS `rendered`, que **nunca encerra vagas** por falha de renderização. As chaves ficam em `/edge/llm.json`, fora do git.

### Coleta

| Técnica | Onde |
|---|---|
| **APIs públicas JSON** de ATS (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee) | `jobfinder/ingestion/ats/adapters.py` |
| **Página pública da empresa** com dados embutidos em `__NEXT_DATA__` (Gupy, `robots.txt` permite a raiz) | `ats.fetch_gupy` |
| **JSON-LD `JobPosting`** em páginas próprias de carreira | `jobfinder/ingestion/discovery.py` (`extract_native`) |
| **Fila persistente** com lease recuperável, retry com backoff exponencial e `Retry-After` | `jobfinder/ingestion/queue.py` |
| **Limite por host** (1 req/s), timeout de 20 s, limite de resposta (5 MB; 25 MB para ATS) | `jobfinder/infra/http_client.py` (`Client`) |
| **Proteção SSRF**: HTTPS obrigatório, sem IP direto, sem porta fora de 443, DNS público validado, sem redirecionamento entre domínios | `jobfinder/infra/http_client.py` (`DiscoveryClient`) |

### Front-end

**React 19 + TypeScript + Vite + MUI 6 + React Router 7** em `web/`, compilado para `web/dist/` e servido pela própria API (nenhum Node.js em produção; o `Dockerfile` compila em um estágio `node:22-alpine` e copia só o resultado). Há **duas SPAs** com entradas separadas:

| Entrada | Rotas | Conteúdo |
|---|---|---|
| `web/index.html` → `src/main.tsx` | `/`, `/vaga/:id`, `/empresas`, `/sobre`, `/privacidade`, `/entrar`, `/cadastro`, `/recuperar`, `/conta`, `/conta/perfil` | Busca reativa com debounce, layout mestre-detalhe no desktop, filtros `Estado → Cidade`, histórico, comentários, perfil mestre (só dono), tema claro/escuro |
| `web/dashboard.html` → `src/dashboard.tsx` | `/`, `/companies`, `/careers`, `/jobs`, `/boards`, `/queue` e aba **IA e crescimento** | KPIs, distribuição por estado, ciclos recentes, tabelas paginadas, uso da IA contra o teto diário |

O servidor injeta `<title>`, descrição, `canonical`, OpenGraph e **JSON-LD `JobPosting`** em `/vaga/{id}` para buscadores e prévias de link. Cookies só existem para quem cria conta (`jf_session`, `HttpOnly`, `Secure`, `SameSite=Lax`). Respostas HTML levam `Content-Security-Policy` restrito (`script-src 'self'`; o domínio do Turnstile só é liberado quando ele está ligado), `X-Frame-Options: DENY`, `nosniff` e `Referrer-Policy: same-origin`; respostas JSON usam `default-src 'none'`. Texto de usuário é sempre escapado pelo React.

### Infraestrutura

| Tecnologia | Papel |
|---|---|
| **Docker** + **Docker Compose** (perfis `tunnel` e `ci`) | Todo o sistema roda em containers; build multi-stage (`web-build` → `app` → `render`); dados em volumes nomeados |
| **Caddy 2** (`caddy:2-alpine`) | Proxy reverso: roteia por hostname e aplica `basic_auth` (hash bcrypt) |
| **Cloudflare Tunnel** (`cloudflared`) | Publica o serviço sem abrir porta no roteador; DNS gerenciado pelo Cloudflare |
| **GitHub Actions** + **runner self-hosted em container** | Deploy automático a cada push na `main` |
| Legado: **systemd** (`deploy/install.sh` + units) | Instalação direta em Linux, sem Docker (VPS) |

### Qualidade

`unittest` (**138 testes**, ~9 s; boa parte é o hash scrypt dos testes de conta), com cliente HTTP falso para simular APIs, redes lentas, 404/429/5xx, páginas vazias e HTML malicioso. `tools/check_guardrails.py`, o typecheck do TypeScript e os testes rodam **durante o `docker build`**: imagem que não passa não é gerada. O CI (`ci.yml`) repete a verificação em Python 3.11 e 3.12 e compila a SPA.

---

## Estrutura do repositório

```text
jobfinder/
  __main__.py / paths.py      Ponto de entrada `python -m jobfinder` e caminhos centralizados
  domain/                     Puro: models, ports (Protocol), text, taxonomy, evidence, profile
  infra/                      db (SQLite), http_client (SSRF), rate_limit, llm + llm_ledger,
                              turnstile, mailer, backup
  accounts/                   Contas, sessões, CSRF, histórico, comentários (users.sqlite3); profile (perfil mestre)
  ingestion/                  Único gravador de jobfinder.sqlite3
    ats/                      adapters.py (ADAPTERS) e sync.py (frescor, sondagem)
    catalog.py                Orquestra o ciclo do catálogo
    discovery.py              Descoberta company-first e JSON-LD
    directories.py            Parsers de diretórios setoriais
    queue.py                  Fila persistente com leases
    rendering.py              Núcleo do job noturno (política SSRF do navegador, pseudo-ATS rendered)
    ai_extract.py             Extração por IA, sempre verificada pelo código
    legacy_greenhouse.py      Coletor Greenhouse legado (v0.1)
  api/                        FastAPI (única camada com dependências externas, junto de cli/)
    public/                   app, jobs, auth, account, profile, queries (site + /api/v1)
    dashboard/                app, routes, queries, ai_queries (painel interno)
    security.py seo.py schemas.py   CSP/CSRF/cookies, injeção de meta tags/JSON-LD/sitemap, modelos Pydantic
  cli/                        site, catalog, dashboard, render (+ render_browser/Chromium), llm,
                              backup, moderate, discover, legacy-scan

web/                          Front-end React (index.html, dashboard.html, src/features/*, src/theme, src/api)
config/                       discovery_sources.json, ats_seeds.json, companies.json
assets/                       brand.svg
docs/                         ARCHITECTURE, DOMAIN-MODEL, GUARDRAILS, ROADMAP, DESIGN-SYSTEM, adr/
tools/                        check_guardrails.py, probe_seeds.py, visual_check.py
tests/                        Unitários, API (TestClient), render e guardrails

AGENTS.md                     Contrato arquitetural para engenheiros e agentes de IA
CONTRIBUTING.md  CHANGELOG.md  pyproject.toml   Contribuição, versões e metadados do pacote
Dockerfile                    Multi-stage: web-build → base → app (guardrails + testes) → render-deps/render (Chromium)
docker-compose.yml            catalog · vagas · cnpj · dashboard · site · render · backup · auth(Caddy) · cloudflared · runner
.github/workflows/            ci.yml (PRs e pushes) e deploy.yml (push na main, runner self-hosted)
deploy/                       forward.py, templates Caddy/cloudflared, runner de CI, units systemd
```

Detalhes em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DOMAIN-MODEL.md](docs/DOMAIN-MODEL.md), [docs/GUARDRAILS.md](docs/GUARDRAILS.md) e [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Como a coleta funciona

O serviço `python -m jobfinder catalog run` executa **ciclos** em sequência (só espera 15 min quando não há nada a fazer). Cada ciclo faz, nesta ordem:

No servidor, a releitura de quadros e a sondagem rodam à parte, no container `vagas` (`jobfinder catalog vagas`), e o `catalog` usa `--boards 0 --probes 0`.

1. **Diretórios de empresas** (`--tasks`, padrão 20): consome a fila de tarefas dos adaptadores de associações (`member_links`, `member_table`, `heading_members`, `acate_profiles`). Só importa links **explicitamente rotulados** como site do associado; nunca todos os links da página.
2. **Visita a empresas** (`--visits`, padrão 30): abre o site institucional, procura links de carreira (`trabalhe conosco`, `careers`, `vagas`…) dentro do domínio e em ATS conhecidos, e extrai vagas `JobPosting` em JSON-LD.
3. **Sincronização de vagas por ATS** (`--boards`, padrão 40): relê os boards vencidos (a cada 6 h), grava novas vagas e encerra as que sumiram.
4. **Sondagem de boards** (`--probes`, padrão 25): para empresas do catálogo ainda não testadas, tenta slugs prováveis (domínio, nome compacto, nome com hífen) em cada ATS. Só aceita o board se o slug for idêntico ao rótulo do domínio **ou** as URLs das vagas apontarem para o domínio da empresa; isso evita confundir homônimos (ex.: "Arco" educação × "ARCO" construtora). Reteste após 30 dias.

Boards chegam por três origens: `seed` (`ats_seeds.json`), `career_page` (link encontrado no site da empresa) e `probe` (sondagem).

### ATS suportados

| ATS | Fonte | Observação |
|---|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{b}/jobs` | API oficial documentada |
| Lever | `api.lever.co/v0/postings/{b}?mode=json` | Traz data de criação e modalidade |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{b}` | Ignora vagas não listadas |
| SmartRecruiters | `api.smartrecruiters.com/v1/companies/{b}/postings` | Paginação de 100 |
| Workable | `apply.workable.com/api/v1/widget/accounts/{b}` | |
| Recruitee | `{b}.recruitee.com/api/offers/` | Só ofertas publicadas |
| Gupy | `{b}.gupy.io/` (página pública) | Dados em `__NEXT_DATA__`; "banco de talentos" é descartado |
| InHire | `api.inhire.app/job-posts/public/pages` (cabeçalho `x-tenant`) | O rótulo do host (`{b}.inhire.app`) é resolvido para o tenant; páginas-irmãs do grupo entram na mesma leitura |
| Sólides | `apigw.solides.com.br/jobs/v3/home/vacancy?slug={b}` | Paginada; só vagas "em andamento" e não ocultas |
| TOTVS | `atracaodetalentos.totvs.app/{b}` (página pública) | Todas as vagas no HTML; empresas novas vêm do portal `novotrampo.com.br` |

Adicionar um ATS = uma função `fetch_<nome>(client, board)` que devolve vagas normalizadas, uma linha em `ADAPTERS` e testes com payload de exemplo.

### Empresas a partir dos dados abertos do CNPJ

O container `cnpj` confere uma vez por dia se a Receita Federal publicou um mês novo, baixa a carga (cerca de 7 GB, guardados no volume) e cadastra as empresas ativas do país com CNAE principal de tecnologia. O site vem do domínio do e-mail cadastrado (provedores gratuitos, contabilidades e domínios repetidos ficam de fora; o e-mail não é guardado). As maiores são visitadas primeiro, e metade de cada rodada fica para revisitas. Manualmente: `python -m jobfinder cnpj --apply` (país) ou `--uf BA --output cnpj_BA.csv` (só relatório de um estado).

---

## Frescor das vagas

A decisão de atualizar, reabrir ou encerrar uma vaga usa o resultado observado no board, e não uma estimativa baseada em sua idade.

```mermaid
flowchart TD
    A["Board disponível para nova coleta"] --> B{"Leitura bem-sucedida?"}
    B -->|Sim| C{"Listagem vazia com vagas abertas anteriores?"}
    B -->|Não| F{"Board marcado como gone?"}
    F -->|Não| R["Registrar erro e reagendar"]
    F -->|Sim| X["Encerrar vagas do board e reagendar"]
    C -->|Não| U["Normalizar, inserir, atualizar e reabrir vagas"]
    C -->|Sim| E{"Atingiu três leituras vazias?"}
    E -->|Não| W["Preservar registros e agendar nova leitura"]
    E -->|Sim| X
    U --> M["Encerrar ausentes na listagem válida"]
    M --> N["Registrar verificação e agendar coleta"]
    N --> V["Busca exibe apenas vagas abertas e recentes"]
```

O ciclo acima retrata o comportamento de `ats.scan_board`; falhas comuns não encerram vagas automaticamente. A disponibilidade real deve ser confirmada na origem.

| Regra | Valor |
|---|---|
| Releitura de cada board | **6 h** (24 h se a listagem vier vazia) |
| Vaga encerrada | Só quando a listagem foi lida **com sucesso** e a vaga não aparece mais |
| Listagem vazia com vagas abertas | Exige **3 leituras seguidas** antes de encerrar (proteção contra resposta degradada) |
| Falha de rede, timeout, HTTP 5xx, JSON inválido | **Nunca encerra**; marca o board como `error` e reagenda com backoff (até 24 h) |
| HTTP 429/503 | Espera mínima de 30 min no ATS; a fila de descoberta também trata `Retry-After` |
| Board com 404/410 | Erro inicial; `gone` quando o contador acumulado de falhas chega a dois (vagas encerradas, nova tentativa em 7 dias) |
| Vaga que volta | Reaberta (`closed_at` limpo) |
| Visibilidade no site | Só vagas **vistas nos últimos 3 dias** |
| Selo **Nova** | Vaga surgida **depois** da 1ª leitura da empresa e há menos de 48 h (leituras iniciais não inflam o selo) |

Cada vaga guarda `posted_at` (quando a fonte informa), `first_seen`, `last_seen` e `closed_at`. O site exibe "Publicada em …" ou, na falta, "Vista pela 1ª vez há …", e sempre "Verificada há …".

---

## Modelo de dados

SQLite único (`/var/lib/jobfinder/jobfinder.sqlite3` no container). Migração por `CREATE TABLE IF NOT EXISTS` a cada inicialização, sem apagar dados.

| Tabela | Conteúdo |
|---|---|
| `companies`, `company_evidence` | Empresas candidatas, domínio, setor e **de onde** vieram (rastreabilidade) |
| `company_leads` | Perfis de diretórios ainda sem site verificável (revisão) |
| `catalog_tasks`, `catalog_events`, `catalog_cycles` | Fila persistente com lease, histórico de execuções e ciclos |
| `career_sources`, `observations`, `discovery_runs` | Páginas de carreira detectadas e log de cada visita |
| `native_jobs` | Vagas de páginas próprias (JSON-LD), com estado conservador |
| `ats_boards` | Boards monitorados: estado (`new/active/empty/error/gone`), última leitura, falhas, origem |
| **`postings`** | **Vagas normalizadas**: empresa, título, local, país, modalidade, área, nível, tags, datas, status, texto de busca sem acento |
| `ats_probes` | Controle da sondagem de boards por empresa |

| `jobs`, `scans` | Histórico do coletor Greenhouse legado (v0.1) |

Banco **`users.sqlite3`** (somente o container `site` grava): `users`, `sessions` (hash do token), `visits` (histórico com cópia do título/empresa, para sobreviver a vagas removidas), `meta` (segredo CSRF), `comments` (comentários por vaga) e `reports` (denúncias).

`postings` é única por `(ats, board, ext_id)`. O arquivo `.sqlite3` **não é versionado**.

---

## Classificação (taxonomia)

`jobfinder/domain/taxonomy.py` (sem rede, sem IA) transforma título/departamento/local em campos filtráveis:

- **É tecnologia?** Lista de termos PT/EN (software, dados, IA, cloud, SRE, QA, segurança, arquitetura…) com **exclusões** (engenharia civil/mecânica, recrutamento, jurídico, comercial técnico como *Sales/Field/Customer/Solutions Engineer*, "Gerente de Negócios", banco de talentos). O departamento só ajuda em títulos genéricos ("Especialista") e nunca em áreas comerciais.
- **Área:** Back-end, Front-end, Full stack, Mobile, Dados, IA/ML, DevOps/SRE/Cloud, Segurança, QA, Arquitetura, Liderança técnica, Outras.
- **Nível:** Estágio, Júnior, Pleno, Sênior, Staff/Especialista, Líder/Gestão (reconhece `Sr.`, `Jr`, `I/II/III`, `Pl`…).
- **Modalidade:** remoto, híbrido, presencial (por flag da API, tipo de local ou texto).
- **País:** `BR` por país informado, nome de cidade/UF brasileira ou "Brasil"; remoto sem país vira "remoto global".
- **Tags:** Python, Java, .NET, React, AWS, Kubernetes, LLM, Delphi, SAP…

---

## Site público e API

`jobfinder/api/public/` (FastAPI + Pydantic v2 + Uvicorn, porta `18770`) serve a API JSON em `/api/v1/*`, a documentação OpenAPI em `/docs`, `robots.txt`, `sitemap.xml`, `feed.xml` e a SPA compilada de `web/dist/`. O banco de vagas é somente leitura.

| Rota | Descrição |
|---|---|
| `/` | Busca: texto livre (sem acento, todos os termos), área, nível, modalidade, local (Brasil / Exterior / Brasil + remoto sem país / remoto sem país), estado, cidade, período e ordem |
| `/vaga/<id>` | Detalhe com resumo do anúncio, datas, última verificação e botão para a página oficial (`rel="nofollow noopener noreferrer"`); meta tags e JSON-LD injetados no servidor |
| `/empresas`, `/sobre`, `/privacidade` | Empresas com vagas abertas; como funciona e limites; política de privacidade e termos (LGPD) |
| `/api/v1/jobs`, `/api/v1/jobs/{id}` | Lista paginada e detalhe (`q, familia, nivel, modo, pais, uf, cidade, empresa, periodo, ordem, page, page_size`); `/api/vagas` é um alias legado |
| `/api/v1/facets`, `/api/v1/companies` | Contagens para os filtros; empresas com vagas abertas |
| `/feed.xml`, `/sitemap.xml`, `/robots.txt` | Atom das vagas mais recentes (aceita os mesmos filtros), sitemap e robots (bloqueiam `/ir/`, `/api/` e páginas de conta) |
| `/health` | Saúde (consulta o banco) |
| `/api/v1/auth/*` | `me`, `register`, `login`, `recover`, `logout` (contas opcionais; ligadas com `--users-db`) |
| `/api/v1/account/*` | Histórico, exportar (JSON), apelido, excluir conta |
| `/api/v1/jobs/{id}/applied`, `/comments`, `/api/v1/comments/{id}` | Marcar candidatura, comentar, apagar e denunciar comentário |
| `/api/v1/me/profile` | Perfil mestre (somente contas listadas em `--owner-file`; as demais recebem 404) |
| `/ir/<id>` | Redireciona para a vaga oficial e, se logado, registra "abriu no site da empresa" |
| `/sobre-mim` | Redireciona (301) para o repositório; a página pessoal e a foto foram removidas |

### Filtros por estado e cidade

Cada vaga brasileira tem `city`, `city_key` (sem acento) e `uf`, extraídos do texto de localização (`taxonomy.parse_place`: "Campinas, São Paulo, Brasil", "Recife - PE", "Brazil (São Paulo - Hybrid)", "Mairiporã/SP"…). Quando só há a cidade de uma capital ou polo conhecido, a UF é inferida. O filtro **Estado** lista as UFs com contagem; ao escolher uma UF, o filtro **Cidade** lista as cidades daquele estado. Vagas remotas sem cidade não entram nesses filtros. Bancos antigos são migrados automaticamente (`ALTER TABLE` + preenchimento retroativo).

### Contas e histórico (opcional e gratuito)

Navegar e buscar **não exige conta nem cookie**. Quem cria conta ganha:

- **Histórico** das vagas que viu, com marcação "Você já viu" nas listas e se a vaga continua aberta ("Ainda aberta" / "Provavelmente encerrada");
- registro automático de **"abriu no site da empresa"** (o botão passa por `/ir/<id>`);
- botão **"Marquei que me candidatei"**, uma marcação manual do usuário (o JobFinder não tem como saber se houve inscrição);
- **exportar meus dados** (JSON) e **excluir conta** (apaga tudo, definitivamente).

Segurança das contas (`jobfinder/accounts/`, só biblioteca padrão):

| Aspecto | Implementação |
|---|---|
| Senha | scrypt (n=2¹⁴, r=8, p=1), sal aleatório, comparação em tempo constante; mínimo de 6 caracteres, bloqueio de senhas triviais (recomendam-se senhas mais longas); hash fictício para igualar o tempo quando o e-mail não existe |
| Sessão | Token de 256 bits; só o SHA-256 fica no banco; cookie `HttpOnly`, `Secure`, `SameSite=Lax`, 30 dias |
| CSRF | Token HMAC em todo POST (por sessão para logados; assinado e com validade de 6 h para formulários anônimos) + verificação de `Origin`/`Sec-Fetch-Site` |
| Força bruta | Login: 8 tentativas/15 min por e-mail e 15/10 min por IP; cadastro: 10/h por IP; recuperação: 5/h por e-mail e 8/h por IP |
| Recuperação sem e-mail | Código aleatório de 120 bits mostrado **uma única vez**; só o hash é guardado; ao usar, o código gira e as sessões antigas caem |
| Privacidade | Só e-mail, hash da senha, hash do código e histórico. Sem rastreadores. Páginas de usuário nunca são cacheadas (`no-store`, `Vary: Cookie`) |
| Redirecionamento | `next` só aceita caminhos internos (sem `//`, sem URL externa) |

### Comentários e moderação

Só quem está logado e tem **apelido público** comenta (o e-mail nunca aparece). Regras aplicadas no servidor: 3 a 1000 caracteres; links, e-mails e telefones são recusados; sem duplicados; 5 por hora e 20 por dia por conta; quem denunciar não pode ser o autor, e **3 denúncias de pessoas distintas ocultam o comentário** automaticamente. O texto é sempre escapado. Moderação (só pelo operador, fora da web):

```
docker exec jobfinder-site python -m jobfinder moderate --users-db /var/lib/jobfinder/users.sqlite3 list
docker exec jobfinder-site python -m jobfinder moderate --users-db /var/lib/jobfinder/users.sqlite3 hide|show|delete <id>
docker exec jobfinder-site python -m jobfinder moderate --users-db /var/lib/jobfinder/users.sqlite3 ban|unban <e-mail>
```

### Projeto e salvaguardas de carga

O cabeçalho e o rodapé apontam apenas para o [repositório do JobFinder](https://github.com/wilsonsantaluz/JobFinder), sem página ou foto pessoal do autor. O formulário público de contato foi desativado e configurações SMTP antigas no volume não são mais usadas pelo site.

Para proteger a máquina hospedeira com o site público: limite de 120 requisições por minuto por IP (resposta `429` com `Retry-After`); no máximo 48 conexões simultâneas no Uvicorn (`limit_concurrency`; o excedente recebe 503) e `keep-alive` de 15 s; corpo de requisição limitado a 16 KB no Caddy; respostas públicas com `Cache-Control: public, max-age=60` e tudo que é de usuário com `no-store`; container com 384 MB, 1 CPU, 256 processos, disco raiz somente leitura, sem capabilities e logs rotacionados (3 × 10 MB).

### Cloudflare Turnstile (anti-robô no cadastro)

O widget aparece apenas em `/cadastro`, com uma exceção de CSP restrita a essa página (o resto do site continua sem JavaScript); o token é validado no servidor em `challenges.cloudflare.com/turnstile/v0/siteverify`, e falha de rede reprova (fail-closed). As chaves ficam em `/edge/turnstile.json` (`{"sitekey": "...", "secret": "..."}`) no volume `jobfinder-edge`, fora do git; sem o arquivo o Turnstile fica desligado. Para trocar as chaves: grave o arquivo e `docker restart jobfinder-site`.

Limitações assumidas: **o e-mail da conta não é verificado** e não há recuperação por e-mail. Quem perder o código de recuperação perde a conta. Dados em `users.sqlite3`, **separado** do banco de vagas, gravado apenas pelo container `site`.

Proteções gerais: o IP vem de `CF-Connecting-IP` quando `--trust-proxy` está ligado (e nunca de `X-Forwarded-Host`), consultas parametrizadas (nenhuma entrada vira SQL) e `LIKE` com escape de `%` e `_`.

O **painel interno** (`jobfinder/api/dashboard/` + `web/dashboard.html`, porta `18765`) mostra operação: empresas, carreiras, vagas, boards de ATS, fila, ciclos e a aba **IA e crescimento**. É somente leitura e **nunca** deve ser exposto sem autenticação: em produção só o Caddy o publica, com senha.

---

## Executar localmente

### Opção 1 — Python + Node

Requisitos: Python 3.11+, Node 22 e Git. O **core** não precisa de pacotes (só `catalog` e `backup` rodam sem `pip`); a API e os testes de API usam `fastapi`, `uvicorn` e `httpx`.

```bash
# 1. Instalar dependências Python (API e testes)
python -m venv .venv
.venv\Scripts\activate  # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

# 2. Compilar o front-end (portal público + painel interno)
cd web && npm ci && npm run build && cd ..

# 3. Inicializar o catálogo e executar uma rodada de coleta
python -m jobfinder catalog init
python -m jobfinder catalog run --once --visits 0 --probes 0

# 4. Iniciar a API + SPA pública (http://127.0.0.1:18770 e /docs)
python -m jobfinder site --db jobfinder.sqlite3 --port 18770
```

Abra [http://127.0.0.1:18770](http://127.0.0.1:18770). O banco começa vazio e cresce à medida que as fontes são coletadas; a primeira rodada pode demorar. Para manter a descoberta e as vagas atualizadas, execute continuamente:

```bash
python -m jobfinder catalog run --boards 40 --probes 25
```

Outros comandos úteis:

```bash
python -m jobfinder --help
python -m jobfinder catalog status
python -m jobfinder catalog export --output empresas.csv
python -m jobfinder dashboard --db jobfinder.sqlite3
python tools/probe_seeds.py slugs.txt config/ats_seeds.json
```

O painel de desenvolvimento (`python -m jobfinder dashboard`) fica em [http://127.0.0.1:18765](http://127.0.0.1:18765) e não deve ser exposto publicamente. Para trabalhar no front-end com recarga automática, rode `npm run dev` em `web/`. Para testar o job noturno localmente, instale o extra `pip install -e ".[render]"` e `playwright install chromium`, depois `python -m jobfinder render --db jobfinder.sqlite3 run --limit 5`. Para experimentar contas em HTTP local, use `python -m jobfinder site --users-db users.sqlite3 --insecure-cookies` (somente desenvolvimento).

### Opção 2 — Docker Compose

```bash
docker volume create jobfinder-edge
docker compose up -d --build catalog dashboard site
docker compose exec catalog python -m jobfinder catalog --db /var/lib/jobfinder/jobfinder.sqlite3 status
```

O painel fica no loopback do host. Por padrão o site não publica porta no host, pois a produção utiliza proxy e túnel. Para testar a busca no navegador local, crie um arquivo `compose.local.yml` contendo:

```yaml
services:
  site:
    ports:
      - "127.0.0.1:18770:18770"
```

```bash
docker compose -f docker-compose.yml -f compose.local.yml up -d site
```

Abra [http://127.0.0.1:18770](http://127.0.0.1:18770). Não use essa configuração local como publicação direta na internet; contas com cookies seguros exigem HTTPS na configuração de produção.

---

## Testes e guardrails

```bash
python tools/check_guardrails.py
python -m unittest discover -s tests -v
cd web && npm run typecheck && npm run build
```

| Arquivo | Cobre |
|---|---|
| `test_architecture.py` | Execução de todos os guardrails (`tools/check_guardrails.py`), imutabilidade dos modelos, ports `Protocol`, caminhos e CLI unificada |
| `test_ats.py` | Adaptadores, abertura/encerramento/reabertura, falhas que não encerram, listagem vazia, 404, sondagem com verificação de identidade, ciclo integrado |
| `test_taxonomy.py` | Detecção de tecnologia, exclusões, área, nível, modalidade, país, tags |
| `test_site.py` | API real (`TestClient`): filtros, busca sem acento, filtro Exterior, XSS escapado, tentativas de SQL injection, 404/405/429, selo "Nova", vagas velhas ocultas |
| `test_catalog_service.py` | Fila, leases, adaptadores de diretório, retry/backoff |
| `test_discovery.py`, `test_jobfinder.py`, `test_dashboard.py` | Descoberta, SSRF, validação conservadora de página, painel e aba de IA |
| `test_accounts.py`, `test_public_extras.py`, `test_public_ui.py` | Contas, sessões, CSRF, comentários e denúncias, SEO, sitemap, headers |
| `test_rendering.py`, `test_render_cli.py`, `test_ai_extract.py`, `test_llm.py` | Política SSRF do navegador, job noturno, extração por IA verificada, orçamento e cache do LLM |
| `test_profile.py`, `test_backup.py` | Perfil mestre (só dono) e backup do banco de contas |

---

## Produção: containers, túnel e deploy contínuo

### Serviços (`docker-compose.yml`)

| Serviço | Função | Exposição |
|---|---|---|
| `catalog` | Descoberta, ATS e sondagem em ciclos de 15 min (`mem_limit 512m`) | nenhuma |
| `render` | Job noturno: Chromium + IA como plano B, 03:00 de Brasília, até 150 empresas/120 min (`1,5 GB`, 2 CPUs; imagem `jobfinder-render`) | nenhuma |
| `site` | Site público, API e contas (`mem_limit 384m`; escreve `users.sqlite3`) | rede interna do compose |
| `backup` | Backup diário do `users.sqlite3`, retenção de 7 cópias | — |
| `dashboard` | Painel interno + encaminhador TCP | `127.0.0.1:18765` do host |
| `auth` (perfil `tunnel`) | Caddy: roteia por hostname e exige senha | rede interna |
| `cloudflared` (perfil `tunnel`) | Cloudflare Tunnel até o Caddy | saída para a Cloudflare |
| `runner` (perfil `ci`) | Runner self-hosted do GitHub Actions | usa o Docker do host |

Volumes: `jobfinder-data` (SQLite), `jobfinder-edge` (Caddyfile, credencial do túnel, `turnstile.json`, `owner.json` e `llm.json`; **fora do git**), `jobfinder-runner` (credencial do runner).

### Roteamento (Cloudflare Tunnel + Caddy)

| Hostname | Destino | Acesso |
|---|---|---|
| `jobfinder.wrluz.com` | `site` | Público |
| `jobfinder-admin.wrluz.com` | `dashboard` | Sempre com senha |

Modelos sem segredos em `deploy/edge/`. O túnel é criado com `cloudflared tunnel login/create/route dns` (não exige Zero Trust).

### Deploy automático

`.github/workflows/deploy.yml` roda **somente em push na `main`** (nunca em pull request), no runner `[self-hosted, jobfinder]`:

1. `docker compose build` — compila a SPA, roda `check_guardrails`, o typecheck e os testes dentro do build;
2. `docker compose up -d catalog vagas cnpj dashboard site backup render` — recria só o que mudou, **preservando o volume do SQLite**;
3. Health check de painel e site (até 90 s); falha com logs se não responderem.

Os serviços de borda (`auth`, `cloudflared`) e o próprio runner não são recriados pelo deploy.

> **Atenção ao self-hosting:** o runner acessa o Docker do host (`docker.sock`). Proteja a branch principal, restrinja quem pode mesclar alterações e não execute código ou workflows de contribuições não confiáveis nesse runner. Prefira um ambiente isolado para deployments, especialmente em repositórios públicos.

### Instalação alternativa sem Docker (Linux/systemd)

`deploy/install.sh` instala em `/opt/jobfinder` e `/var/lib/jobfinder`, cria o usuário `jobfinder`, executa os testes e instala duas units. Ver [deploy/README.md](deploy/README.md). Requer Python 3.11+.

### Backup

**Automático:** o serviço `backup` copia o `users.sqlite3` a cada 24 h (e ao subir), verifica a cópia com `integrity_check` e mantém os **7 mais recentes** em `C:\JobFinderBackups` no Windows (`users-AAAAMMDD-HHMMSS.sqlite3`). Falha aparece em `docker logs jobfinder-backup`. A pasta fica no mesmo disco da máquina: copie-a periodicamente para outro disco ou nuvem. **Restaurar:** pare o `site` (`docker stop jobfinder-site`), copie o arquivo escolhido sobre `/var/lib/jobfinder/users.sqlite3` (apague antes os `-wal` e `-shm` desse banco) e suba o `site` de novo.

Manualmente, o que guardar: `jobfinder.sqlite3` (vagas, reconstruível pela coleta) e **`users.sqlite3` (contas e histórico, insubstituível)**. Não copie apenas o arquivo `.sqlite3` com o WAL ativo. Use a API de backup do SQLite:

```bash
docker compose exec site python -c "import sqlite3;s=sqlite3.connect('/var/lib/jobfinder/users.sqlite3');d=sqlite3.connect('/var/lib/jobfinder/users.backup.sqlite3');s.backup(d)"
docker compose exec catalog python -c "import sqlite3;s=sqlite3.connect('/var/lib/jobfinder/jobfinder.sqlite3');d=sqlite3.connect('/var/lib/jobfinder/jobfinder.backup.sqlite3');s.backup(d)"
```

---

## Segurança e conformidade de coleta

- **robots.txt** respeitado em páginas HTML; APIs públicas documentadas são consultadas sem contornar nenhum controle. Nenhum CAPTCHA, login ou bloqueio é contornado.
- **Rate limit por host** (1 req/s) e backoff em 429/503. User-Agent identificado (`JobFinder/0.2 (+https://jobfinder.wrluz.com; job search crawler)`).
- **SSRF**: só HTTPS na porta 443, sem IP literal, sem domínios locais, DNS validado como público a cada requisição, redirecionamento apenas dentro do mesmo domínio.
- **IA e privacidade:** só texto público de páginas de carreira é enviado ao provedor de IA; dados de usuários e o perfil mestre nunca são. O código descarta qualquer link sugerido que não seja do mesmo site da empresa.
- **Nenhuma candidatura é enviada**; consultar vagas não exige dados pessoais. A conta opcional possui banco próprio e controles específicos de privacidade.
- Painel e site consultam o catálogo em modo somente leitura; o painel exige autenticação via proxy. Segredos de implantação ficam fora do repositório.
- Domínios antes bloqueados (Gupy, Solides, BairesDev, Jobol) foram liberados por decisão do proprietário (2026-12-23); as mesmas regras de `robots.txt` e limite de acesso valem para todos.
- Estar listada **não prova** que a empresa ainda contrata. O site informa a data da última verificação e orienta a confirmar na página oficial.

---

## Limitações conhecidas e roteiro

| Item | Situação |
|---|---|
| Sites próprios que dependem de JavaScript | Suportados pelo job noturno (`render`, Playwright + LLM como plano B); cobertura depende de a página listar vagas com links do próprio domínio |
| Outros ATS (Teamtailor, Pinpoint, BambooHR, Workday…) | Sem API pública simples; entram sob demanda via novo adaptador |
| SAP SuccessFactors | Não suportado: o `robots.txt` do `career5.successfactors.eu` proíbe toda coleta (`Disallow: /`) |
| Kenoby, Pandapé | Não suportados: o domínio do Kenoby não resolve mais e o Pandapé não expõe página pública de empresa verificável |
| InHire: duas etiquetas do mesmo tenant (ex.: `integra` e `banni`) | Se ambas virarem boards, as vagas duplicam; hoje o tenant não é a chave do board |
| Sondagem de boards por nome de empresa | Lenta e conservadora; hoje a cobertura vem sobretudo das sementes e dos links de carreira |
| Descrição completa da vaga | Guarda só um resumo (até 3.000 caracteres) quando a fonte entrega |
| Verificação de e-mail e recuperação por e-mail | Não implementadas; a recuperação usa código |
| Alertas por e-mail e favoritos | Planejados |
| Perfil mestre, currículo sob medida e candidatura assistida | O perfil mestre existe (somente dono); currículo e candidatura assistida (que para antes de enviar) ainda não foram implementados |
| Cobertura de empresas e fontes | Em expansão; não representa a totalidade das vagas do mercado |

---

## Como contribuir

Você não precisa conhecer toda a arquitetura para colaborar. Há tarefas de dados, Python, integração, documentação, acessibilidade e experiência de uso.

| Interesse | Onde começar |
|---|---|
| Sugerir uma empresa ou diretório | [Abra uma issue](https://github.com/wilsonsantaluz/JobFinder/issues) com nome, site institucional e URL da página de carreiras, quando conhecida. |
| Adicionar uma fonte de vagas | Consulte `config/discovery_sources.json`, `config/ats_seeds.json`, `jobfinder/ingestion/discovery.py` e `jobfinder/ingestion/ats/`. |
| Melhorar a classificação | Atualize `jobfinder/domain/taxonomy.py` com exemplos reais e casos positivos e negativos em `tests/test_taxonomy.py`. |
| Melhorar a busca e a interface | Consulte `jobfinder/api/public/`, `web/src/features/` e os testes de API. |
| Relatar dados incorretos | Inclua a URL original e o comportamento observado; não compartilhe dados pessoais. |

Fluxo sugerido:

1. Abra uma issue para discutir a alteração, principalmente novos coletores.
2. Faça um fork e crie uma branch para trabalhar na sua contribuição.
3. Preserve a coleta respeitosa, a rastreabilidade das fontes e o comportamento conservador em falhas.
4. Execute `python -m unittest discover -s tests -v`.
5. Envie um pull request com uma descrição objetiva, os testes relevantes e as limitações conhecidas.

Evite adicionar dependências sem discutir a necessidade. Não envie credenciais, arquivos de bancos SQLite, registros de usuários nem dados pessoais em issues ou pull requests.

---

## Histórico de versões

| Versão | Entrega |
|---|---|
| v0.1 | Coletor Greenhouse com validação conservadora de formulário e histórico SQLite |
| v0.2 | Descoberta *company-first*: catálogo SQLite, evidências, JSON-LD |
| v0.3 | Serviço contínuo com fila, leases e adaptadores ACATE/ASSESPRO-BA |
| v0.4 | Painel somente leitura, fonte ABRAMAN, instalação via systemd |
| v0.5 | Busca pública de vagas de tecnologia: 7 ATS, taxonomia, frescor, site e API, containers, túnel Cloudflare e deploy contínuo |
| v0.6 | Contas gratuitas e histórico de vagas, filtros por estado e cidade, páginas de privacidade, exportação e exclusão de dados |
| v0.7 | Comentários por vaga, moderação por CLI e Cloudflare Turnstile no cadastro |
| v1.0 | Refatoração: API FastAPI (`/api/v1`) e front-end React + MUI (portal e painel), build multi-stage, guardrails reforçados |
| v1.1 | Job noturno com Chromium e IA como plano B, aba **IA e crescimento**, adaptadores InHire e Sólides, filtro Exterior, perfil mestre do dono |

Documentos de apoio: [AGENTS.md](AGENTS.md) (contrato arquitetural), [CONTRIBUTING.md](CONTRIBUTING.md) (como contribuir), [CHANGELOG.md](CHANGELOG.md) (versões), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DOMAIN-MODEL.md](docs/DOMAIN-MODEL.md), [docs/GUARDRAILS.md](docs/GUARDRAILS.md), [docs/ROADMAP.md](docs/ROADMAP.md), [docs/adr/](docs/adr/README.md), [docs/DESIGN-SYSTEM.md](docs/DESIGN-SYSTEM.md), [deploy/README.md](deploy/README.md) e [docs/CODEX_PROMPT.md](docs/CODEX_PROMPT.md).
