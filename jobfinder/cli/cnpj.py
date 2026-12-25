"""CLI: importa empresas de tecnologia (uma UF ou o Brasil) a partir dos dados abertos do CNPJ."""
import argparse
import json
import logging
import shutil
import sqlite3
import time
import zipfile
from pathlib import Path

from jobfinder.infra import rfb
from jobfinder.ingestion import cnpj
from jobfinder.ingestion.catalog import connect
from jobfinder.ingestion.discovery import positive

LOGGER = logging.getLogger("jobfinder.cnpj")
PARTS = 10


def each_file(share, month, prefix, sizes, folder, discard):
    """Um arquivo por vez: baixa (ou reaproveita o já baixado) e entrega para leitura."""
    for index in range(PARTS):
        name = f"{prefix}{index}.zip"
        path = share.download(month, name, folder, sizes[name])
        LOGGER.info("Lendo %s", name)
        yield path
        if discard:
            path.unlink()


def collect(share, month, uf, folder, discard):
    sizes = share.sizes(month)
    collector = cnpj.Collector(uf)
    for path in each_file(share, month, "Estabelecimentos", sizes, folder, discard):
        collector.feed(cnpj.rows(path))
    for path in each_file(share, month, "Estabelecimentos", sizes, folder, discard):
        collector.count(cnpj.rows(path))
    companies = collector.with_own_domain()
    for path in each_file(share, month, "Empresas", sizes, folder, discard):
        cnpj.add_names(companies, cnpj.rows(path))
    towns = share.download(month, "Municipios.zip", folder, sizes["Municipios.zip"])
    cities = {row[0]: row[1].title() for row in cnpj.rows(towns) if len(row) > 1}
    if discard:
        towns.unlink()
    return collector.stats(), companies, cities


def drop_old_months(root, month):
    """Depois de importar um mês, os ZIPs dos anteriores não servem mais."""
    for folder in Path(root).iterdir():
        if folder.is_dir() and len(folder.name) == 7 and folder.name[4] == "-" and folder.name < month:
            shutil.rmtree(folder)


def run_once(a, share, only_new=False):
    """Importa o mês pedido; com only_new, não faz nada se ele já foi importado."""
    month = a.month or share.latest_month()
    db = connect(a.db) if a.apply else None
    try:
        if only_new and cnpj.already_imported(db, a.uf, month):
            return None
        folder = Path(a.downloads) / month              # os nomes dos arquivos se repetem a cada mês
        folder.mkdir(parents=True, exist_ok=True)
        stats, companies, cities = collect(share, month, a.uf, folder, a.discard)
        stats["mes"] = month
        if a.output:
            cnpj.export_csv(companies, cities, a.output)
            stats["csv"] = a.output
        if db:
            db.execute("PRAGMA busy_timeout=600000")    # o catálogo grava sem parar: esperar a vez
            stats["empresas_novas"] = cnpj.import_companies(db, companies, a.uf, month, f"{rfb.BASE}{month}/")
            drop_old_months(a.downloads, month)
        return stats
    finally:
        if db:
            db.close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="jobfinder cnpj", description="Empresas de tecnologia ativas (dados abertos do CNPJ).")
    p.add_argument("--uf", default=cnpj.ALL, help="sigla do estado ou BR para o país inteiro (padrão)")
    p.add_argument("--db", default="jobfinder.sqlite3")
    p.add_argument("--apply", action="store_true", help="grava as empresas no catálogo")
    p.add_argument("--output", help="também gera um CSV com as empresas encontradas")
    p.add_argument("--downloads", default="cnpj_downloads", help="pasta dos ZIPs do Brasil inteiro (cerca de 7 GB por mês)")
    p.add_argument("--discard", action="store_true", help="apaga cada ZIP depois de ler (baixa duas vezes os Estabelecimentos)")
    p.add_argument("--every", type=positive, help="serviço: a cada N segundos, importa o mês novo se houver (exige --apply)")
    p.add_argument("--month", help="AAAA-MM (padrão: o mais recente)")
    p.add_argument("--token", default=rfb.SHARE_TOKEN, help="token do compartilhamento público da Receita")
    a = p.parse_args(argv)
    a.uf = a.uf.upper()
    if len(a.uf) != 2 or not a.uf.isalpha():
        p.error("--uf deve ter duas letras")
    if a.every and not a.apply:
        p.error("--every exige --apply")
    if not a.apply and not a.output:
        p.error("informe --apply (grava no catálogo) ou --output (gera CSV)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    share = rfb.Share(a.token)
    if not a.every:
        print(json.dumps(run_once(a, share), ensure_ascii=False, indent=2))
        return 0
    while True:
        wait = a.every
        try:
            stats = run_once(a, share, only_new=True)
            if stats:
                LOGGER.info("%s", json.dumps(stats, ensure_ascii=False))
        except (OSError, ValueError, KeyError, SyntaxError, zipfile.BadZipFile, sqlite3.Error) as exc:
            LOGGER.error("Importação do CNPJ falhou, nova tentativa em 1 h: %s", exc)
            wait = 3600
        time.sleep(wait)


if __name__ == "__main__":
    raise SystemExit(main())
