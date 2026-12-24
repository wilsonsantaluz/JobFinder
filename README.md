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

O JobFinder é um projeto independente, em evolução, com código disponível neste repositório. A implementação privilegia simplicidade: Python 3.12, somente biblioteca padrão, SQLite, HTML/CSS renderizados no servidor, containers e automação de deploy. Não utiliza LLM para decidir se uma vaga existe ou para classificar os anúncios.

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
10. [Testes](#testes)
11. [Produção: containers, túnel e deploy contínuo](#produção-containers-túnel-e-deploy-contínuo)
12. [Segurança e conformidade de coleta](#segurança-e-conformidade-de-coleta)
13. [Limitações conhecidas e roteiro](#limitações-conhecidas-e-roteiro)
14. [Como contribuir](#como-contribuir)
15. [Histórico de versões](#histórico-de-versões)

---

## Arquitetura

O fluxo separa a expansão do catálogo de empregadores da atualização das vagas e da consulta pública.

```mermaid
flowchart LR
    subgraph sources["Fontes oficiais e diretórios"]
        D["Diretórios de empresas"]
        S["Sites institucionais e páginas de carreira"]
        A["ATS: APIs e páginas públicas"]
    end
    subgraph ingestion["Serviço de catálogo"]
        Q["Fila persistente"]
        DISC["Descoberta de empresas e carreiras"]
        ATS["Adaptadores de ATS"]
        TAX["Normalização e classificação"]
        Q --> DISC --> ATS --> TAX
    end
    DB[("SQLite — catálogo de vagas")]
    USERS[("SQLite — contas e histórico")]
    subgraph presentation["Serviços de consulta"]
        SITE["Site público / API / Atom"]
        DASH["Painel de operação"]
    end
    D --> Q
    S --> DISC
    A --> ATS
    DISC --> DB
    TAX --> DB
    DB -->|Somente leitura| SITE
    DB -->|Somente leitura| DASH
    USERS <-->|Leitura e gravação| SITE
    SITE --> PROXY["Proxy reverso"]
    DASH -->|Acesso restrito| PROXY
    PROXY --> TUNNEL["Cloudflare Tunnel"]
    TUNNEL --> WEB["Navegador"]
```

Três ideias de projeto sustentam o resto:

1. **Empresa primeiro, vaga depois.** Primeiro se descobre quem são os empregadores (diretórios setoriais), depois onde eles publicam vagas (página de carreira → ATS), e só então se coletam as vagas pela fonte oficial.
2. **Escrita isolada por responsabilidade.** Apenas `catalog` escreve no banco de vagas; site e painel consultam esse banco em modo somente leitura (`mode=ro` + `PRAGMA query_only`). O site pode gravar contas e histórico em um SQLite separado.
3. **Determinismo.** Toda classificação é feita por regras e expressões regulares testadas. Não há IA decidindo se uma vaga existe, está aberta ou é de tecnologia.

---

## Tecnologias

### Linguagem e persistência

| Tecnologia | Uso | Por quê |
|---|---|---|
| **Python 3.12** (imagem `python:3.12-slim`; código compatível com 3.11+) | Todo o back-end | Zero dependências: `urllib`, `http.server`, `sqlite3`, `html.parser`, `re`, `unittest` |
| **SQLite** em modo **WAL** | Catálogo, fila, vagas, histórico | Um arquivo, transações ACID, leitura concorrente enquanto o crawler grava |
| `http.server.ThreadingHTTPServer` | Site público e painel | Superfície mínima; sem framework para atualizar ou corrigir |
| `html.parser.HTMLParser` | Extração de links, tabelas, JSON-LD e `__NEXT_DATA__` | Parsing tolerante sem BeautifulSoup |
| `urllib.robotparser` | Respeito ao `robots.txt` | Biblioteca padrão |

### Renderização noturna e IA

| Tecnologia | Uso | Por quê |
|---|---|---|
| **Playwright + Chromium headless** | Job `render`, 1x/dia (03:00 BRT), em container próprio | Lê páginas de carreira montadas com JavaScript; isolado em `jobfinder/cli/render_browser.py` |
| `RequestPolicy` | SSRF no navegador | HTTPS/443, DNS público e bloqueio de imagem/mídia/fonte em cada requisição |
| **LLM via API OpenAI-compatível** (DeepSeek, depois Groq) | Plano B de extração | Só devolve índices de links; o código verifica domínio e título. Orçamento diário e cache por hash |
| Perfil mestre (`accounts/profile.py`) | Base da futura candidatura assistida | JSON validado, visível só ao dono (`/edge/owner.json`) |

Comandos: `python -m jobfinder render status|run`, `python -m jobfinder llm test|usage`. O painel interno tem a aba **IA e crescimento** (`/api/v1/dashboard/ai`) com chamadas exatas de hoje contra o teto diário, restante, tokens e erros por provedor, últimos 7 dias, desempenho do job noturno e de onde vieram as vagas e boards das últimas 24h. Detalhes na [ADR-0006](docs/adr/0006-nightly-render-and-llm-extraction.md).

### Coleta

| Técnica | Onde |
|---|---|
| **APIs públicas JSON** de ATS (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee) | `jobfinder/ingestion/ats/adapters.py` |
| **Página pública da empresa** com dados embutidos em `__NEXT_DATA__` (Gupy, `robots.txt` permite a raiz) | `ats.fetch_gupy` |
| **JSON-LD `JobPosting`** em páginas próprias de carreira | `jobfinder/ingestion/discovery.py` (`extract_native`) |
| **Fila persistente** com lease recuperável, retry com backoff exponencial e `Retry-After` | `jobfinder/ingestion/queue.py` |
| **Limite por host** (1 req/s), timeout de 20 s, limite de resposta (5 MB; 25 MB para ATS) | `jobfinder/infra/http_client.py` (`Client`) |
| **Proteção SSRF**: HTTPS obrigatório, sem IP direto, sem porta fora de 443, DNS público validado, sem redirecionamento entre domínios | `jobfinder/infra/http_client.py` (`DiscoveryClient`) |

### Front-end público

HTML renderizado no servidor + **CSS puro** (`jobfinder/web/static/site.css`, tema claro/escuro automático via `prefers-color-scheme`). Sem JavaScript na busca; o Turnstile opcional usa JavaScript no cadastro. Sem cookies para visitantes anônimos e sem rastreadores. Cabeçalhos de segurança em toda resposta (`Content-Security-Policy: default-src 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`). Saída 100% escapada.

### Infraestrutura

| Tecnologia | Papel |
|---|---|
| **Docker** + **Docker Compose** (perfis `tunnel` e `ci`) | Todo o sistema roda em containers; dados em volumes nomeados |
| **Caddy 2** (`caddy:2-alpine`) | Proxy reverso: roteia por hostname e aplica `basic_auth` (hash bcrypt) |
| **Cloudflare Tunnel** (`cloudflared`) | Publica o serviço sem abrir porta no roteador; DNS gerenciado pelo Cloudflare |
| **GitHub Actions** + **runner self-hosted em container** | Deploy automático a cada push na `main` |
| Legado: **systemd** (`deploy/install.sh` + units) | Instalação direta em Linux, sem Docker (VPS) |

### Qualidade

`unittest` (138 testes, execução em ~10 s; a maior parte é o hash scrypt dos testes de conta), com cliente HTTP falso para simular APIs, redes lentas, 404/429/5xx, páginas vazias e HTML malicioso. Os testes rodam **durante o `docker build`**: imagem que não passa nos testes não é gerada.

---

## Estrutura do repositório

```text
jobfinder/
  __init__.py / __main__.py   Versão e ponto de entrada `python -m jobfinder`
  paths.py                    Caminhos centralizados (config, assets, static)
  domain/                     Domínio puro: text.py, taxonomy.py, evidence.py
  infra/                      SQLite, HTTP/SSRF, rate limit/cache, mailer, backup
  accounts/                   Contas, sessões, CSRF, histórico e comentários (users.sqlite3)
  ingestion/                  Único gravador de jobfinder.sqlite3
    ats/                      Adaptadores ATS e sincronização/frescor
    directories.py            Parsers de diretórios setoriais
    discovery.py              Descoberta company-first e JSON-LD
    queue.py                  Fila persistente SQLite com leases
    catalog.py                Orquestração do ciclo de catálogo
    legacy_greenhouse.py      Coletor Greenhouse legado (v0.1)
  web/                        Apresentação HTTP somente leitura
    server.py                 BoundedServer e utilitários HTTP
    static/                   site.css, dashboard.css
    public/                   Site público, API JSON, Atom, Turnstile
    dashboard/                Painel interno de operação
  cli/                        Subcomandos: site, catalog, dashboard, backup, moderate, discover, legacy-scan

config/                       discovery_sources.json, ats_seeds.json, companies.json
assets/                       brand.svg
docs/                         ARCHITECTURE.md, DOMAIN-MODEL.md, GUARDRAILS.md, ROADMAP.md, DESIGN-SYSTEM.md, adr/, CODEX_PROMPT.md
tools/                        check_guardrails.py, probe_seeds.py, visual_check.py
tests/                        Testes unitários, integração HTTP e verificação de guardrails

AGENTS.md                     Contrato arquitetural para engenheiros e agentes de IA
CONTRIBUTING.md               Guia de contribuição e fluxo de PRs/ADRs
CHANGELOG.md                  Histórico estruturado de versões
pyproject.toml                Metadados do pacote e console script `jobfinder`
Dockerfile                    Imagem única (guardrails + testes no build)
docker-compose.yml            catalog · dashboard · site · backup · auth(Caddy) · cloudflared · runner
.github/workflows/ci.yml      CI em pull requests e pushes (Python 3.11 e 3.12)
.github/workflows/deploy.yml  Deploy contínuo
deploy/                       forward.py, templates Caddy/cloudflared, runner CI, units systemd
```

Detalhes em [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DOMAIN-MODEL.md](docs/DOMAIN-MODEL.md), [docs/GUARDRAILS.md](docs/GUARDRAILS.md) e [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Como a coleta funciona

O serviço `python -m jobfinder catalog run` executa **ciclos** (padrão: a cada 15 min). Cada ciclo faz, nesta ordem:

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

Adicionar um ATS = uma função `fetch_<nome>(client, board)` que devolve vagas normalizadas, uma linha em `ADAPTERS` e testes com payload de exemplo.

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

`jobfinder/api/` (FastAPI + Pydantic v2 + Uvicorn, porta `18770`) servindo `/api/v1/*`, OpenAPI (`/docs`), alias `/api/vagas`, `robots.txt`, `sitemap.xml`, `feed.xml` e a SPA compilada em `web/dist/` (React 19 + TypeScript + Vite + MUI) com injeção server-side de meta tags OpenGraph e `JSON-LD JobPosting` em `/vaga/{id}`. O banco de vagas é somente leitura.

| Rota | Descrição |
|---|---|
| `/` | Busca: texto livre (sem acento, todos os termos), área, nível, modalidade, local (Brasil / Exterior / Brasil + remoto global / remoto global), período, ordem |
| `/vaga/<id>` | Detalhe, resumo do anúncio, datas, última verificação e botão para a página oficial (`rel="nofollow noopener noreferrer"`) |
| `/empresas` | Empresas com vagas abertas |
| `/sobre` | Como funciona e limites |
| `/api/vagas` | JSON paginado com os mesmos filtros (`q, familia, nivel, modo, pais, empresa, periodo, ordem, page`) |
| `/feed.xml` | Atom das vagas mais recentes (aceita os mesmos filtros) |
| `/health` | Saúde (consulta o banco) |
| `/cadastro` `/entrar` `/recuperar` `/sair` | Contas (opcional; ligadas com `--users-db`) |
| `/conta` | Histórico de vagas, aba "Candidaturas marcadas", exportar (`/conta/exportar`) e excluir conta |
| `/ir/<id>` | Redireciona para a vaga oficial e, se logado, registra "abriu no site da empresa" |
| `/privacidade` | Política de privacidade e termos (LGPD) |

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

O cabeçalho e o rodapé apontam apenas para o [repositório do JobFinder](https://github.com/wilsonsantaluz/JobFinder), sem página ou foto pessoal do autor. A URL antiga `/sobre-mim` redireciona para o repositório; o formulário público de contato e a rota de imagem foram desativados. Configurações SMTP antigas no volume não são mais utilizadas pelo site.

Para proteger a máquina hospedeira com o site público: limite de 120 requisições por minuto por IP; no máximo 48 conexões simultâneas (excedente recebe 503 imediato) e 15 s de timeout por socket; corpo de requisição limitado (8 KB no app, 16 KB no Caddy); páginas anônimas em cache de 30 s; container com 256 MB, 1 CPU, 256 processos, disco raiz somente leitura, sem capabilities e logs rotacionados (3 × 10 MB). `robots.txt` e `sitemap.xml` orientam buscadores e bloqueiam `/ir/`, `/api/` e as páginas de conta.

### Cloudflare Turnstile (anti-robô no cadastro)

O widget aparece apenas em `/cadastro`, com uma exceção de CSP restrita a essa página (o resto do site continua sem JavaScript); o token é validado no servidor em `challenges.cloudflare.com/turnstile/v0/siteverify`, e falha de rede reprova (fail-closed). As chaves ficam em `/edge/turnstile.json` (`{"sitekey": "...", "secret": "..."}`) no volume `jobfinder-edge`, fora do git; sem o arquivo o Turnstile fica desligado. Para trocar as chaves: grave o arquivo e `docker restart jobfinder-site`.

Limitações assumidas: **o e-mail da conta não é verificado** e não há recuperação por e-mail. Quem perder o código de recuperação perde a conta. Dados em `users.sqlite3`, **separado** do banco de vagas, gravado apenas pelo container `site`.

Proteções gerais: limite de **120 req/min por IP** (usa `CF-Connecting-IP` com `--trust-proxy`), resposta `429` com `Retry-After`, cache em memória de 30 s, consultas parametrizadas (nenhuma entrada vira SQL), `LIKE` com escape de `%` e `_`.

O **painel interno** (`jobfinder/web/dashboard/`, porta `18765`) mostra operação: empresas, carreiras, vagas, boards de ATS, fila e ciclos. Ele **nunca** deve ser exposto sem autenticação.

---

## Executar localmente

### Opção 1 — Python (sem dependências externas)

Requisito: Python 3.11+ e Git. Não é necessário instalar pacotes com `pip`.

```bash
# 1. Instalar dependências Python (API/testes)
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

O painel de desenvolvimento fica em [http://127.0.0.1:18765](http://127.0.0.1:18765) e não deve ser exposto publicamente. Para experimentar contas em HTTP local, use `python -m jobfinder site --users-db users.sqlite3 --insecure-cookies` (somente desenvolvimento).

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
```

| Arquivo | Cobre |
|---|---|
| `test_architecture.py` | Execução de todos os guardrails (`tools/check_guardrails.py`), imutabilidade dos modelos, ports `Protocol`, caminhos e CLI unificada |
| `test_ats.py` | Adaptadores, abertura/encerramento/reabertura, falhas que não encerram, listagem vazia, 404, sondagem com verificação de identidade, ciclo integrado |
| `test_taxonomy.py` | Detecção de tecnologia, exclusões, área, nível, modalidade, país, tags |
| `test_site.py` | Servidor HTTP real: filtros, busca sem acento, XSS escapado, tentativas de SQL injection, 404/405/429, selo "Nova", vagas velhas ocultas |
| `test_catalog_service.py` | Fila, leases, adaptadores de diretório, retry/backoff |
| `test_discovery.py`, `test_jobfinder.py`, `test_dashboard.py` | Descoberta, SSRF, validação conservadora de página, painel |

---

## Produção: containers, túnel e deploy contínuo

### Serviços (`docker-compose.yml`)

| Serviço | Função | Exposição |
|---|---|---|
| `catalog` | Único gravador: descoberta, ATS, sondagem (`mem_limit 512m`) | nenhuma |
| `site` | Site público e contas (`mem_limit 256m`; escreve `users.sqlite3`) | rede interna do compose |
| `backup` | Backup diário do `users.sqlite3`, retenção de 7 cópias | — |
| `dashboard` | Painel interno + encaminhador TCP | `127.0.0.1:18765` do host |
| `auth` (perfil `tunnel`) | Caddy: roteia por hostname e exige senha | rede interna |
| `cloudflared` (perfil `tunnel`) | Cloudflare Tunnel até o Caddy | saída para a Cloudflare |
| `runner` (perfil `ci`) | Runner self-hosted do GitHub Actions | usa o Docker do host |

Volumes: `jobfinder-data` (SQLite), `jobfinder-edge` (Caddyfile, config e credencial do túnel; **fora do git**), `jobfinder-runner` (credencial do runner).

### Roteamento (Cloudflare Tunnel + Caddy)

| Hostname | Destino | Acesso |
|---|---|---|
| `jobfinder.wrluz.com` | `site` | Público |
| `jobfinder-admin.wrluz.com` | `dashboard` | Sempre com senha |

Modelos sem segredos em `deploy/edge/`. O túnel é criado com `cloudflared tunnel login/create/route dns` (não exige Zero Trust).

### Deploy automático

`.github/workflows/deploy.yml` roda **somente em push na `main`** (nunca em pull request), no runner `[self-hosted, jobfinder]`:

1. `docker compose build` — executa os 103 testes dentro do build;
2. `docker compose up -d catalog dashboard site` — recria só o que mudou, **preservando o volume do SQLite**;
3. Health check de painel e site; falha com logs se não responderem.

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
- **Rate limit por host** (1 req/s) e backoff em 429/503. User-Agent identificado (`JobFinder/0.2 (+https://jobfinder.wrluz.com …)`).
- **SSRF**: só HTTPS na porta 443, sem IP literal, sem domínios locais, DNS validado como público a cada requisição, redirecionamento apenas dentro do mesmo domínio.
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
| Alertas por e-mail, favoritos, perfil profissional | Próxima etapa planejada |
| Cobertura de empresas e fontes | Em expansão; não representa a totalidade das vagas do mercado |

---

## Como contribuir

Você não precisa conhecer toda a arquitetura para colaborar. Há tarefas de dados, Python, integração, documentação, acessibilidade e experiência de uso.

| Interesse | Onde começar |
|---|---|
| Sugerir uma empresa ou diretório | [Abra uma issue](https://github.com/wilsonsantaluz/JobFinder/issues) com nome, site institucional e URL da página de carreiras, quando conhecida. |
| Adicionar uma fonte de vagas | Consulte `config/discovery_sources.json`, `config/ats_seeds.json`, `jobfinder/ingestion/discovery.py` e `jobfinder/ingestion/ats/`. |
| Melhorar a classificação | Atualize `jobfinder/domain/taxonomy.py` com exemplos reais e casos positivos e negativos em `tests/test_taxonomy.py`. |
| Melhorar a busca e a interface | Consulte `jobfinder/web/public/`, `jobfinder/web/static/site.css` e os testes HTTP. |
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

Documentos de apoio: [AGENTS.md](AGENTS.md) (contrato arquitetural), [CONTRIBUTING.md](CONTRIBUTING.md) (como contribuir), [CHANGELOG.md](CHANGELOG.md) (versões), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DOMAIN-MODEL.md](docs/DOMAIN-MODEL.md), [docs/GUARDRAILS.md](docs/GUARDRAILS.md), [docs/ROADMAP.md](docs/ROADMAP.md), [docs/adr/](docs/adr/README.md), [docs/DESIGN-SYSTEM.md](docs/DESIGN-SYSTEM.md), [deploy/README.md](deploy/README.md) e [docs/CODEX_PROMPT.md](docs/CODEX_PROMPT.md).
