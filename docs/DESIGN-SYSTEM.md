# JobFinder — Design System (React + MUI)

O portal público e o painel interno compartilham o mesmo tema MUI em [`web/src/theme/theme.ts`](../web/src/theme/theme.ts), preservando a identidade visual **Índigo + superfícies limpas claro/escuro** com alternância manual e detecção automática de `prefers-color-scheme`.

## Tokens de cor

| Token | Tema Claro | Tema Escuro | Uso |
|---|---|---|---|
| Fundo (`background.default`) | `#f5f6fa` | `#101522` | Página base |
| Superfície (`background.paper`) | `#ffffff` | `#181f30` | Cards, AppBar, modais, sidebar |
| Texto primário | `#172039` | `#f1f4ff` | Títulos e conteúdo principal |
| Texto secundário | `#566581` | `#aab6ce` | Metadados e legendas |
| Borda (`divider`) | `#dfe4ed` | `#303b52` | Contornos `1px solid` (sem sombras pesadas) |
| Primária (`primary.main`) | `#4d52d1` | `#9ca7ff` | CTAs, links e estado ativo |
| Sucesso (`success.main`) | `#08765b` | `#76e5bc` | Selo Nova, Remoto, verificação |
| Aviso (`warning.main`) | `#944b14` | `#f6c38b` | Alertas, código de recuperação |
| Erro (`error.main`) | `#ad263b` | `#ffb1bf` | Validação e exclusão de conta |

## Padrões de componentes

- `elevation={0}` em `Card`/`Paper` com bordas sutis `1px solid`.
- `borderRadius`: `12px` em cards, `10px` em botões/inputs, `8px` em chips.
- Botões com `textTransform: 'none'`.
- `AppBar` fixa com fundo translúcido e `backdropFilter: 'blur(12px)'`.
- Modais com `scroll="paper"` (cabeçalho e rodapé sempre visíveis).
- Marcas de empresa (`CompanyMark`) com iniciais determinísticas, sem logotipos externos inventados.
- Busca reativa com debounce (300 ms) sincronizada com querystring; filtros `Estado → Cidade` imediatos; layout mestre-detalhe no desktop (`lg+`) e `Drawer` de filtros no mobile.

## Validação

```bash
cd web && npm run typecheck && npm run build
```
