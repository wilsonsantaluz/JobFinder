"""Company-first discovery and persistent evidence. Standard library only."""
import argparse
import hashlib
import ipaddress
import json
import re
import socket
import sqlite3
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.error import HTTPError
from argparse import ArgumentTypeError

from jobfinder import Client, BLOCKED, norm, utcnow, check_url, candidate, classify_application, SCHEMA, scan_board

SCHEMA_KB = """
CREATE TABLE IF NOT EXISTS companies (
 domain TEXT PRIMARY KEY, name TEXT NOT NULL, homepage TEXT NOT NULL,
 sector TEXT NOT NULL, discovered_at TEXT NOT NULL, last_checked TEXT,
 state TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS company_evidence (
 domain TEXT NOT NULL REFERENCES companies(domain), source_url TEXT NOT NULL,
 label TEXT NOT NULL, observed_at TEXT NOT NULL,
 PRIMARY KEY(domain, source_url)
);
CREATE TABLE IF NOT EXISTS career_sources (
 domain TEXT NOT NULL REFERENCES companies(domain), url TEXT NOT NULL,
 adapter TEXT NOT NULL, board TEXT, evidence_url TEXT NOT NULL,
 first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, state TEXT NOT NULL,
 PRIMARY KEY(domain,url)
);
CREATE TABLE IF NOT EXISTS discovery_runs (
 id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
 discovered INTEGER NOT NULL DEFAULT 0, visited INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS observations (
 id INTEGER PRIMARY KEY, run_id INTEGER REFERENCES discovery_runs(id),
 domain TEXT, url TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
 reason TEXT NOT NULL, checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS native_jobs (
 domain TEXT NOT NULL REFERENCES companies(domain), url TEXT NOT NULL,
 title TEXT NOT NULL, location TEXT NOT NULL, description TEXT NOT NULL,
 published TEXT, expires TEXT, state TEXT NOT NULL, evidence TEXT NOT NULL,
 first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, run_id INTEGER NOT NULL,
 PRIMARY KEY(domain,url)
);
CREATE INDEX IF NOT EXISTS idx_company_rotation ON companies(last_checked);
CREATE INDEX IF NOT EXISTS idx_native_jobs_run ON native_jobs(run_id,state);
"""
SOCIAL=("facebook.com","instagram.com","linkedin.com","youtube.com","twitter.com","x.com",
        "google.com","maps.google.com","whatsapp.com","wa.me","tiktok.com","github.com",
        "indeed.com","glassdoor.com","catho.com.br","infojobs.com.br","linktr.ee",
        "jobs.lever.co","greenhouse.io","ashbyhq.com","quickin.io","workdayjobs.com",
        "gupy.io","recruitee.com","workable.com","smartrecruiters.com")
CAREER = re.compile(r"trabalhe.conosco|venha.fazer.parte|carreiras?|oportunidades|area.do.candidato|"
                    r"talentos|careers?|join.us|jobs|work.with.us|vagas", re.I)
MEMBER = re.compile(r"^(?:acessar o site d[eaou]s?\s+(.+?)|visit the\s+(.+?)\s+website)"
                    r"(?:\s*\([^)]*\))?$", re.I)
ATS = {"job-boards.greenhouse.io","boards.greenhouse.io","jobs.lever.co","jobs.ashbyhq.com",
       "jobs.quickin.io","apply.workable.com","jobs.smartrecruiters.com","careers.smartrecruiters.com"}
ATS_SUFFIX = (".recruitee.com", ".gupy.io")

def is_ats_host(host):
    return host in ATS or host.endswith(ATS_SUFFIX)

def domain_key(host):
    host = host.lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host

def same_site(host, domain):
    host = domain_key(host)
    domain = domain_key(domain)
    return host == domain or host.endswith("." + domain)

def safe_url(url):
    host = check_url(url)
    parsed = urlsplit(url)
    if parsed.port not in (None,443) or "." not in host:
        raise ValueError("URL não pública ou porta não autorizada")
    if host.endswith((".local",".internal",".localhost",".test")):
        raise ValueError("Domínio local")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("Endereços IP diretos não permitidos")
    return host

def canonical(url):
    host = safe_url(url)
    p = urlsplit(url)
    return urlunsplit(("https",host,p.path or "/",p.query,""))

def assert_public_dns(host):
    addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("DNS aponta para rede não pública")

class DiscoveryClient(Client):
    """No cross-domain redirect; validate DNS and rate-limit each explicit request."""
    def __init__(self, interval=1.0):
        from urllib.request import HTTPRedirectHandler, build_opener
        class NoRedirect(HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):
                return None
        super().__init__(interval)
        self.opener=build_opener(NoRedirect())

    def get(self,url):
        host=safe_url(url)
        for _ in range(5):
            assert_public_dns(safe_url(url))
            try:
                return super().get(url)
            except HTTPError as exc:
                if exc.code not in (301,302,303,307,308) or not exc.headers.get("Location"):
                    raise
                target=canonical(urljoin(url,exc.headers["Location"]))
                if domain_key(safe_url(target)) != domain_key(host):
                    raise ValueError("Redirecionamento externo exige revisão: "+target)
                url=target
        raise ValueError("Excesso de redirecionamentos")

class Document(HTMLParser):
    def __init__(self, markup):
        super().__init__(convert_charrefs=True)
        self.links=[]
        self.anchor=None
        self.ld=[]
        self.script=None
        self.feed(markup)
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="a" and attrs.get("href"):
            self.anchor=[attrs["href"],attrs.get("aria-label") or attrs.get("title") or "",[]]
        if tag=="script" and attrs.get("type","").lower()=="application/ld+json":
            self.script=[]
    def handle_data(self,data):
        if self.anchor is not None:
            self.anchor[2].append(data)
        if self.script is not None:
            self.script.append(data)
    def handle_endtag(self,tag):
        if tag=="a" and self.anchor is not None:
            href,label,text=self.anchor
            self.links.append((href,label or " ".join(text).strip()))
            self.anchor=None
        if tag=="script" and self.script is not None:
            try:
                self.ld.append(json.loads("".join(self.script)))
            except ValueError:
                pass
            self.script=None

def member_links(markup,base):
    """Only clearly labelled official member website anchors, not arbitrary directory links."""
    for href,label in Document(markup).links:
        m=MEMBER.match(" ".join(label.split()))
        if not m:
            continue
        try:
            url=canonical(urljoin(base,href))
            host=safe_url(url)
            if same_site(host,safe_url(base)) or any(same_site(host,x) for x in SOCIAL):
                continue
        except ValueError:
            continue
        yield (m.group(1) or m.group(2),url)

def add_company(db,name,homepage,sector,source,label=""):
    homepage=canonical(homepage)
    host=domain_key(safe_url(homepage))
    if any(same_site(host,x) for x in SOCIAL):
        return False
    now=utcnow()
    cursor=db.execute("INSERT OR IGNORE INTO companies(domain,name,homepage,sector,discovered_at) VALUES(?,?,?,?,?)",
                 (host,name,homepage,sector,now))
    db.execute("""INSERT INTO company_evidence VALUES(?,?,?,?)
                  ON CONFLICT(domain,source_url) DO UPDATE SET observed_at=excluded.observed_at""",
               (host,source,label or name,now))
    return cursor.rowcount==1

def observe(db,run,domain,url,kind,state,reason):
    db.execute("INSERT INTO observations(run_id,domain,url,kind,state,reason,checked_at) VALUES(?,?,?,?,?,?,?)",
               (run,domain,url,kind,state,str(reason)[:2000],utcnow()))

def discover_directory(db,client,run,source):
    try:
        markup,base=client.page(source["url"])
        if not same_site(safe_url(base),safe_url(source["url"])):
            raise ValueError("Diretório redirecionado para outra origem")
        links=list(member_links(markup,base))
        added=sum(add_company(db,name,url,source["sector"],base,name) for name,url in links)
        observe(db,run,None,base,"directory","ok" if links else "uncertain",f"{len(links)} links de associados; {added} novos")
        return added
    except (OSError,ValueError,KeyError) as exc:
        observe(db,run,None,source["url"],"directory","error",exc)
        return 0

def adapter_for(url):
    host=safe_url(url)
    path=urlsplit(url).path.strip("/").split("/")
    if host in ("boards.greenhouse.io","job-boards.greenhouse.io") and path and re.fullmatch(r"[A-Za-z0-9_-]+",path[0]):
        return "greenhouse",path[0]
    first=path[0] if path and path[0] else None
    slug=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}")
    if host=="jobs.lever.co" and first and slug.fullmatch(first):
        return "lever",first
    if host=="jobs.ashbyhq.com" and first and slug.fullmatch(first):
        return "ashby",first
    if host=="apply.workable.com" and first and slug.fullmatch(first):
        return "workable",first
    if host in ("jobs.smartrecruiters.com","careers.smartrecruiters.com") and first and slug.fullmatch(first):
        return "smartrecruiters",first
    for suffix,name in ((".recruitee.com","recruitee"),(".gupy.io","gupy")):
        if host.endswith(suffix):
            label=host[:-len(suffix)]
            if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}",label) and label not in ("portal","www","careers","jobs","api"):
                return name,label
    if is_ats_host(host):
        return "unsupported_ats",None
    return "native",None

def career_links(markup,base,domain):
    links={}
    for href,label in Document(markup).links:
        try:
            url=canonical(urljoin(base,href))
            host=safe_url(url)
        except ValueError:
            continue
        if not (same_site(host,domain) or is_ats_host(host)):
            continue
        if CAREER.search(norm(label+" "+urlsplit(url).path+" "+host)) or is_ats_host(host) or candidate(label, ""):
            # Skip obvious content/social links and preserve query for sites using IDs.
            if urlsplit(url).path.lower().endswith((".pdf",".jpg",".png",".zip")):
                continue
            links[url]=label
    return links

def store_career(db,domain,url,origin,state):
    adapter,board=adapter_for(url)
    if adapter=="greenhouse":
        url="https://job-boards.greenhouse.io/"+board
    now=utcnow()
    db.execute("""INSERT INTO career_sources VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(domain,url) DO UPDATE SET last_seen=excluded.last_seen,state=excluded.state,
        evidence_url=excluded.evidence_url""",(domain,url,adapter,board,origin,now,now,state))

def walk_json(value):
    if isinstance(value,list):
        for item in value:
            yield from walk_json(item)
    elif isinstance(value,dict):
        kind=value.get("@type",[])
        if "JobPosting" in ([kind] if isinstance(kind,str) else kind if isinstance(kind,list) else []):
            yield value
        if "@graph" in value:
            yield from walk_json(value["@graph"])

def location_text(j):
    loc=j.get("jobLocation") or []
    loc=loc if isinstance(loc,list) else [loc]
    parts=[]
    for item in loc:
        if isinstance(item,dict) and isinstance(item.get("address"),dict):
            a=item["address"]
            parts.extend(str(a[k]) for k in ("addressLocality","addressRegion","addressCountry") if a.get(k))
    if j.get("jobLocationType"):
        parts.append(str(j["jobLocationType"]))
    return ", ".join(parts)

def expired(value):
    if not value:
        return False
    try:
        d=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        if "T" not in str(value):
            return d.date()<datetime.now(timezone.utc).date()
        if d.tzinfo is None:
            return False
        return d<datetime.now(timezone.utc)
    except ValueError:
        return False

def extract_native(db,run,company,url,markup):
    """JSON-LD is publication evidence; require current application evidence separately."""
    domain=company["domain"]
    found=0
    for j in (j for doc in Document(markup).ld for j in walk_json(doc)):
        title=j.get("title")
        if not isinstance(title,str) or not candidate(title,location_text(j)):
            continue
        org=j.get("hiringOrganization") or {}
        name=org.get("name","") if isinstance(org,dict) else ""
        org_url=org.get("sameAs") or org.get("url") if isinstance(org,dict) else None
        matches=bool(name and norm(name)==norm(company["name"]))
        if isinstance(org_url,str):
            try:
                matches=matches or same_site(safe_url(org_url),domain)
            except ValueError:
                pass
        try:
            target=canonical(urljoin(url,j.get("url") or url))
            if not same_site(safe_url(target),domain):
                continue
        except (ValueError,TypeError):
            continue
        # Never certify a job from a list item or another employer's metadata.
        if target!=canonical(url) or not matches:
            state,why="uncertain","Identidade do empregador ou página de detalhe não confirmada"
        elif expired(j.get("validThrough")):
            state,why="closed","validThrough expirado"
        else:
            state,why=classify_application(markup)
        now=utcnow()
        db.execute("""INSERT INTO native_jobs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(domain,url) DO UPDATE SET title=excluded.title, location=excluded.location,
          description=excluded.description,published=excluded.published,expires=excluded.expires,
          state=excluded.state,evidence=excluded.evidence,last_seen=excluded.last_seen,run_id=excluded.run_id""",
          (domain,target,title,location_text(j),str(j.get("description") or "")[:100000],
           str(j.get("datePosted") or ""),str(j.get("validThrough") or ""),state,why,now,now,run))
        found+=1
    return found

def visit_company(db,client,run,company,page_budget=6):
    domain=company["domain"]
    queue=[(company["homepage"],None)]
    previous=db.execute("SELECT url,evidence_url FROM career_sources WHERE domain=? AND adapter='native' ORDER BY last_seen DESC",(domain,)).fetchall()
    queue.extend((r[0],r[1]) for r in previous)
    seen=set()
    found=0
    pages=0
    while queue and pages<page_budget:
        url,origin=queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        pages+=1
        try:
            markup,base=client.page(url)
            if not same_site(safe_url(base),domain):
                raise ValueError("Página fora do domínio institucional")
            observe(db,run,domain,base,"page","ok","HTML coletado")
            if origin:
                store_career(db,domain,base,origin,"visited")
            found+=extract_native(db,run,company,base,markup)
            for dest in career_links(markup,base,domain):
                if dest==base:
                    continue
                adapter,_=adapter_for(dest)
                store_career(db,domain,dest,base,"discovered")
                if adapter=="native" and dest not in seen:
                    queue.append((dest,base))
        except (OSError,ValueError,TypeError) as exc:
            observe(db,run,domain,url,"page","error",exc)
    count=db.execute("SELECT count(*) FROM career_sources WHERE domain=?",(domain,)).fetchone()[0]
    good=db.execute("SELECT count(*) FROM observations WHERE run_id=? AND domain=? AND kind='page' AND state='ok'",(run,domain)).fetchone()[0]
    state="careers_found" if count and good else "no_careers_seen" if good else "unreachable"
    db.execute("UPDATE companies SET last_checked=?,state=? WHERE domain=?",(utcnow(),state,domain))
    return {"domain":domain,"state":state,"sources":count,"native_jobs":found,"pages":pages}

def run_discovery(db,client,config,limit,page_budget,due_before=None):
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA+SCHEMA_KB)
    with db:
        run=db.execute("INSERT INTO discovery_runs(started_at) VALUES(?)",(utcnow(),)).lastrowid
        added=sum(add_company(db,s["name"],s["homepage"],s["sector"],s["evidence_url"]) for s in config.get("seeds",[]))
        for source in config.get("directories",[]):
            if source.get("adapter")=="member_links":
                added+=discover_directory(db,client,run,source)
        rows=db.execute("SELECT * FROM companies WHERE (? IS NULL OR last_checked IS NULL OR last_checked<=?) ORDER BY last_checked IS NOT NULL,last_checked,domain LIMIT ?",(due_before,due_before,limit)).fetchall()
        visits=[visit_company(db,client,run,r,page_budget) for r in rows]
        db.execute("UPDATE discovery_runs SET finished_at=?,discovered=?,visited=? WHERE id=?",(utcnow(),added,len(visits),run))
    return {"run_id":run,"new_companies":added,"visited":len(visits),"total_companies":db.execute("SELECT count(*) FROM companies").fetchone()[0],
        "visits":visits,
        "native_jobs":[dict(row) for row in db.execute("SELECT * FROM native_jobs WHERE run_id=?",(run,))],
        "observations":[dict(row) for row in db.execute("SELECT * FROM observations WHERE run_id=?",(run,))]}

def positive(x):
    n=int(x)
    if n<1:
        raise ArgumentTypeError("deve ser positivo")
    return n

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",default="discovery_sources.json")
    p.add_argument("--db",default="jobfinder.sqlite3")
    p.add_argument("--report",default="discovery_report.json")
    p.add_argument("--limit",type=positive,default=30)
    p.add_argument("--page-budget",type=positive,default=6)
    p.add_argument("--scan-greenhouse",action="store_true",help="Coleta boards descobertos nesta rodada")
    a=p.parse_args()
    config=json.loads(Path(a.config).read_text(encoding="utf-8"))
    client=DiscoveryClient()
    with sqlite3.connect(a.db) as db:
        report=run_discovery(db,client,config,a.limit,a.page_budget)
        if a.scan_greenhouse:
            report["board_scans"]=[]
            for source in db.execute("""SELECT c.name,s.url,s.board FROM career_sources s JOIN companies c USING(domain)
                  WHERE s.adapter='greenhouse' AND s.last_seen >= (SELECT started_at FROM discovery_runs WHERE id=?)""",(report["run_id"],)).fetchall():
                report["board_scans"].append(scan_board(db,client,{"company":source["name"],"careers_url":source["url"],"board":source["board"],"adapter":"greenhouse"}))
    Path(a.report).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("native_jobs","observations","visits")},ensure_ascii=False))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
