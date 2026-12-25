# ADR-0007 — Descoberta de empresas pelos dados abertos do CNPJ

**Status:** aceito

## Contexto

O catálogo crescia por sementes manuais e poucos diretórios setoriais. Listas de associações são parciais, e APIs comerciais de busca não cabem no orçamento.

## Decisão

- Usar a base pública mensal do CNPJ (Receita Federal, compartilhamento WebDAV), país inteiro, CNAE principal de tecnologia.
- O site é o domínio do e-mail cadastrado. Ficam de fora provedores gratuitos, contabilidades e domínios usados por mais de 3 CNPJs.
- Rodar em um container próprio (`cnpj`), uma vez por mês publicado; ZIPs guardados no volume `jobfinder-data`.
- Fila de visitas: metade para empresas novas (por porte), metade para revisitas.

## Consequências

- Cerca de 7 GB por mês no volume e uma leitura longa dos arquivos (duas passadas nos Estabelecimentos, para usar pouca memória).
- O e-mail não é armazenado; do MEI, o CPF no fim da razão social é removido.
- Empresa sem domínio próprio no cadastro não é descoberta por este caminho.
- O endereço e o token do compartilhamento já mudaram antes; há `--token` para ajustar.
