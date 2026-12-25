"""CLI unificada com carregamento sob demanda (mantém comandos de ingestão/backup livres de FastAPI)."""
import importlib
import sys

COMMANDS = {
    "site": ("Site público (FastAPI + SPA React/MUI), API /api/v1 e contas opcionais", "jobfinder.cli.site:main"),
    "catalog": ("Serviço contínuo de expansão do catálogo e sincronização de ATS", "jobfinder.cli.catalog:main"),
    "dashboard": ("Painel interno de operação (FastAPI + React/MUI, somente leitura)", "jobfinder.cli.dashboard:main"),
    "backup": ("Backup consistente do banco SQLite de contas", "jobfinder.cli.backup:main"),
    "moderate": ("Moderação de comentários e banimento de contas (uso do operador)", "jobfinder.cli.moderate:main"),
    "render": ("Job noturno: renderiza páginas de carreiras com Chromium e extrai vagas (IA opcional)", "jobfinder.cli.render:main"),
    "cnpj": ("Importa empresas de tecnologia de uma UF dos dados abertos do CNPJ", "jobfinder.cli.cnpj:main"),
    "llm": ("Testa e inspeciona a integração com provedores de IA", "jobfinder.cli.render:llm_main"),
    "discover": ("Execução avulsa de descoberta company-first", "jobfinder.cli.discover:main"),
    "legacy-scan": ("Coletor Greenhouse legado (v0.1)", "jobfinder.cli.discover:legacy_main"),
}


def _usage() -> str:
    lines = ["uso: jobfinder <subcomando> [opções]", "", "subcomandos:"]
    width = max(len(name) for name in COMMANDS)
    for name, (desc, _) in COMMANDS.items():
        lines.append(f"  {name:<{width}}  {desc}")
    lines.append("")
    lines.append("Use 'jobfinder <subcomando> --help' para detalhes de cada comando.")
    return "\n".join(lines)


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(_usage())
        return 0
    cmd, rest = args[0], args[1:]
    entry = COMMANDS.get(cmd)
    if entry is None:
        print(f"Subcomando desconhecido: {cmd}\n\n{_usage()}", file=sys.stderr)
        return 2
    module_name, func_name = entry[1].split(":")
    fn = getattr(importlib.import_module(module_name), func_name)
    return fn(rest)


if __name__ == "__main__":
    raise SystemExit(main())
