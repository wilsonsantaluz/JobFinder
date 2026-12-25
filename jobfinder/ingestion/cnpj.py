"""Importa empresas de tecnologia (uma UF ou o Brasil) a partir dos dados abertos do CNPJ.

O site de cada empresa vem do domínio do e-mail cadastrado. O endereço de e-mail em si nunca é guardado.
"""
import csv
import io
import re
import time
import zipfile

from jobfinder.domain.text import norm
from jobfinder.ingestion.discovery import add_company

ALL = "BR"                                        # o Brasil inteiro
PRIORITY = {"demais": 1, "pequeno": 2}            # ordem de visita; micro e sem porte ficam por último (3)
SCHEMA_IMPORTS = """CREATE TABLE IF NOT EXISTS cnpj_imports (
 uf TEXT NOT NULL, month TEXT NOT NULL, imported_at REAL NOT NULL, companies INTEGER NOT NULL,
 PRIMARY KEY(uf,month))"""

ACTIVE = "02"
TECH_DIVISION = "62"                              # serviços de tecnologia da informação
TECH_CLASSES = ("6311900", "6319400")             # hospedagem/processamento de dados e portais
MAX_COMPANIES_PER_DOMAIN = 3                      # acima disso o e-mail é de contador, incubadora etc.
FREE_MAIL = frozenset((
    "gmail.com", "hotmail.com", "hotmail.com.br", "outlook.com", "outlook.com.br", "live.com", "msn.com",
    "yahoo.com", "yahoo.com.br", "ymail.com", "icloud.com", "me.com", "aol.com", "bol.com.br", "uol.com.br",
    "terra.com.br", "ig.com.br", "globo.com", "globomail.com", "r7.com", "zipmail.com.br", "oi.com.br",
    "veloxmail.com.br", "protonmail.com", "proton.me", "bing.com", "gmail.com.br", "hotmai.com", "gmai.com"))
ACCOUNTANT = re.compile(r"contab|contad|escritorio")
DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
CPF_SUFFIX = re.compile(r"\s+\d{11}$")            # razão social de MEI termina com o CPF do titular


def rows(path):
    """Linhas do CSV (latin-1, ';') contido no ZIP, sem extrair para o disco."""
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            with archive.open(name) as raw:
                text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
                yield from csv.reader((line.replace("\0", "") for line in text), delimiter=";")


def is_tech(cnae):
    return cnae.startswith(TECH_DIVISION) or cnae in TECH_CLASSES


def email_domain(email):
    """Domínio próprio do e-mail, ou '' para provedor gratuito, contabilidade ou endereço inválido."""
    _, at, domain = email.strip().lower().rpartition("@")
    domain = domain.strip(" .").removeprefix("www.")
    if not at or not DOMAIN.match(domain) or domain in FREE_MAIL or ACCOUNTANT.search(domain):
        return ""
    return domain


class Collector:
    """Duas passadas pelos Estabelecimentos, para o Brasil caber em pouca memória.

    `feed` guarda as empresas de tecnologia; `count` conta, só para os domínios delas, quantos CNPJs os usam.
    """

    def __init__(self, uf):
        self.uf = uf.upper()
        self.bases = set()                        # CNPJs básicos de tecnologia
        self.tech = {}                            # os que têm domínio próprio
        self.owners = {}                          # domínio candidato -> CNPJs básicos (de qualquer atividade)

    def _wanted(self, row):
        return len(row) >= 28 and row[5] == ACTIVE and (self.uf == ALL or row[19] == self.uf)

    def feed(self, lines):
        for row in lines:
            if not self._wanted(row) or not is_tech(row[11]):
                continue
            base, domain = row[0], email_domain(row[27])
            self.bases.add(base)
            if domain and (base not in self.tech or row[3] == "1"):     # a matriz prevalece
                self.tech[base] = {"cnpj_basico": base, "trade": row[4].strip(), "cnae": row[11],
                                   "city_code": row[20], "domain": domain}
                self.owners.setdefault(domain, set())

    def count(self, lines):
        for row in lines:
            if not self._wanted(row):
                continue
            owners = self.owners.get(email_domain(row[27]))
            if owners is not None and len(owners) <= MAX_COMPANIES_PER_DOMAIN:
                owners.add(row[0])

    def with_own_domain(self):
        """Uma empresa por domínio exclusivo."""
        chosen = {}
        for base in sorted(self.tech):
            company = self.tech[base]
            if len(self.owners[company["domain"]]) <= MAX_COMPANIES_PER_DOMAIN:
                chosen.setdefault(company["domain"], company)
        return list(chosen.values())

    def stats(self):
        return {"uf": self.uf, "empresas_de_tecnologia_ativas": len(self.bases),
                "com_email_de_dominio_proprio": len(self.tech),
                "dominios_para_visitar": len(self.with_own_domain())}


def add_names(companies, lines):
    """Completa razão social e porte a partir dos arquivos de Empresas."""
    wanted = {c["cnpj_basico"]: c for c in companies}
    for row in lines:
        company = wanted.get(row[0]) if len(row) > 5 else None
        if company:
            company["legal"] = CPF_SUFFIX.sub("", row[1].strip())
            company["size"] = {"01": "micro", "03": "pequeno", "05": "demais"}.get(row[5], "")


def display_name(company):
    return company.get("trade") or company.get("legal") or company["domain"].split(".")[0]


def export_csv(companies, cities, path):
    def safe(value):                              # planilhas executam células que começam com = + - @
        return "'" + value if value.startswith(("=", "+", "-", "@")) else value
    with open(path, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("nome", "dominio", "cidade", "cnae", "porte", "razao_social"))
        for c in sorted(companies, key=lambda c: norm(display_name(c))):
            writer.writerow([safe(x) for x in (display_name(c), c["domain"], cities.get(c["city_code"], ""),
                                               c["cnae"], c.get("size", ""), c.get("legal", ""))])


def already_imported(db, uf, month):
    db.execute(SCHEMA_IMPORTS)
    return db.execute("SELECT 1 FROM cnpj_imports WHERE uf=? AND month=?", (uf, month)).fetchone() is not None


def import_companies(db, companies, uf, month, source_url, clock=time.time):
    """Grava as empresas novas com a prioridade de visita pelo porte e marca o mês como importado."""
    added = 0
    with db:
        db.execute(SCHEMA_IMPORTS)
        for c in companies:
            if add_company(db, display_name(c), "https://" + c["domain"], "Tecnologia (CNPJ)",
                           source_url, "CNPJ " + c["cnpj_basico"]):
                added += 1
                db.execute("INSERT OR IGNORE INTO company_priority VALUES(?,?)",
                           (c["domain"].removeprefix("www."), PRIORITY.get(c.get("size"), 3)))
        db.execute("INSERT OR REPLACE INTO cnpj_imports VALUES(?,?,?,?)", (uf, month, clock(), added))
    return added
