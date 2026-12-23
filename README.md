# JobFinder

Mecanismo de busca de **vagas de tecnologia** (desenvolvimento, dados, IA, DevOps/SRE, segurança, QA, arquitetura e liderança técnica) que lê diretamente os canais oficiais de contratação das empresas, mantém o frescor das vagas e as expõe em um site público de busca.

> Princípio central: **uma vaga só é "aberta" se a fonte oficial a listou na última leitura bem-sucedida.** Falha de rede, página dinâmica ou lista parcial nunca encerram nem confirmam nada por suposição.

- **Público-alvo:** profissionais de tecnologia que procuram vaga no dia a dia, sob qualquer título (programador, engenheiro de software, arquiteto de IA…).
- **Stack em uma linha:** Python 3.12 (apenas biblioteca padrão) + SQLite + Docker Compose + Caddy + Cloudflare Tunnel + GitHub Actions com runner self-hosted.
- **Dependências externas de runtime:** nenhuma. Nem `pip install`.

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
14. [Histórico de versões](#histórico-de-versões)

---

## Arquitetura

```mermaid
flowchart LR
    subgraph Fontes públicas
      D[Diretórios de empresas<br/>ABFintechs · ACATE · ASSESPRO-BA · ABRAMAN]
      S[Sites das empresas<br/>páginas de carreira]
      A[ATS: Greenhouse · Lever · Ashby<br/>SmartRecruiters · Workable · Recruitee · Gupy]
    end

    subgraph Container catalog
      Q[catalog_service<br/>fila SQLite com lease]
      DISC[company_discovery<br/>descoberta de empresas e carreiras]
      ATS[ats.py<br/>adaptadores · frescor · sondagem]
      TAX[taxonomy.py<br/>classificação]
    end

    DB[(SQLite WAL<br/>volume jobfinder-data)]

    subgraph Leitura
      SITE[publicsite.py<br/>site público e API]
      DASH[dashboard.py<br/>painel interno]
    end

    D --> Q --> DISC --> DB
    S --> DISC
    DISC -->|links de carreira| ATS
    A --> ATS --> TAX --> DB
    DB --> SITE & DASH

    SITE & DASH --> CADDY[Caddy<br/>roteamento por host + senha]
    CADDY --> CF[cloudflared<br/>Cloudflare Tunnel]
    CF --> NET((Internet<br/>jobfinder.wrluz.com))
```

Três ideias de projeto sustentam o resto:

1. **Empresa primeiro, vaga depois.** Primeiro se descobre quem são os empregadores (diretórios setoriais), depois onde eles publicam vagas (página de carreira → ATS), e só então se coletam as vagas pela fonte oficial.
2. **Um único gravador.** Apenas o container `catalog` escreve no SQLite. Site e painel abrem o banco em modo somente leitura (`mode=ro` + `PRAGMA query_only`).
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

### Coleta

| Técnica | Onde |
|---|---|
| **APIs públicas JSON** de ATS (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee) | `ats.py` |
| **Página pública da empresa** com dados embutidos em `__NEXT_DATA__` (Gupy, `robots.txt` permite a raiz) | `ats.fetch_gupy` |
| **JSON-LD `JobPosting`** em páginas próprias de carreira | `company_discovery.extract_native` |
| **Fila persistente** com lease recuperável, retry com backoff exponencial e `Retry-After` | `catalog_service.py` |
| **Limite por host** (1 req/s), timeout de 20 s, limite de resposta (5 MB; 25 MB para ATS) | `jobfinder.Client` |
| **Proteção SSRF**: HTTPS obrigatório, sem IP direto, sem porta fora de 443, DNS público validado, sem redirecionamento entre domínios | `company_discovery.DiscoveryClient` |

### Front-end público

HTML renderizado no servidor + **CSS puro** (`site.css`, tema claro/escuro automático via `prefers-color-scheme`). **Sem JavaScript**, sem cookies, sem rastreadores. Cabeçalhos de segurança em toda resposta (`Content-Security-Policy: default-src 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`). Saída 100% escapada.

### Infraestrutura

| Tecnologia | Papel |
|---|---|
| **Docker** + **Docker Compose** (perfis `tunnel` e `ci`) | Todo o sistema roda em containers; dados em volumes nomeados |
| **Caddy 2** (`caddy:2-alpine`) | Proxy reverso: roteia por hostname e aplica `basic_auth` (hash bcrypt) |
| **Cloudflare Tunnel** (`cloudflared`) | Publica o serviço sem abrir porta no roteador; DNS gerenciado pelo Cloudflare |
| **GitHub Actions** + **runner self-hosted em container** | Deploy automático a cada push na `main` |
| Legado: **systemd** (`deploy/install.sh` + units) | Instalação direta em Linux, sem Docker (VPS) |

### Qualidade

`unittest` (100 testes, execução em ~10 s; a maior parte é o hash scrypt dos testes de conta), com cliente HTTP falso para simular APIs, redes lentas, 404/429/5xx, páginas vazias e HTML malicioso. Os testes rodam **durante o `docker build`**: imagem que não passa nos testes não é gerada.

---

## Estrutura do repositório

```
jobfinder.py          Cliente HTTP seguro, validação conservadora de página, coletor Greenhouse legado
company_discovery.py  Descoberta de empresas, links de carreira, JSON-LD, proteção SSRF
catalog_service.py    Serviço contínuo: fila SQLite, adaptadores de diretórios, ciclo (catálogo + vagas)
ats.py                Adaptadores de ATS, frescor/encerramento, sondagem automática de boards
taxonomy.py           Classificação determinística (tecnologia?, área, nível, modalidade, país, tags)
publicsite.py         Site público: busca, filtros por estado/cidade, contas, histórico, API JSON, feed Atom
accounts.py           Contas, apelido, comentários, denúncias, sessões, CSRF, recuperação, histórico (users.sqlite3)
moderate.py           Moderação de comentários pelo operador (CLI via docker exec)
site.css              Estilos do site público
dashboard.py / .css   Painel interno de operação (somente leitura)
discovery_sources.json  Diretórios setoriais e empresas iniciais
ats_seeds.json        57 boards de ATS verificados ao vivo
companies.json        Catálogo inicial do coletor legado

tools/probe_seeds.py  Sonda slugs conhecidos nos ATS e gera ats_seeds.json
tests/                100 testes unitários e de integração

Dockerfile            Imagem única (testes no build)
docker-compose.yml    catalog · dashboard · site · auth(Caddy) · cloudflared · runner
.github/workflows/deploy.yml   Deploy contínuo
deploy/docker/forward.py       Encaminhador TCP do painel dentro do container
deploy/edge/                   Modelos do Caddyfile e do cloudflared (sem segredos)
deploy/runner/                 Imagem do runner self-hosted do GitHub Actions
deploy/install.sh + *.service  Instalação alternativa com systemd (Linux, sem Docker)
```

---

## Como a coleta funciona

O serviço `catalog_service.py run` executa **ciclos** (padrão: a cada 15 min). Cada ciclo faz, nesta ordem:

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

Adicionar um ATS = uma função `fetch_<nome>(client, board)` que devolve vagas normalizadas, uma linha em `ADAPTERS` e testes com payload de exemplo.

---

## Frescor das vagas

| Regra | Valor |
|---|---|
| Releitura de cada board | **6 h** (24 h se a listagem vier vazia) |
| Vaga encerrada | Só quando a listagem foi lida **com sucesso** e a vaga não aparece mais |
| Listagem vazia com vagas abertas | Exige **3 leituras seguidas** antes de encerrar (proteção contra resposta degradada) |
| Falha de rede, timeout, HTTP 5xx, JSON inválido | **Nunca encerra**; marca o board como `error` e reagenda com backoff (até 24 h) |
| HTTP 429/503 | Respeita `Retry-After` / espera mínima de 30 min |
| Board com 404/410 | 1ª vez: erro; 2ª vez: `gone` (vagas encerradas, nova tentativa em 7 dias) |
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

Banco **`users.sqlite3`** (somente o container `site` grava): `users`, `sessions` (hash do token), `visits` (histórico com cópia do título/empresa, para sobreviver a vagas removidas), `meta` (segredo CSRF), `comments` (comentários por vaga) e `reports` (denúncias).
| `jobs`, `scans` | Histórico do coletor Greenhouse legado (v0.1) |

`postings` é única por `(ats, board, ext_id)`. O arquivo `.sqlite3` **não é versionado**.

---

## Classificação (taxonomia)

`taxonomy.py` (sem rede, sem IA) transforma título/departamento/local em campos filtráveis:

- **É tecnologia?** Lista de termos PT/EN (software, dados, IA, cloud, SRE, QA, segurança, arquitetura…) com **exclusões** (engenharia civil/mecânica, recrutamento, jurídico, comercial técnico como *Sales/Field/Customer/Solutions Engineer*, "Gerente de Negócios", banco de talentos). O departamento só ajuda em títulos genéricos ("Especialista") e nunca em áreas comerciais.
- **Área:** Back-end, Front-end, Full stack, Mobile, Dados, IA/ML, DevOps/SRE/Cloud, Segurança, QA, Arquitetura, Liderança técnica, Outras.
- **Nível:** Estágio, Júnior, Pleno, Sênior, Staff/Especialista, Líder/Gestão (reconhece `Sr.`, `Jr`, `I/II/III`, `Pl`…).
- **Modalidade:** remoto, híbrido, presencial (por flag da API, tipo de local ou texto).
- **País:** `BR` por país informado, nome de cidade/UF brasileira ou "Brasil"; remoto sem país vira "remoto global".
- **Tags:** Python, Java, .NET, React, AWS, Kubernetes, LLM, Delphi, SAP…

---

## Site público e API

`publicsite.py` (porta `18770`). Somente leitura; métodos diferentes de GET/HEAD recebem `405`.

| Rota | Descrição |
|---|---|
| `/` | Busca: texto livre (sem acento, todos os termos), área, nível, modalidade, local (Brasil / Brasil + remoto global / remoto global), período, ordem |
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

Segurança das contas (`accounts.py`, só biblioteca padrão):

| Aspecto | Implementação |
|---|---|
| Senha | scrypt (n=2¹⁴, r=8, p=1), sal aleatório, comparação em tempo constante; mínimo de 10 caracteres, bloqueio de senhas triviais; hash fictício para igualar o tempo quando o e-mail não existe |
| Sessão | Token de 256 bits; só o SHA-256 fica no banco; cookie `HttpOnly`, `Secure`, `SameSite=Lax`, 30 dias |
| CSRF | Token HMAC em todo POST (por sessão para logados; assinado e com validade de 6 h para formulários anônimos) + verificação de `Origin`/`Sec-Fetch-Site` |
| Força bruta | Login: 8 tentativas/15 min por e-mail e 15/10 min por IP; cadastro: 10/h por IP; recuperação: 5/h por e-mail e 8/h por IP |
| Recuperação sem e-mail | Código aleatório de 120 bits mostrado **uma única vez**; só o hash é guardado; ao usar, o código gira e as sessões antigas caem |
| Privacidade | Só e-mail, hash da senha, hash do código e histórico. Sem rastreadores. Páginas de usuário nunca são cacheadas (`no-store`, `Vary: Cookie`) |
| Redirecionamento | `next` só aceita caminhos internos (sem `//`, sem URL externa) |

### Comentários e moderação

Só quem está logado e tem **apelido público** comenta (o e-mail nunca aparece). Regras aplicadas no servidor: 3 a 1000 caracteres; links, e-mails e telefones são recusados; sem duplicados; 5 por hora e 20 por dia por conta; quem denunciar não pode ser o autor, e **3 denúncias de pessoas distintas ocultam o comentário** automaticamente. O texto é sempre escapado. Moderação (só pelo operador, fora da web):

```
docker exec jobfinder-site python moderate.py --users-db /var/lib/jobfinder/users.sqlite3 list
docker exec jobfinder-site python moderate.py --users-db /var/lib/jobfinder/users.sqlite3 hide|show|delete <id>
docker exec jobfinder-site python moderate.py --users-db /var/lib/jobfinder/users.sqlite3 ban|unban <e-mail>
```

### Contato, página do autor e salvaguardas de carga

`/sobre-mim` apresenta o autor e tem um formulário que envia e-mail (SMTP com STARTTLS, `mailer.py`) para o operador. Remetente e destinatário são fixos; o visitante controla só o `Reply-To` validado e o texto, sem quebras de linha em cabeçalhos. Proteções: campo isca anti-robô, Turnstile quando configurado, 3 mensagens por hora por IP e 30 por dia no total. As credenciais ficam em `/edge/smtp.json` (`{"username","password","to"}`), no volume, fora do git; sem o arquivo o formulário some e só o e-mail é exibido.

Para proteger a máquina hospedeira com o site público: limite de 120 requisições por minuto por IP; no máximo 48 conexões simultâneas (excedente recebe 503 imediato) e 15 s de timeout por socket; corpo de requisição limitado (8 KB no app, 16 KB no Caddy); páginas anônimas em cache de 30 s; container com 256 MB, 1 CPU, 256 processos, disco raiz somente leitura, sem capabilities e logs rotacionados (3 × 10 MB). `robots.txt` e `sitemap.xml` orientam buscadores e bloqueiam `/ir/`, `/api/` e as páginas de conta.

### Cloudflare Turnstile (anti-robô no cadastro)

O widget aparece apenas em `/cadastro`, com uma exceção de CSP restrita a essa página (o resto do site continua sem JavaScript); o token é validado no servidor em `challenges.cloudflare.com/turnstile/v0/siteverify`, e falha de rede reprova (fail-closed). As chaves ficam em `/edge/turnstile.json` (`{"sitekey": "...", "secret": "..."}`) no volume `jobfinder-edge`, fora do git; sem o arquivo o Turnstile fica desligado. Para trocar as chaves: grave o arquivo e `docker restart jobfinder-site`.

Limitações assumidas: **o e-mail não é verificado** (o sistema não envia e-mails) e quem perder o código de recuperação perde a conta. Dados em `users.sqlite3`, **separado** do banco de vagas, gravado apenas pelo container `site`.

Proteções gerais: limite de **120 req/min por IP** (usa `CF-Connecting-IP` com `--trust-proxy`), resposta `429` com `Retry-After`, cache em memória de 30 s, consultas parametrizadas (nenhuma entrada vira SQL), `LIKE` com escape de `%` e `_`.

O **painel interno** (`dashboard.py`, porta `18765`) mostra operação: empresas, carreiras, vagas, boards de ATS, fila e ciclos. Ele **nunca** deve ser exposto sem autenticação.

---

## Executar localmente

Requisito: Python 3.11+.

```bash
# 1) Descoberta de empresas e vagas (contínuo; Ctrl+C para parar)
python catalog_service.py run --boards 40 --probes 25
python catalog_service.py run --once --visits 0     # um ciclo só, sem visitar sites
python catalog_service.py status                    # resumo do banco
python catalog_service.py export --output empresas.csv

# 2) Site público e painel (em outro terminal)
python publicsite.py --db jobfinder.sqlite3 --port 18770   # http://127.0.0.1:18770
python dashboard.py  --db jobfinder.sqlite3                # http://127.0.0.1:18765

# 3) Gerar nova lista de boards verificados
python tools/probe_seeds.py slugs.txt ats_seeds.json       # linhas: slug|Nome
```

Com Docker (reproduz a produção, exceto túnel e runner):

```bash
docker compose up -d --build catalog dashboard site
docker compose exec catalog python catalog_service.py --db /var/lib/jobfinder/jobfinder.sqlite3 status
```

---

## Testes

```bash
python -m unittest discover -s tests -v
```

| Arquivo | Cobre |
|---|---|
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
| `dashboard` | Painel interno + encaminhador TCP | `127.0.0.1:18765` do host |
| `auth` (perfil `tunnel`) | Caddy: roteia por hostname e exige senha | rede interna |
| `cloudflared` (perfil `tunnel`) | Cloudflare Tunnel até o Caddy | saída para a Cloudflare |
| `runner` (perfil `ci`) | Runner self-hosted do GitHub Actions | usa o Docker do host |

Volumes: `jobfinder-data` (SQLite), `jobfinder-edge` (Caddyfile, config e credencial do túnel; **fora do git**), `jobfinder-runner` (credencial do runner).

### Roteamento (Cloudflare Tunnel + Caddy)

| Hostname | Destino | Acesso |
|---|---|---|
| `jobfinder.wrluz.com` | `site` | Público (hoje com senha enquanto se valida; remover o bloco `basic_auth` abre ao público) |
| `jobfinder-admin.wrluz.com` | `dashboard` | Sempre com senha |

Modelos sem segredos em `deploy/edge/`. O túnel é criado com `cloudflared tunnel login/create/route dns` (não exige Zero Trust).

### Deploy automático

`.github/workflows/deploy.yml` roda **somente em push na `main`** (nunca em pull request), no runner `[self-hosted, jobfinder]`:

1. `docker compose build` — executa os 100 testes dentro do build;
2. `docker compose up -d catalog dashboard site` — recria só o que mudou, **preservando o volume do SQLite**;
3. Health check de painel e site; falha com logs se não responderem.

Os serviços de borda (`auth`, `cloudflared`) e o próprio runner não são recriados pelo deploy.

> Atenção: o runner acessa o Docker do host (`docker.sock`). Quem puder alterar a `main` controla o Docker do servidor. Proteja a branch.

### Instalação alternativa sem Docker (Linux/systemd)

`deploy/install.sh` instala em `/opt/jobfinder` e `/var/lib/jobfinder`, cria o usuário `jobfinder`, executa os testes e instala duas units. Ver [deploy/README.md](deploy/README.md). Requer Python 3.11+.

### Backup

O que guardar: `jobfinder.sqlite3` (vagas, reconstruível pela coleta) e **`users.sqlite3` (contas e histórico, insubstituível)**. Não copie apenas o arquivo `.sqlite3` com o WAL ativo. Use a API de backup do SQLite:

```bash
docker compose exec site python -c "import sqlite3;s=sqlite3.connect('/var/lib/jobfinder/users.sqlite3');d=sqlite3.connect('/var/lib/jobfinder/users.backup.sqlite3');s.backup(d)"
docker compose exec catalog python -c "import sqlite3;s=sqlite3.connect('/var/lib/jobfinder/jobfinder.sqlite3');d=sqlite3.connect('/var/lib/jobfinder/jobfinder.backup.sqlite3');s.backup(d)"
```

---

## Segurança e conformidade de coleta

- **robots.txt** respeitado em páginas HTML; APIs públicas documentadas são consultadas sem contornar nenhum controle. Nenhum CAPTCHA, login ou bloqueio é contornado.
- **Rate limit por host** (1 req/s) e backoff em 429/503. User-Agent identificado (`JobFinder/0.2 (+https://jobfinder.wrluz.com …)`).
- **SSRF**: só HTTPS na porta 443, sem IP literal, sem domínios locais, DNS validado como público a cada requisição, redirecionamento apenas dentro do mesmo domínio.
- **Nenhuma candidatura é enviada** e nenhum dado pessoal é necessário.
- Painel e site são somente leitura; o painel exige senha; segredos (credencial do túnel, hash de senha, token do runner) ficam em volumes Docker, nunca no repositório.
- Domínios antes bloqueados (Gupy, Solides, BairesDev, Jobol) foram liberados por decisão do proprietário (2026-12-23); as mesmas regras de `robots.txt` e limite de acesso valem para todos.
- Estar listada **não prova** que a empresa ainda contrata. O site informa a data da última verificação e orienta a confirmar na página oficial.

---

## Limitações conhecidas e roteiro

| Item | Situação |
|---|---|
| Sites próprios que dependem de JavaScript | Não suportados (Playwright exigiria imagem de gigabytes e muita RAM) |
| Outros ATS (Teamtailor, Pinpoint, BambooHR, Workday…) | Sem API pública simples; entram sob demanda via novo adaptador |
| Sondagem de boards por nome de empresa | Lenta e conservadora; hoje a cobertura vem sobretudo das sementes e dos links de carreira |
| Descrição completa da vaga | Guarda só um resumo (até 3.000 caracteres) quando a fonte entrega |
| Verificação de e-mail e recuperação por e-mail | Não há envio de e-mail (exigiria SMTP/serviço externo); a recuperação usa código |
| Alertas por e-mail, favoritos, perfil profissional | Próxima etapa planejada |
| Abertura do site ao público | Pronta; falta remover a senha do hostname público |

---

## Histórico de versões

| Versão | Entrega |
|---|---|
| v0.1 | Coletor Greenhouse com validação conservadora de formulário e histórico SQLite |
| v0.2 | Descoberta *company-first*: catálogo SQLite, evidências, JSON-LD |
| v0.3 | Serviço contínuo com fila, leases e adaptadores ACATE/ASSESPRO-BA |
| v0.4 | Painel somente leitura, fonte ABRAMAN, instalação via systemd |
| v0.5 | Busca pública de vagas de tecnologia: 7 ATS, taxonomia, frescor, site e API, containers, túnel Cloudflare e deploy contínuo |
| **v0.7** | **Comentários por vaga** (apelido público, sem links, denúncia com ocultação automática, moderação por CLI) e **Cloudflare Turnstile** no cadastro |
| **v0.6** | **Contas gratuitas e histórico de vagas, filtros por estado e cidade**, páginas de privacidade (LGPD), exportação e exclusão de dados |

Documentos de apoio: [deploy/README.md](deploy/README.md) (instalação systemd) e [CODEX_PROMPT.md](CODEX_PROMPT.md) (diretrizes históricas de evolução).
