# ADR-0006: Job noturno com Playwright e extração assistida por LLM

- **Status:** Aceita
- **Data:** 2026-12-24
- **Complementa:** [ADR-0001](0001-stdlib-only-runtime.md), [ADR-0002](0002-company-first-and-freshness.md)

## Contexto

Cerca de 650 empresas estão no catálogo, mas só uma fração tem board em ATS com API pública. Muitas páginas de carreira montam a lista de vagas com JavaScript e ficavam invisíveis ao coletor HTTP.

## Decisão

1. **Playwright isolado em um único arquivo** (`jobfinder/cli/render_browser.py`), importado de forma preguiçosa. O núcleo continua stdlib; o guardrail `deps-boundary` abre exceção só para esse arquivo.
2. **Container próprio `render`** (imagem multi-stage com Chromium), executado **uma vez por dia** (03:00 de Brasília), com limite de memória, CPU, PIDs e `cap_drop: ALL`. A imagem do crawler contínuo não muda.
3. **SSRF no navegador:** `RequestPolicy` reaplica HTTPS/443, DNS público e bloqueio de imagem/mídia/fonte a **cada** requisição do Chromium; `robots.txt` é respeitado e há pacing por host.
4. **Ordem de extração** (a IA é o plano B): redirecionamento para ATS conhecido → links de ATS na página → JSON-LD `JobPosting` → LLM somente se nada disso achou vagas.
5. **LLM atrás de `LlmPort`** (`jobfinder/infra/llm.py`): API compatível com OpenAI via `urllib`, cadeia de provedores (DeepSeek, depois Groq), orçamento diário de chamadas, cache por hash do conteúdo e registro de uso. A chave fica em `/edge/llm.json`, fora do git.
6. **A IA nunca decide que uma vaga existe.** O modelo devolve só índices de links; o código mapeia para o `href` real e exige que o link seja do domínio da empresa e que o título confira com o rótulo do link ou com o texto da página.
7. **Frescor:** vagas renderizadas entram em `postings` com o pseudo-ATS `rendered` e `close_missing=False`. Uma vaga ausente não é encerrada na hora: ela sai da janela pública de 3 dias e uma varredura a encerra. Falha de renderização nunca encerra nada.
8. **Perfil mestre (preparação):** `accounts/profile.py` guarda um JSON validado por conta. Só e-mails listados em `/edge/owner.json` enxergam a funcionalidade (404 para os demais). Geração de currículo e candidatura assistida ficam para uma etapa futura.

## Consequências

- **Positivas:** mais vagas de sites próprios; custo de IA limitado e previsível; zero impacto no site.
- **Riscos:** imagem de ~2 GB; uso de memória do Chromium (limitado a 1,5 GB); dependência de provedores externos de LLM (o conteúdo enviado é página pública de carreira, nunca dados de usuários). Rebinding de DNS no navegador não é totalmente eliminável pela política.
- **Guardrails afetados:** `deps-boundary` (exceção do Playwright).
