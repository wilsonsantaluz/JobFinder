"""Continuous employer catalog expansion (no job portals, no applications)."""
import argparse
import csv
import json
import logging
import re
import sqlite3
import time
import uuid
import ats
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from company_discovery import (
    SCHEMA_KB, SCHEMA, DiscoveryClient, Document, add_company, canonical,
    domain_key, member_links, norm, safe_url, same_site, SOCIAL,
    run_discovery, positive,
)

LOGGER = logging.getLogger("jobfinder.catalog")
QUEUE_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_tasks (
 id INTEGER PRIMARY KEY, source TEXT NOT NULL, url TEXT NOT NULL,
 kind TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'pending',
 next_due REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
 lease_until REAL, lease_token TEXT, last_checked REAL, last_error TEXT,
 UNIQUE(source,url,kind)
);
CREATE INDEX IF NOT EXISTS idx_catalog_due ON catalog_tasks(state,next_due);
CREATE TABLE IF NOT EXISTS catalog_events (
 id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL REFERENCES catalog_tasks(id),
 checked_at REAL NOT NULL, state TEXT NOT NULL, discovered INTEGER NOT NULL,
 reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS company_leads (
 source TEXT NOT NULL, profile_url TEXT NOT NULL, name TEXT NOT NULL,
 state TEXT NOT NULL, domain TEXT, observed_at REAL NOT NULL, reason TEXT NOT NULL,
 PRIMARY KEY(source,profile_url)
);
CREATE TABLE IF NOT EXISTS catalog_cycles (
 id INTEGER PRIMARY KEY, started_at REAL NOT NULL, finished_at REAL,
 tasks_processed INTEGER NOT NULL DEFAULT 0, new_companies INTEGER NOT NULL DEFAULT 0,
 visited INTEGER NOT NULL DEFAULT 0
);
"""

def connect(path):
    db=sqlite3.connect(path, timeout=30)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(SCHEMA+SCHEMA_KB+QUEUE_SCHEMA)
    ats.ensure_schema(db)
    return db

def enqueue(db,source,url,kind,label="",due=0):
    url=canonical(url)
    return db.execute("""INSERT OR IGNORE INTO catalog_tasks(source,url,kind,label,next_due)
                        VALUES(?,?,?,?,?)""",(source,url,kind,label,due)).rowcount

def claim(db,now,lease_seconds=900):
    """Atomic claim, including recovery after a worker dies."""
    token=uuid.uuid4().hex
    db.execute("BEGIN IMMEDIATE")
    try:
        row=db.execute("""SELECT id FROM catalog_tasks
          WHERE (state IN ('pending','retry') AND next_due<=?)
             OR (state='running' AND lease_until<=?)
          ORDER BY next_due,id LIMIT 1""",(now,now)).fetchone()
        if row is None:
            db.commit()
            return None
        db.execute("""UPDATE catalog_tasks SET state='running',lease_token=?,lease_until=?
                      WHERE id=?""",(token,now+lease_seconds,row["id"]))
        task=dict(db.execute("SELECT * FROM catalog_tasks WHERE id=?",(row["id"],)).fetchone())
        db.commit()
        return task
    except BaseException:
        db.rollback()
        raise

def retry_after(exc,now):
    if not isinstance(exc,HTTPError) or not exc.headers:
        return 0
    value=exc.headers.get("Retry-After")
    if not value:
        return 0
    try:
        return max(0,int(value))
    except ValueError:
        try:
            return max(0,parsedate_to_datetime(value).timestamp()-now)
        except (ValueError,TypeError,OverflowError):
            return 0

def finish(db,task,now,success,count,reason,refresh_seconds=86400,delay=0):
    """Lease-token check prevents stale workers from overwriting another worker."""
    if success:
        state, attempts, due = "pending",0,now+refresh_seconds
    else:
        attempts=task["attempts"]+1
        state="retry"
        due=now+max(delay,min(7*86400,300*(2**min(attempts-1,10))))
    result=db.execute("""UPDATE catalog_tasks SET state=?,attempts=?,next_due=?,
      lease_until=NULL,lease_token=NULL,last_checked=?,last_error=?
      WHERE id=? AND lease_token=?""",
      (state,attempts,due,now,None if success else str(reason)[:2000],task["id"],task["lease_token"]))
    if result.rowcount != 1:
        raise RuntimeError("Lease expirado ou substituído; descartando resultado")
    db.execute("INSERT INTO catalog_events(task_id,checked_at,state,discovered,reason) VALUES(?,?,?,?,?)",
        (task["id"],now,"ok" if success else "retry",count,str(reason)[:2000]))
    return due

def candidate_site(raw,base):
    """HTTPS candidates only; an HTTP link is an observed lead, not proof HTTPS works."""
    raw=raw.strip()
    if raw.startswith("www."):
        raw="https://"+raw
    url=urljoin(base,raw)
    p=urlsplit(url)
    if p.scheme=="http":
        url=urlunsplit(("https",p.netloc,p.path,p.query,p.fragment))
    try:
        url=canonical(url)
        host=safe_url(url)
        if len(host.rsplit(".",1)[-1])<2:
            return None
        if same_site(host,safe_url(base)) or any(same_site(host,x) for x in SOCIAL):
            return None
        return url
    except (ValueError,TypeError):
        return None

class TableParser(HTMLParser):
    """Extract cell text and links; consume only explicitly named company/site tables."""
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.tables=[]; self.table=None; self.row=None; self.cell=None
        self.feed(html)
    def handle_starttag(self,tag,attrs):
        if tag=="table":
            self.table=[]
        elif tag=="tr" and self.table is not None:
            self.row=[]
        elif tag in ("th","td") and self.row is not None:
            self.cell=[[],[]]
        elif tag=="a" and self.cell is not None:
            href=dict(attrs).get("href")
            if href:
                self.cell[1].append(href)
    def handle_data(self,data):
        if self.cell is not None:
            self.cell[0].append(data)
    def handle_endtag(self,tag):
        if tag in ("th","td") and self.cell is not None and self.row is not None:
            self.row.append((" ".join(" ".join(self.cell[0]).split()),self.cell[1]))
            self.cell=None
        elif tag=="tr" and self.row is not None and self.table is not None:
            self.table.append(self.row); self.row=None
        elif tag=="table" and self.table is not None:
            self.tables.append(self.table); self.table=None

class HeadingMemberParser(HTMLParser):
    """Association cards: company heading followed by explicit member website link."""
    def __init__(self,markup,base):
        super().__init__(convert_charrefs=True)
        self.base=base
        self.heading=None
        self.name=""
        self.anchor=None
        self.members=[]
        self.feed(markup)
    def handle_starttag(self,tag,attrs):
        if tag in ("h1","h2","h3","h4","h5","h6"):
            self.name=""
            self.heading=[] if tag=="h4" else None
        elif tag=="a" and self.name:
            href=dict(attrs).get("href")
            if href:
                self.anchor=[href,dict(attrs).get("aria-label",""),[]]
    def handle_data(self,data):
        if self.heading is not None:
            self.heading.append(data)
        if self.anchor is not None:
            self.anchor[2].append(data)
    def handle_endtag(self,tag):
        if tag=="h4" and self.heading is not None:
            self.name=" ".join(" ".join(self.heading).split())
            self.heading=None
        elif tag=="a" and self.anchor is not None:
            href,label,parts=self.anchor
            self.anchor=None
            label=norm(" ".join((label or " ".join(parts)).split()))
            if label=="site do associado" and self.name:
                url=candidate_site(href,self.base)
                if url:
                    self.members.append((self.name,url))
                    self.name=""

def heading_members(markup,base):
    return HeadingMemberParser(markup,base).members

def table_members(html,base):
    for table in TableParser(html).tables:
        if not table:
            continue
        header=[norm(cell[0]) for cell in table[0]]
        name_idx=next((i for i,x in enumerate(header) if x in ("associada","associado","empresa","nome")),None)
        site_idx=next((i for i,x in enumerate(header) if x in ("site","website","site oficial")),None)
        if name_idx is None or site_idx is None:
            continue
        for row in table[1:]:
            if len(row)<=max(name_idx,site_idx):
                continue
            name=row[name_idx][0].strip()
            text,links=row[site_idx]
            if not name:
                continue
            raw_values=links or [text]
            for raw in raw_values:
                if not raw.startswith(("www.","http://","https://")):
                    continue
                url=candidate_site(raw,base)
                if url:
                    yield name,url
                    break

ACATE_PROFILE="/associados/associado/"
def acate_links(html,base):
    profiles={}; pages=set()
    for href,label in Document(html).links:
        try:
            url=canonical(urljoin(base,href))
            if not same_site(safe_url(url),safe_url(base)):
                continue
            p=urlsplit(url)
            if p.path.rstrip("/")==ACATE_PROFILE.rstrip("/") and parse_qs(p.query).get("a"):
                if label and norm(label) not in ("saiba mais","ver mais","leia mais"):
                    profiles[url]=label
            elif p.path.rstrip("/")=="/associados":
                pg=parse_qs(p.query).get("pg",[])
                if pg and pg[0].isdigit() and 1<=int(pg[0])<=10000:
                    pages.add(url)
        except (ValueError,TypeError):
            continue
    return profiles,pages

def profile_websites(html,base):
    """Profile must explicitly label its company site, not arbitrary footer links."""
    candidates=set()
    for href,label in Document(html).links:
        text=norm(label).strip()
        if not (text in ("site","website","site oficial","visitar site","acessar site","site da empresa","site do associado")
                or text.startswith(("www.","http://","https://"))):
            continue
        url=candidate_site(href,base)
        if url:
            candidates.add(url)
    return candidates

def upsert_lead(db,source,url,name,state,domain,now,reason):
    db.execute("""INSERT INTO company_leads VALUES(?,?,?,?,?,?,?)
      ON CONFLICT(source,profile_url) DO UPDATE SET name=excluded.name,state=excluded.state,
        domain=excluded.domain,observed_at=excluded.observed_at,reason=excluded.reason""",
      (source,url,name,state,domain,now,reason))

def load_sources(config):
    sources={}
    for item in config.get("directories",[]):
        if item.get("adapter") in ("member_links","member_table","acate_profiles","heading_members"):
            sources[item["name"]]=item
    return sources

def initialize(db,config):
    with db:
        new=sum(add_company(db,s["name"],s["homepage"],s["sector"],s["evidence_url"]) for s in config.get("seeds",[]))
        for name,source in load_sources(config).items():
            kind="acate_listing" if source["adapter"]=="acate_profiles" else source["adapter"]
            enqueue(db,name,source["url"],kind)
    return new

def fetch_task(client,task,source):
    # Enforce same institutional source even after redirects.
    if not same_site(safe_url(task["url"]),domain_key(safe_url(source["url"]))):
        raise ValueError("Tarefa fora do domínio da fonte")
    html,base=client.page(task["url"])
    if not same_site(safe_url(base),domain_key(safe_url(source["url"]))):
        raise ValueError("Redirecionamento externo")
    return html,base

def process(db,client,task,source,clock=time.time):
    count=0
    try:
        html,base=fetch_task(client,task,source)
        now=clock()
        kind=task["kind"]
        members=[]
        profiles={}; pages=set()
        if kind=="member_links":
            members=list(member_links(html,base))
            if not members:
                raise ValueError("Nenhum membro rotulado; HTML dinâmico ou layout alterado")
        elif kind=="member_table":
            members=list(table_members(html,base))
            if not members:
                raise ValueError("Tabela de associados não localizada ou vazia")
        elif kind=="heading_members":
            members=heading_members(html,base)
            if not members:
                raise ValueError("Nenhum cartão com site de associado encontrado")
        elif kind=="acate_listing":
            profiles,pages=acate_links(html,base)
            if not profiles:
                raise ValueError("Nenhum perfil na listagem; não concluir catálogo vazio")
        elif kind=="acate_profile":
            sites=profile_websites(html,base)
            if len(sites)!=1:
                with db:
                    # Record unresolved candidates instead of inventing a domain.
                    upsert_lead(db,task["source"],task["url"],task["label"],"needs_review",None,now,
                                f"{len(sites)} sites explícitos encontrados; revisar")
                    finish(db,task,now,True,0,"Perfil requer revisão",refresh_seconds=7*86400)
                return 0
            members=[(task["label"],next(iter(sites)))]
        else:
            raise ValueError("Adaptador desconhecido")
        with db:
            active=db.execute("SELECT lease_token FROM catalog_tasks WHERE id=?",(task["id"],)).fetchone()
            if active is None or active[0]!=task["lease_token"]:
                return 0
            for name,url in members:
                count+=add_company(db,name,url,source["sector"],base,name)
            for url,label in profiles.items():
                enqueue(db,task["source"],url,"acate_profile",label,due=now)
                db.execute("INSERT OR IGNORE INTO company_leads VALUES(?,?,?,?,?,?,?)",
                    (task["source"],url,label,"pending",None,now,"Perfil observado na listagem"))
            for url in pages:
                enqueue(db,task["source"],url,"acate_listing",due=now)
            if kind=="acate_profile":
                upsert_lead(db,task["source"],task["url"],task["label"],"site_found",
                            domain_key(safe_url(members[0][1])),now,"Site declarado pelo perfil institucional")
            refresh=7*86400 if kind in ("acate_listing","acate_profile") else 86400
            finish(db,task,now,True,count,f"{len(members)} membros, {len(profiles)} perfis, {len(pages)} páginas",refresh)
        return count
    except (OSError,ValueError,TypeError,KeyError) as exc:
        now=clock()
        delay=retry_after(exc,now)
        if isinstance(exc,HTTPError) and exc.code in (429,503):
            delay=max(delay,1800)
        if isinstance(exc,PermissionError) or (isinstance(exc,HTTPError) and exc.code in (401,403)):
            delay=max(delay,86400)
        with db:
            due=finish(db,task,now,False,0,str(exc),delay=delay)
            if delay:
                # Avoid hammering other queued pages of the rate-limited source.
                db.execute("""UPDATE catalog_tasks SET next_due=max(next_due,?)
                    WHERE source=? AND state IN ('pending','retry')""",(due,task["source"]))
        return 0

def cycle(db,client,config,task_limit,visit_limit,page_budget,revisit_hours,boards=0,probes=0,seeds=None,ats_client=None):
    sources=load_sources(config)
    added=initialize(db,config)
    now=time.time()
    with db:
        cycle_id=db.execute("INSERT INTO catalog_cycles(started_at) VALUES(?)",(now,)).lastrowid
        # Disabled or removed sources remain in history but cannot be claimed.
        if sources:
            marks=",".join("?" for _ in sources)
            db.execute(f"UPDATE catalog_tasks SET state='disabled' WHERE source NOT IN ({marks}) AND state!='running'",tuple(sources))
            db.execute(f"UPDATE catalog_tasks SET state='pending' WHERE source IN ({marks}) AND state='disabled'",tuple(sources))
        else:
            db.execute("UPDATE catalog_tasks SET state='disabled' WHERE state!='running'")
    processed=0
    for _ in range(task_limit):
        task=claim(db,time.time())
        if not task:
            break
        if task["source"] not in sources:
            with db:
                db.execute("UPDATE catalog_tasks SET state='disabled',lease_token=NULL,lease_until=NULL WHERE id=? AND lease_token=?",(task["id"],task["lease_token"]))
            continue
        added+=process(db,client,task,sources[task["source"]])
        processed+=1
    visited=0
    if visit_limit:
        from datetime import timedelta
        cutoff=(datetime.now(timezone.utc)-timedelta(hours=revisit_hours)).isoformat()
        result=run_discovery(db,client,{"seeds":[],"directories":[]},visit_limit,page_budget,due_before=cutoff)
        visited=result["visited"]
    vagas=None
    if boards or probes:
        try:
            vagas=ats.sync(db,ats_client or client,boards,probes,seeds)
        except (sqlite3.Error,OSError,ValueError) as exc:
            LOGGER.error("Sincronização de vagas falhou: %s",exc)
    with db:
        db.execute("UPDATE catalog_cycles SET finished_at=?,tasks_processed=?,new_companies=?,visited=? WHERE id=?",
                   (time.time(),processed,added,visited,cycle_id))
    return {"cycle":cycle_id,"tasks_processed":processed,"new_companies":added,"visited":visited,"vagas":vagas,**status(db)}

def status(db):
    return {"companies":db.execute("SELECT count(*) FROM companies").fetchone()[0],
            "leads":dict(db.execute("SELECT state,count(*) FROM company_leads GROUP BY state").fetchall()),
            "queue":dict(db.execute("SELECT state,count(*) FROM catalog_tasks GROUP BY state").fetchall()),
            "career_sources":db.execute("SELECT count(*) FROM career_sources").fetchone()[0],
            "company_states":dict(db.execute("SELECT state,count(*) FROM companies GROUP BY state").fetchall()),
            "ats_boards":dict(db.execute("SELECT state,count(*) FROM ats_boards GROUP BY state").fetchall()),
            "postings":dict(db.execute("SELECT status,count(*) FROM postings GROUP BY status").fetchall())}

def export_csv(db,path):
    rows=db.execute("""SELECT c.domain,c.name,c.homepage,c.sector,c.state,c.discovered_at,c.last_checked,
      (SELECT group_concat(e.source_url,'; ') FROM company_evidence e WHERE e.domain=c.domain) AS evidence_urls
      FROM companies c ORDER BY c.name""")
    with open(path,"w",encoding="utf-8-sig",newline="") as file:
        writer=csv.writer(file)
        writer.writerow([d[0] for d in rows.description])
        for row in rows:
            # Avoid formula injection when opening untrusted directory data in Excel.
            writer.writerow([("'"+v if isinstance(v,str) and v.startswith(("=","+","-","@","\t","\r")) else v) for v in row])

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="jobfinder.sqlite3")
    p.add_argument("--config",default="discovery_sources.json")
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("init")
    sub.add_parser("status")
    exp=sub.add_parser("export")
    exp.add_argument("--output",default="companies_export.csv")
    run=sub.add_parser("run")
    run.add_argument("--once",action="store_true")
    run.add_argument("--interval",type=positive,default=900,help="segundos entre rodadas")
    run.add_argument("--tasks",type=positive,default=20)
    run.add_argument("--visits",type=int,default=30,help="0 apenas expande catálogo")
    run.add_argument("--page-budget",type=positive,default=6)
    run.add_argument("--revisit-hours",type=positive,default=48)
    run.add_argument("--boards",type=int,default=40,help="boards de ATS relidos por rodada (0 desliga)")
    run.add_argument("--probes",type=int,default=25,help="empresas sondadas por rodada para achar boards (0 desliga)")
    run.add_argument("--seeds",default="ats_seeds.json")
    a=p.parse_args()
    if a.command=="run" and a.visits<0:
        p.error("--visits deve ser >= 0")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    db=connect(a.db)
    try:
        if a.command=="status":
            print(json.dumps(status(db),ensure_ascii=False,indent=2))
            return 0
        if a.command=="export":
            export_csv(db,a.output)
            print(a.output)
            return 0
        config=json.loads(Path(a.config).read_text(encoding="utf-8"))
        if a.command=="init":
            print(json.dumps({"new_companies":initialize(db,config),**status(db)},ensure_ascii=False))
            return 0
        client=DiscoveryClient()
        ats_client=DiscoveryClient(interval=1.0)
        ats_client.max_bytes=25_000_000
        seeds=str(Path(a.config).with_name(a.seeds)) if a.command=="run" else None
        while True:
            result=cycle(db,client,config,a.tasks,a.visits,a.page_budget,a.revisit_hours,a.boards,a.probes,seeds,ats_client)
            LOGGER.info("%s",json.dumps(result,ensure_ascii=False))
            if a.once:
                break
            time.sleep(a.interval)
    except KeyboardInterrupt:
        LOGGER.info("Interrompido; fila persistida, leases vencidos são retomados.")
    finally:
        db.close()
    return 0

if __name__=="__main__":
    raise SystemExit(main())
