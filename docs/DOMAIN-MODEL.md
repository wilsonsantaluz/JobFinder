# Modelagem de Domínio e Dados

Este documento descreve os *bounded contexts*, os schemas dos dois bancos SQLite e as máquinas de estado críticas do JobFinder.

## Bounded Contexts

| Contexto | Pacote | Banco | Responsabilidade |
|---|---|---|---|
| **Taxonomia e Evidência** | `jobfinder/domain/` | — (puro) | Classificar vagas (tecnologia, área, senioridade, modalidade, local, tags) e avaliar evidência de candidatura em HTML. |
| **Descoberta de Empregadores** | `jobfinder/ingestion/discovery.py`, `directories.py`, `queue.py`, `catalog.py` | `jobfinder.sqlite3` | Fila persistente com leases, extração de diretórios setoriais, visitas institucionais e detecção de páginas de carreira. |
| **Coleta de Vagas (ATS)** | `jobfinder/ingestion/ats/` | `jobfinder.sqlite3` | Adaptadores de APIs/páginas públicas, sondagem de boards com validação de identidade e política conservadora de frescor. |
| **Consulta Pública** | `jobfinder/api/public/` + `web/` | `jobfinder.sqlite3` (RO) | Busca, facetas por UF/cidade, detalhe, API JSON, feed Atom, `robots.txt` e `sitemap.xml`. |
| **Operação Interna** | `jobfinder/api/dashboard/` + `web/` | `jobfinder.sqlite3` (RO) | Métricas de cobertura, fila, boards ATS, fontes de carreira e rodadas do catálogo. |
| **Contas e Comunidade** | `jobfinder/accounts/` | `users.sqlite3` | Cadastro, sessões, recuperação sem e-mail, histórico de vagas, candidatura manual, comentários e denúncias (LGPD). |

## Diagrama ER — `jobfinder.sqlite3`

Gravado exclusivamente por `jobfinder/ingestion/`. Aberto com `mode=ro` + `PRAGMA query_only=ON` por `api/public` e `api/dashboard`.

```mermaid
erDiagram
    companies ||--o{ company_evidence : "possui"
    companies ||--o{ career_sources : "publica"
    companies ||--o{ native_jobs : "hospeda"
    companies ||--o| ats_probes : "sondada"
    companies ||--o{ ats_boards : "associada"
    discovery_runs ||--o{ observations : "registra"
    discovery_runs ||--o{ native_jobs : "observa"
    catalog_tasks ||--o{ catalog_events : "audita"
    ats_boards ||--o{ postings : "alimenta"

    companies {
        TEXT domain PK
        TEXT name
        TEXT homepage
        TEXT sector
        TEXT discovered_at
        TEXT last_checked
        TEXT state
    }
    company_evidence {
        TEXT domain PK,FK
        TEXT source_url PK
        TEXT label
        TEXT observed_at
    }
    career_sources {
        TEXT domain PK,FK
        TEXT url PK
        TEXT adapter
        TEXT board
        TEXT evidence_url
        TEXT first_seen
        TEXT last_seen
        TEXT state
    }
    discovery_runs {
        INTEGER id PK
        TEXT started_at
        TEXT finished_at
        INTEGER discovered
        INTEGER visited
    }
    observations {
        INTEGER id PK
        INTEGER run_id FK
        TEXT domain
        TEXT url
        TEXT kind
        TEXT state
        TEXT reason
        TEXT checked_at
    }
    native_jobs {
        TEXT domain PK,FK
        TEXT url PK
        TEXT title
        TEXT location
        TEXT state
        TEXT evidence
        TEXT first_seen
        TEXT last_seen
        INTEGER run_id FK
    }
    catalog_tasks {
        INTEGER id PK
        TEXT source
        TEXT url
        TEXT kind
        TEXT state
        REAL next_due
        INTEGER attempts
        REAL lease_until
        TEXT lease_token
    }
    catalog_events {
        INTEGER id PK
        INTEGER task_id FK
        REAL checked_at
        TEXT state
        INTEGER discovered
        TEXT reason
    }
    company_leads {
        TEXT source PK
        TEXT profile_url PK
        TEXT name
        TEXT state
        TEXT domain
        REAL observed_at
    }
    catalog_cycles {
        INTEGER id PK
        REAL started_at
        REAL finished_at
        INTEGER tasks_processed
        INTEGER new_companies
        INTEGER visited
    }
    ats_boards {
        TEXT ats PK
        TEXT board PK
        TEXT company
        TEXT domain
        TEXT source
        TEXT state
        REAL first_ok
        REAL last_ok
        INTEGER fail_count
        INTEGER empty_streak
        REAL next_due
        INTEGER open_count
    }
    postings {
        INTEGER id PK
        TEXT ats
        TEXT board
        TEXT ext_id
        TEXT company
        TEXT title
        TEXT location
        TEXT country
        TEXT city
        TEXT uf
        TEXT remote
        TEXT family
        TEXT seniority
        TEXT status
        INTEGER baseline
        REAL posted_at
        REAL first_seen
        REAL last_seen
        REAL closed_at
    }
    ats_probes {
        TEXT domain PK
        REAL probed_at
        TEXT found
    }
```

> Tabelas legadas v0.1 preservadas por compatibilidade com o painel e o subcomando `legacy-scan`: `jobs` (`PK(company, external_id)`) e `scans`.

## Diagrama ER — `users.sqlite3`

Gravado exclusivamente pelo processo `site` via `jobfinder/accounts/`.

```mermaid
erDiagram
    users ||--o{ sessions : "autentica"
    users ||--o{ visits : "registra"
    users ||--o{ comments : "publica"
    users ||--o{ reports : "denuncia"
    comments ||--o{ reports : "recebe"

    meta {
        TEXT key PK
        TEXT value
    }
    users {
        INTEGER id PK
        TEXT email UK
        TEXT pw_hash
        TEXT recovery_hash
        REAL created_at
        REAL last_login
        TEXT nickname
        TEXT nick_key UK
        INTEGER banned
    }
    sessions {
        TEXT token_hash PK
        INTEGER user_id FK
        REAL created_at
        REAL expires_at
    }
    visits {
        INTEGER user_id PK,FK
        INTEGER posting_id PK
        TEXT title
        TEXT company
        TEXT location
        TEXT url
        REAL first_view
        REAL last_view
        INTEGER views
        REAL clicked_at
        INTEGER clicks
        REAL applied_at
    }
    comments {
        INTEGER id PK
        INTEGER posting_id
        INTEGER user_id FK
        TEXT job_title
        TEXT company
        TEXT body
        REAL created_at
        TEXT status
    }
    reports {
        INTEGER comment_id PK,FK
        INTEGER user_id PK,FK
        TEXT reason
        REAL created_at
    }
```

> A exclusão de um registro em `users` remove automaticamente `sessions`, `visits`, `comments` e `reports` via `ON DELETE CASCADE`.

## Máquinas de estado

### 1. Board de ATS (`ats_boards.state`)

```mermaid
stateDiagram-v2
    [*] --> new
    new --> active: "leitura OK com vagas"
    new --> empty: "leitura OK sem vagas"
    new --> error: "falha HTTP/rede/JSON"
    active --> active: "leitura OK com vagas"
    active --> empty: "leitura OK vazia"
    active --> error: "falha transitoria"
    empty --> active: "vagas retornaram"
    empty --> error: "falha transitoria"
    error --> active: "leitura OK com vagas"
    error --> empty: "leitura OK vazia"
    error --> gone: "404/410 e fail_count >= 2"
    gone --> active: "nova tentativa (7 dias) OK"
```

### 2. Frescor de vaga (`postings.status`)

```mermaid
stateDiagram-v2
    [*] --> open: "primeira observacao (baseline ou nova)"
    open --> open: "presente na listagem oficial"
    open --> closed: "ausente em listagem valida ou 3 vazias seguidas ou board gone"
    closed --> open: "reaparece na listagem oficial (closed_at limpo)"
```

> Na busca pública, somente vagas com `status='open'` e `last_seen >= now - 3 dias` são exibidas. Falhas de rede nunca fazem a transição `open -> closed`.

### 3. Fila persistente (`catalog_tasks.state`)

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running: "claim() atomico com lease_token"
    retry --> running: "next_due atingido"
    running --> running: "lease expirado -> novo claim()"
    running --> pending: "finish(success=True) + refresh"
    running --> retry: "finish(success=False) + backoff/Retry-After"
    pending --> disabled: "fonte removida da config"
    retry --> disabled: "fonte removida da config"
    disabled --> pending: "fonte reativada na config"
```

### 4. Moderação de comentários (`comments.status`)

```mermaid
stateDiagram-v2
    [*] --> visible
    visible --> hidden: "3 denuncias distintas ou CLI hide"
    hidden --> visible: "CLI show (limpa denuncias)"
    visible --> [*]: "autor exclui ou CLI delete ou exclusao de conta"
    hidden --> [*]: "autor exclui ou CLI delete ou exclusao de conta"
```

## Política de migrações SQLite

- **Aditivas e idempotentes:** toda inicialização usa `CREATE TABLE IF NOT EXISTS` e `CREATE INDEX IF NOT EXISTS`.
- **Evolução de colunas:** verificada via `PRAGMA table_info(...)` seguida de `ALTER TABLE ... ADD COLUMN` e preenchimento retroativo quando necessário (exemplos existentes: `city`/`city_key`/`uf` em `postings` e `nickname`/`nick_key`/`banned` em `users`).
- **Nunca** apagar tabelas ou dados em produção automaticamente.
- **Sempre** criar teste de migração a partir do schema antigo antes de alterar uma tabela em produção.
