"""CLI unificada: python -m jobfinder <subcomando> [argumentos]."""
import sys

from jobfinder.cli import backup, catalog, dashboard, discover, moderate, site

COMMANDS = {
    "site": ("Site público de busca, API JSON, feed Atom e contas opcionais", site.main),
    "catalog": ("Serviço contínuo de expansão do catálogo e sincronização de ATS", catalog.main),
    "dashboard": ("Painel interno de operação (somente leitura, loopback)", dashboard.main),
    "backup": ("Backup consistente do banco SQLite de contas", backup.main),
    "moderate": ("Moderação de comentários e banimento de contas (uso do operador)", moderate.main),
    "discover": ("Execução avulsa de descoberta company-first", discover.main),
    "legacy-scan": ("Coletor Greenhouse legado (v0.1)", discover.legacy_main),
}


def _usage():
    lines = ["uso: jobfinder <subcomando> [opções]", "", "subcomandos:"]
    width = max(len(name) for name in COMMANDS)
    for name, (desc, _) in COMMANDS.items():
        lines.append(f"  {name:<{width}}  {desc}")
    lines.append("")
    lines.append("Use 'jobfinder <subcomando> --help' para detalhes de cada comando.")
    return "\n".join(lines)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(_usage())
        return 0
    cmd, rest = args[0], args[1:]
    entry = COMMANDS.get(cmd)
    if entry is None:
        print(f"Subcomando desconhecido: {cmd}\n\n{_usage()}", file=sys.stderr)
        return 2
    return entry[1](rest)


if __name__ == "__main__":
    raise SystemExit(main())
