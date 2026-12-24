# Changelog

Todas as mudanças relevantes do JobFinder são documentadas neste arquivo, seguindo [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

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
