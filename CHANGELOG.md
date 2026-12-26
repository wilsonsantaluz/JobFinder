# Changelog

Todas as mudanças relevantes do JobFinder são documentadas neste arquivo, seguindo [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Não lançado]

### Added
- Adaptador **TOTVS Atração de Talentos** (`atracaodetalentos.totvs.app`) e descoberta de empresas pelo portal Novo Trampo.
- Container `cnpj` (comando `jobfinder cnpj`): a cada mês publicado pela Receita, cadastra as empresas de tecnologia ativas do país, com o site tirado do domínio do e-mail (o e-mail não é guardado).

### Fixed
- O Novo Trampo envia o certificado intermediário errado: o intermediário público correto (GlobalSign) acompanha o projeto em `config/certs/`, com a verificação ligada.

### Changed
- O serviço visita 8 empresas ao mesmo tempo (`--workers`).
- Container `vagas`: releitura de quadros e sondagem saíram do ciclo de visitas; cada plataforma de vagas tem sua fila, segue o porte e espera sozinha quando responde 429.
- Empresa sem resposta ou sem página de vagas é descartada: não é revisitada, e cada empresa é sondada uma única vez.
- A coleta é contínua: a pausa de 15 minutos só acontece quando não há nada a visitar.
- A fila de visitas reserva metade de cada rodada para revisitas e visita as empresas do CNPJ por porte.

## [1.1.0] — 2026-12-24

### Added
- Aba **IA e crescimento** no painel e `llm usage` com números exatos (uso x teto diário); relatório de onde vieram vagas e boards das últimas 24h.
- Adaptadores **InHire** e **Sólides** (APIs públicas). O `Client` HTTP aceita cabeçalhos extras opcionais.
- Job noturno `jobfinder render` (container `render`, 03:00 de Brasília) que renderiza páginas de carreira com Chromium/Playwright, aplica SSRF a cada requisição do navegador e grava vagas no pseudo-ATS `rendered`.
- Interface de LLM (`jobfinder/infra/llm.py`) com cadeia DeepSeek → Groq, orçamento diário, cache e registro de uso; comando `jobfinder llm test|usage`.
- Extração de vagas por IA como plano B, sempre verificada de forma determinística.
- Perfil mestre (somente dono): `/api/v1/me/profile` e página `/conta/perfil`.
- ADR [`0006`](docs/adr/0006-nightly-render-and-llm-extraction.md).

## [1.0.0] — 2026-12-23

### Added
- Camada de API REST **FastAPI** (`jobfinder/api/`) com `/api/v1/jobs`, `/api/v1/jobs/{id}`, `/api/v1/facets`, `/api/v1/companies`, `/api/v1/auth/*`, `/api/v1/account/*`, `/api/v1/dashboard/*`, documentação OpenAPI (`/docs`) e alias legado `/api/vagas`.
- Injeção server-side de SEO/OpenGraph (`og:*`), `canonical` e `JSON-LD JobPosting` nas rotas SPA `/vaga/{id}` e `/`.
- Front-end público moderno em **React 19 + TypeScript + Vite + MUI** (`web/index.html`) com busca instantânea, filtros reativos `UF → Cidade`, layout mestre-detalhe no desktop, Drawer mobile, tema claro/escuro manual e autenticação por cookie `HttpOnly` + `X-CSRF-Token`.
- Painel interno de operação migrado para **React + MUI** (`web/dashboard.html`) com KPIs, barras de distribuição por estado, rodadas recentes e 5 tabelas paginadas.
- ADR [`0005-fastapi-and-react-mui-frontend.md`](docs/adr/0005-fastapi-and-react-mui-frontend.md).

### Changed
- `jobfinder/web/` substituído por `jobfinder/api/` + `web/`; `turnstile.py` movido para `jobfinder/infra/turnstile.py`.
- `Dockerfile` convertido para build multi-stage (`node:22-alpine` → `python:3.12-slim` sem Node.js em produção) e `.github/workflows/ci.yml` atualizado com build TypeScript/Vite.
- `tools/check_guardrails.py` atualizado para garantir core (`domain`, `infra`, `accounts`, `ingestion`) 100% stdlib e `api/` estritamente read-only.

## [Unreleased]

### Added
- Modelos imutáveis de domínio (`jobfinder/domain/models.py`) e contratos `typing.Protocol` (`jobfinder/domain/ports.py`).
- Verificador automatizado de guardrails (`tools/check_guardrails.py`) cobrindo camadas, ciclos, pureza do domínio, stdlib-only, fronteira read-only da web e limites Clean Code.
- Workflow de CI (`.github/workflows/ci.yml`) para Python 3.11 e 3.12 e template de Pull Request.
- Documentação profissional: `AGENTS.md`, `CONTRIBUTING.md`, `docs/DOMAIN-MODEL.md`, `docs/GUARDRAILS.md`, `docs/ROADMAP.md` e ADRs em `docs/adr/`.

### Changed
- `jobfinder/web/public/app.py` refatorado com `SiteRuntime`, handler em nível de módulo e ações POST extraídas em `jobfinder/web/public/actions.py` (SRP/DIP).
- `jobfinder/web/dashboard/app.py` refatorado com `_DashboardHandler` em nível de módulo.
- `jobfinder/ingestion/catalog.py` refatorado com `_extract_directory_task` para despacho coeso.
- `Dockerfile` agora executa `python tools/check_guardrails.py` antes dos testes durante o build.

## [0.8.0] — 2026-12-23

### Changed
- Reestruturação completa de scripts soltos na raiz para o pacote Python em camadas `jobfinder/` (`domain`, `infra`, `accounts`, `ingestion`, `web`, `cli`).
- CLI unificada via `python -m jobfinder <site|catalog|dashboard|backup|moderate|discover|legacy-scan>`.
- Configurações movidas para `config/`, CSS para `jobfinder/web/static/`, prompt histórico para `docs/CODEX_PROMPT.md`.
- Adicionados `pyproject.toml`, `docs/ARCHITECTURE.md` e `tests/test_architecture.py`.

## [0.7.0]

### Added
- Comentários por vaga com apelido público, denúncias com ocultação automática e moderação via CLI.
- Integração opcional com Cloudflare Turnstile no cadastro e formulário de contato SMTP com salvaguardas de carga.
- Backup diário consistente do `users.sqlite3` com retenção de 7 cópias.
- Redesign visual da experiência pública e `docs/DESIGN-SYSTEM.md`.

## [0.6.0]

### Added
- Contas gratuitas opcionais (`users.sqlite3`), histórico de vagas, marcação manual de candidatura, exportação e exclusão (LGPD).
- Filtros por estado (UF) e cidade brasileira.

## [0.5.0]

### Added
- Busca pública de vagas de tecnologia: 7 adaptadores ATS, taxonomia determinística, controle de frescor, site público, API JSON, feed Atom, Docker Compose, túnel Cloudflare e deploy contínuo.

## [0.4.0]

### Added
- Painel interno de operação somente leitura (`dashboard`), fonte ABRAMAN e instalação alternativa via systemd.

## [0.3.0]

### Added
- Serviço contínuo com fila SQLite persistente, leases recuperáveis e adaptadores ACATE/ASSESPRO-BA.

## [0.2.0]

### Added
- Descoberta *company-first*: catálogo SQLite, evidências de origem e extração JSON-LD `JobPosting`.

## [0.1.0]

### Added
- Coletor Greenhouse inicial com validação conservadora de formulário e histórico SQLite.
