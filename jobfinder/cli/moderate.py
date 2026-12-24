"""Moderação de comentários (uso do operador, via docker exec; nunca exposta na web).

  python -m jobfinder moderate --users-db users.sqlite3 list
  python -m jobfinder moderate ... hide|show|delete <id>
  python -m jobfinder moderate ... ban|unban <e-mail>
"""
import argparse
import sys

from jobfinder import accounts as acc


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder moderate", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--users-db", default="users.sqlite3")
    p.add_argument("action", choices=["list", "hide", "show", "delete", "ban", "unban"])
    p.add_argument("target", nargs="?", help="id do comentário (hide/show/delete) ou e-mail (ban/unban)")
    a = p.parse_args(argv)
    accounts = acc.Accounts(a.users_db)
    if a.action == "list":
        rows = accounts.flagged()
        for r in rows:
            print(f'#{r["id"]} [{r["status"]}] {r["reports"]} denúncia(s) · {r["nickname"]} <{r["email"]}>{" BANIDO" if r["banned"] else ""}\n'
                  f'   {r["company"]} — {r["job_title"]}\n   {r["body"]!r}')
        print(f"{len(rows)} comentário(s) denunciado(s) ou oculto(s).")
        return 0
    if not a.target:
        p.error("informe o alvo")
    if a.action in ("ban", "unban"):
        ok = accounts.set_banned(a.target, a.action == "ban")
    else:
        if not a.target.isdigit():
            p.error("o id do comentário deve ser numérico")
        ok = accounts.set_comment_status(int(a.target), {"hide": "hidden", "show": "visible", "delete": "delete"}[a.action])
    print("ok" if ok else "não encontrado")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
