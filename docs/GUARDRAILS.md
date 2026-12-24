# Guardrails do JobFinder

Este catálogo consolida as regras que impedem regressões de arquitetura, qualidade, segurança e integridade de dados. Sempre que possível, cada regra é verificada automaticamente.

## Matriz de guardrails

| ID | Categoria | Regra | Verificação automática |
|---|---|---|---|
| `root-clean` | Estrutura | Nenhum script `.py`, `.css` ou `.json` solto na raiz | `tools/check_guardrails.py` |
| `layer-boundary` | Clean Architecture | Respeitar a direção `cli -> api/ingestion/accounts -> infra -> domain` | `tools/check_guardrails.py`, `tests/test_architecture.py` |
| `no-cycles` | Clean Architecture | Zero dependências circulares entre módulos `jobfinder.*` | `tools/check_guardrails.py` |
| `domain-purity` | Clean Architecture | `jobfinder/domain/` não importa I/O, rede ou BD (`sqlite3`, `urllib`, `http`, `socket`, `smtplib`, `subprocess`, `os`, `pathlib`, `ssl`) | `tools/check_guardrails.py` |
| `deps-boundary` | Runtime | Core (`domain`, `infra`, `accounts`, `ingestion`) é 100% stdlib; `fastapi`/`uvicorn` restritos a `api/` e `cli/` (e `pyproject.toml`) | `tools/check_guardrails.py` |
| `api-readonly` | Isolamento de BD | Nenhum literal SQL de escrita em `jobfinder/api/` | `tools/check_guardrails.py` |
| `module-size` | Clean Code | Máximo de `400` linhas por arquivo `.py` em `jobfinder/` | `tools/check_guardrails.py` |
| `func-size` | Clean Code | Máximo de `80` linhas por função/método em `jobfinder/` | `tools/check_guardrails.py` |
| `no-wildcard` | Clean Code | Sem `from x import *` | `tools/check_guardrails.py` |
| `no-bare-except` | Clean Code | Sem `except:` nu (capture exceções específicas) | `tools/check_guardrails.py` |
| `no-eval-exec` | Segurança | Sem `eval()` ou `exec()` | `tools/check_guardrails.py` |
| `paths` | Estrutura | Todos os alvos de `jobfinder.paths` existem e `CSS_VERSION != "0"` | `tools/check_guardrails.py`, `tests/test_architecture.py` |
| `domain-immutable` | Domínio | Modelos em `domain/models.py` são `@dataclass(frozen=True)` | `tests/test_architecture.py` |
| `protocols` | SOLID (DIP/ISP) | Ports em `domain/ports.py` são `typing.Protocol` | `tests/test_architecture.py` |

## Guardrails de segurança e conformidade (verificados por testes + revisão)

| Regra | Cobertura |
|---|---|
| **SSRF**: somente HTTPS porta 443, sem IP direto, DNS público validado, sem redirect entre domínios | `tests/test_discovery.py`, `tests/test_jobfinder.py` |
| **Conservadorismo de coleta**: falhas nunca encerram vagas; listagem vazia exige 3 leituras; 404/410 fecha só na 2ª falha | `tests/test_ats.py` |
| **XSS / SQLi / CSRF / Cookies / Redirect aberto**: saída escapada, SQL parametrizado, `LIKE ... ESCAPE`, CSRF HMAC + verificação `Origin`, cookies `HttpOnly`/`Secure`/`SameSite=Lax`, `safe_next` | `tests/test_site.py`, `tests/test_accounts.py`, `tests/test_public_ui.py` |
| **CSP estrita** (`default-src 'none'` em JSON/API; `script-src 'self'` e `style-src 'self' 'unsafe-inline'` em HTML SPA; origens Turnstile apenas quando ativo) | `tests/test_public_ui.py`, `tests/test_site.py`, `tests/test_public_extras.py` |
| **Salvaguardas de carga**: `BoundedServer` (503 imediato acima do teto), timeout por socket, rate limit por IP, limite de corpo POST | `tests/test_public_extras.py`, `tests/test_site.py` |
| **Backup consistente**: API nativa SQLite + `integrity_check` antes de substituir arquivo | `tests/test_backup.py` |
| **Sem segredos no git**: `*.sqlite3*`, `turnstile.json`, `smtp.json`, credenciais de túnel ficam fora do repositório | Revisão de PR + `.gitignore` |

## Como executar localmente

```bash
python tools/check_guardrails.py
python -m unittest discover -s tests -v
```

Os mesmos checks rodam automaticamente:
1. em todo `pull_request` e `push` via `.github/workflows/ci.yml` (Python 3.11 e 3.12);
2. durante o `docker build` (`Dockerfile`); qualquer violação impede a geração da imagem.
