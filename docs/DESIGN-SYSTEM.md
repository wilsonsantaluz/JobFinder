# JobFinder — Design System

A interface pública combina uma busca orientada a resultados com uma identidade independente. O site permanece server-rendered, sem framework de frontend, fontes remotas ou JavaScript próprio.

## Identidade e tokens

- Símbolo original em `assets/brand.svg`: lupa com um check, representando busca e verificação. O mesmo arquivo é o favicon.
- Índigo para ações e navegação; verde reservado a confirmação; âmbar para avisos; vermelho para operações destrutivas.
- Superfícies claras e escuras em `site.css`, selecionadas automaticamente por `prefers-color-scheme`. As cores semânticas são tokens; não criar paletas particulares nas páginas.
- Tipografia do sistema, espaçamento responsivo, cantos de 10/18 px, foco visível e transições suaves. A preferência `prefers-reduced-motion` desativa as transições.
- Marcas de empresa usam iniciais determinísticas, não logotipos oficiais inventados nem imagens de terceiros.

## Componentes

| Componente | Onde |
|---|---|
| Símbolo, ícones, marcas de empresa, métricas | `site_ui.py`, `assets/brand.svg` |
| Header, navegação, rodapé, skip link | `publicsite.shell` |
| Busca, filtros e ordenação | `publicsite.form` |
| Cards de vagas, empresas, estados vazios | `publicsite.card`, `page_companies`, `site.css` |
| Detalhes, histórico, comentários, perfil profissional, formulários | Funções `page_*` em `publicsite.py` |

A busca usa um único formulário GET. Controles externos na sidebar e na ordenação pertencem ao formulário via atributo HTML `form="job-search"`. Isso mantém filtros combinados, paginação, URLs compartilháveis, API e feed existentes. Estado/cidade mantém a seleção em duas etapas: aplicar o estado para listar suas cidades.

Em telas estreitas, os filtros são um disclosure nativo que pode ser recolhido; os cards reorganizam metadados em linhas e a navegação pode rolar horizontalmente. Não há dependência de JavaScript.

## Segurança, dados e deploy

A refatoração não altera SQL, coletores, persistência, autenticação, CSRF, Turnstile, política CSP ou contratos JSON/Atom. CSS e SVG são servidos pelo mesmo domínio com versionamento de cache. Não há migração de dados nem fontes externas. A imagem de perfil existente é mantida.

## Validação

```bash
python -m unittest discover -s tests -v
```

Para a inspeção visual, use o script de desenvolvimento abaixo em um ambiente com Playwright e Chromium, **sem apontar para os bancos de produção**. Ele usa exclusivamente bancos temporários e dados sintéticos, verifica rotas, ausência de overflow horizontal, busca, filtros, ordenação, cadastro e conta, e grava PNGs desktop/mobile claro e escuro:

```bash
python -m pip install playwright
python -m playwright install chromium
python tools/visual_check.py --output ./visual-check
```

O Playwright é opcional, apenas para desenvolvimento; não faz parte da imagem ou do runtime. Se houver Chromium do sistema, informe `--chromium /caminho/para/chromium`.

Antes do deploy, confira as capturas e os testes: a main dispara deploy residencial por padrão. Commits de revisão podem usar `[skip ci]` para evitar reiniciar a aplicação enquanto a validação está pendente.
