"""Read-only JobFinder dashboard. Bind to loopback; use SSH tunnel for remote access."""
import argparse
import html
import ipaddress
import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from datetime import datetime, timezone

PAGE_SIZE=35

def esc(value):
    return html.escape(str(value if value is not None else ""),quote=True)

def link(url,label=None):
    try:
        p=urlsplit(str(url))
        if p.scheme not in ("https","http") or not p.hostname or p.username or p.password:
            raise ValueError()
        return '<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label or url)+' &#8599;</a>'
    except (ValueError,TypeError):
        return esc(label or url)

def date(value):
    if not value:
        return "—"
    try:
        d=datetime.fromtimestamp(value,timezone.utc) if isinstance(value,(int,float)) else datetime.fromisoformat(str(value))
        return d.strftime("%d/%m/%Y %H:%M UTC")
    except (ValueError,OverflowError,OSError):
        return esc(value)

def readonly(path):
    uri=Path(path).resolve().as_uri()+"?mode=ro"
    db=sqlite3.connect(uri,uri=True,timeout=5)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db

def count(db,table):
    # Internal constant table names only.
    return db.execute("SELECT count(*) FROM "+table).fetchone()[0]

LABELS={
 "pending":"Pendente","running":"Em execução","retry":"Reagendado","disabled":"Desativado",
 "careers_found":"Carreiras encontradas","no_careers_seen":"Sem carreiras encontradas",
 "unreachable":"Inacessível","confirmed":"Formulário observado","uncertain":"Incerta","closed":"Encerrada",
 "not_listed":"Fora da listagem","needs_review":"Revisão necessária","site_found":"Site encontrado",
 "ok":"Sucesso","error":"Erro","new":"Novo","active":"Ativo","empty":"Vazio","gone":"Removido","visited":"Visitada","discovered":"Descoberta"
}
def badge(value):
    tone="good" if value in ("confirmed","careers_found","site_found","ok","active") else "warn" if value in ("retry","uncertain","needs_review","pending") else "bad" if value in ("error","closed","unreachable","not_listed","gone") else "neutral"
    return '<span class="badge '+tone+'">'+esc(LABELS.get(value,value))+'</span>'

def group(db,sql):
    return {row[0]:row[1] for row in db.execute(sql)}

def metrics(db):
    return {
        "companies":count(db,"companies"),"visited":db.execute("SELECT count(*) FROM companies WHERE last_checked IS NOT NULL").fetchone()[0],
        "career_sources":count(db,"career_sources"),"native_jobs":count(db,"native_jobs"),"board_jobs":count(db,"jobs"),
        "queue":group(db,"SELECT state,count(*) FROM catalog_tasks GROUP BY state"),
        "leads":group(db,"SELECT state,count(*) FROM company_leads GROUP BY state"),
        "company_states":group(db,"SELECT state,count(*) FROM companies GROUP BY state"),
        "native_states":group(db,"SELECT state,count(*) FROM native_jobs GROUP BY state"),
        "board_states":group(db,"SELECT status,count(*) FROM jobs GROUP BY status"),
        "postings":group(db,"SELECT status,count(*) FROM postings GROUP BY status"),
        "ats_boards":group(db,"SELECT state,count(*) FROM ats_boards GROUP BY state"),
    }

def table(headers,rows):
    if not rows:
        return '<div class="empty">Nenhum registro nesta seleção.</div>'
    return '<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(cell)+'</td>' for cell in row)+'</tr>' for row in rows)+'</tbody></table></div>'

def title_section(title,body,subtitle=""):
    return '<section class="panel"><div class="section-head"><h2>'+esc(title)+'</h2><p>'+esc(subtitle)+'</p></div>'+body+'</section>'

def overview(db):
    m=metrics(db)
    cards=[("Empresas no catálogo",m["companies"],"Domínios identificados"),("Empresas visitadas",m["visited"],"Histórico de exploração"),("Fontes de carreira",m["career_sources"],"Links institucionais"),("Vagas abertas (ATS)",m["postings"].get("open",0),"Lidas da listagem oficial"),("Boards de ATS",sum(m["ats_boards"].values()),"Fontes de vagas monitoradas")]
    result='<div class="metrics">'+''.join('<article class="metric"><span>'+esc(a)+'</span><strong>'+esc(b)+'</strong><small>'+esc(c)+'</small></article>' for a,b,c in cards)+'</div>'
    graph=""
    for label, data in [("Cobertura de empresas",m["company_states"]),("Fila de descoberta",m["queue"]),("Perfis empresariais",m["leads"]),("Boards de ATS",m["ats_boards"]),("Vagas (ATS)",m["postings"])]:
        total=sum(data.values())
        graph+='<article class="panel bars"><h2>'+esc(label)+'</h2>'
        if not total:
            graph+='<p class="muted">Sem registros.</p>'
        for state,n in sorted(data.items()):
            graph+='<div class="bar-label">'+badge(state)+'<strong>'+esc(n)+'</strong></div><progress value="'+str(n)+'" max="'+str(total)+'"></progress>'
        graph+='</article>'
    result+='<div class="graphs">'+graph+'</div>'
    rows=db.execute("SELECT * FROM catalog_cycles ORDER BY id DESC LIMIT 12").fetchall()
    result+=title_section("Rodadas recentes",table(["Início","Fim","Tarefas","Novas empresas","Visitadas"],[[date(r["started_at"]),date(r["finished_at"]),esc(r["tasks_processed"]),esc(r["new_companies"]),esc(r["visited"])] for r in rows]),"Execuções registradas pelo serviço contínuo")
    return result

def query_value(q,key,default=""):
    return q.get(key,[default])[0][:250]

def page_number(q):
    try:
        return max(1,min(100000,int(query_value(q,"page","1"))))
    except ValueError:
        return 1

def filters(path,q,states=()):
    search=esc(query_value(q,"q"))
    current=query_value(q,"state")
    options='<option value="">Todos os estados</option>'+''.join('<option value="'+esc(x)+'"'+(' selected' if current==x else '')+'>'+esc(LABELS.get(x,x))+'</option>' for x in states)
    return '<form class="filters" method="get" action="'+path+'"><label>Pesquisar<input name="q" value="'+search+'" placeholder="Nome, domínio, setor..."></label><label>Estado<select name="state">'+options+'</select></label><button>Filtrar</button><a class="reset" href="'+path+'">Limpar</a></form>'

def paging(path,q,page,total):
    args={k:query_value(q,k) for k in ("q","state") if query_value(q,k)}
    buttons=[]
    if page>1:
        buttons.append('<a href="'+esc(path+"?"+urlencode({**args,"page":page-1}))+'">Anterior</a>')
    if page*PAGE_SIZE<total:
        buttons.append('<a href="'+esc(path+"?"+urlencode({**args,"page":page+1}))+'">Próxima</a>')
    return '<div class="paging"><span>'+esc(total)+' registros · página '+esc(page)+'</span>'+''.join(buttons)+'</div>'

def paginate(db,base,where,params,order,q):
    page=page_number(q)
    total=db.execute("SELECT count(*) FROM ("+base+where+")",params).fetchone()[0]
    rows=db.execute(base+where+order+" LIMIT ? OFFSET ?",[*params,PAGE_SIZE,(page-1)*PAGE_SIZE]).fetchall()
    return rows,page,total

def conditions(q,search_cols,state_col):
    clauses=[]; params=[]
    search=query_value(q,"q").strip()
    state=query_value(q,"state").strip()
    if search:
        # Treat %/_ as literals, never interpolate user input.
        value="%"+search.replace("\\","\\\\").replace("%","\\%").replace("_","\\_")+"%"
        clauses.append("("+ " OR ".join(c+" LIKE ? ESCAPE '\\'" for c in search_cols)+")")
        params.extend([value]*len(search_cols))
    if state:
        clauses.append(state_col+"=?"); params.append(state)
    return (" WHERE "+" AND ".join(clauses) if clauses else ""),params

def companies(db,q):
    base="""SELECT c.*, (SELECT count(*) FROM career_sources s WHERE s.domain=c.domain) AS careers
        FROM companies c"""
    where,params=conditions(q,["c.name","c.domain","c.sector"],"c.state")
    rows,page,total=paginate(db,base,where,params," ORDER BY c.name,c.domain",q)
    body=filters("/companies",q,("pending","careers_found","no_careers_seen","unreachable"))
    body+=table(["Empresa","Setor","Estado","Carreiras","Última visita"],[[esc(r["name"])+"<div class='sub'>"+link(r["homepage"],r["domain"])+"</div>",esc(r["sector"]),badge(r["state"]),esc(r["careers"]),date(r["last_checked"])] for r in rows])
    return title_section("Catálogo empresarial",body+paging("/companies",q,page,total),"Empregadores candidatos; não implica que estejam contratando.")

def careers(db,q):
    base="""SELECT s.*, c.name AS company FROM career_sources s JOIN companies c USING(domain)"""
    where,params=conditions(q,["c.name","s.domain","s.url","s.adapter"],"s.state")
    rows,page,total=paginate(db,base,where,params," ORDER BY s.last_seen DESC,s.url",q)
    body=filters("/careers",q,("discovered","visited"))+table(["Empresa","Fonte de carreira","Adaptador","Estado","Evidência"],[[esc(r["company"]),link(r["url"],"Abrir página"),esc(r["adapter"]),badge(r["state"]),link(r["evidence_url"],"Origem")] for r in rows])
    return title_section("Fontes de carreira",body+paging("/careers",q,page,total),"Páginas e links detectados nos próprios sites.")

def jobs(db,q):
    base="""SELECT c.name AS company,n.title,n.location,n.url,n.state,n.evidence,n.last_seen AS checked,'Site próprio' AS origin
              FROM native_jobs n JOIN companies c USING(domain)
            UNION ALL SELECT company,title,location,url,status,evidence,checked_at,'Greenhouse' FROM jobs"""
    base="SELECT * FROM ("+base+")"
    where,params=conditions(q,["company","title","location"],"state")
    rows,page,total=paginate(db,base,where,params," ORDER BY checked DESC,url",q)
    body=filters("/jobs",q,("confirmed","uncertain","closed","not_listed"))+table(["Empresa / cargo","Local","Estado registrado","Verificação","Fonte"],[[esc(r["company"])+"<div class='sub'>"+link(r["url"],r["title"])+"</div>",esc(r["location"]),badge(r["state"])+"<div class='sub'>"+esc(r["evidence"])+"</div>",date(r["checked"]),esc(r["origin"])] for r in rows])
    return title_section("Vagas observadas",body+paging("/jobs",q,page,total),"Histórico: mesmo um formulário observado precisa ser revalidado antes de candidatar.")

def boards(db,q):
    base="SELECT * FROM ats_boards"
    where,params=conditions(q,["company","board","ats"],"state")
    rows,page,total=paginate(db,base,where,params," ORDER BY open_count DESC,company",q)
    body=filters("/boards",q,("new","active","empty","error","gone"))+table(["Empresa / board","ATS","Estado","Abertas","Última leitura","Origem / erro"],[[esc(r["company"])+"<div class='sub'>"+esc(r["board"])+"</div>",esc(r["ats"]),badge(r["state"]),esc(r["open_count"]),date(r["last_ok"]),esc(r["source"])+("<div class='sub'>"+esc(r["last_error"])+"</div>" if r["last_error"] else "")] for r in rows])
    return title_section("Boards de ATS",body+paging("/boards",q,page,total),"Fontes públicas de vagas lidas a cada 6 horas.")

def queue(db,q):
    where,params=conditions(q,["source","url","kind"],"state")
    rows,page,total=paginate(db,"SELECT * FROM catalog_tasks",where,params," ORDER BY next_due,id",q)
    body=filters("/queue",q,("pending","running","retry","disabled"))+table(["Fonte / tarefa","Estado","Tentativas","Próxima execução","Último erro"],[[esc(r["source"])+"<div class='sub'>"+link(r["url"],r["kind"])+"</div>",badge(r["state"]),esc(r["attempts"]),date(r["next_due"]) if r["next_due"] else "Agora",esc(r["last_error"] or "—")] for r in rows])
    return title_section("Fila de descoberta",body+paging("/queue",q,page,total),"Agendamento persistente e reintentos.")

CSS=Path(__file__).with_name("dashboard.css")
NAV=[("/","Visão geral"),("/companies","Empresas"),("/careers","Carreiras"),("/jobs","Vagas"),("/boards","Boards ATS"),("/queue","Fila")]
VIEWS={"/":overview,"/companies":companies,"/careers":careers,"/jobs":jobs,"/boards":boards,"/queue":queue}
def render(db,path,q):
    if path not in VIEWS:
        raise KeyError(path)
    nav="".join('<a'+(' class="active" aria-current="page"' if path==route else '')+' href="'+route+'">'+esc(label)+'</a>' for route,label in NAV)
    content=overview(db) if path=="/" else VIEWS[path](db,q)
    return '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>JobFinder — Catálogo</title><link rel="stylesheet" href="/dashboard.css"></head><body><aside><a class="brand" href="/"><span class="logo">JF</span><div>JobFinder<small>INTELIGÊNCIA DE MERCADO</small></div></a><nav>'+nav+'</nav><div class="side-foot">Monitoramento somente leitura</div></aside><main><header><div><span class="eyebrow">CATÁLOGO NACIONAL</span><h1>'+esc(dict(NAV)[path])+'</h1></div><a class="refresh" href="'+esc(path+'?'+urlencode({k: v[0] for k,v in q.items() if v}))+'">Atualizar</a></header>'+content+'<footer>JobFinder · Evidências de fontes públicas · Nenhuma candidatura automática neste painel</footer></main></body></html>'

def handler(path):
    class Handler(BaseHTTPRequestHandler):
        def reply(self,status,body,ctype):
            self.send_response(status)
            self.send_header("Content-Type",ctype)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)
        def do_GET(self):
            p=urlsplit(self.path)
            if p.path=="/dashboard.css":
                self.reply(200,CSS.read_bytes(),"text/css; charset=utf-8")
                return
            if p.path not in VIEWS and p.path not in ("/health","/api/metrics"):
                self.reply(404,b"Not found","text/plain")
                return
            try:
                from contextlib import closing
                with closing(readonly(path)) as db:
                    if p.path=="/health":
                        db.execute("SELECT 1 FROM companies LIMIT 1").fetchone()
                        body=b'{"status":"ok"}'; ctype="application/json"
                    elif p.path=="/api/metrics":
                        body=json.dumps(metrics(db),ensure_ascii=False).encode(); ctype="application/json; charset=utf-8"
                    else:
                        body=render(db,p.path,parse_qs(p.query,max_num_fields=20)).encode(); ctype="text/html; charset=utf-8"
                self.reply(200,body,ctype)
            except (sqlite3.Error,OSError,ValueError):
                self.reply(503,b"Database unavailable or query invalid","text/plain")
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",default="jobfinder.sqlite3")
    p.add_argument("--host",default="127.0.0.1")
    p.add_argument("--port",type=int,default=18765)
    a=p.parse_args()
    # Deliberately refuse a public binding without an authenticated reverse proxy.
    if a.host!="127.0.0.1" and a.host!="localhost":
        p.error("Somente loopback IPv4; utilize túnel SSH ou proxy autenticado")
    server=ThreadingHTTPServer(("127.0.0.1",a.port),handler(a.db))
    try:
        print(f"JobFinder: http://127.0.0.1:{a.port}")
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0

if __name__=="__main__":
    raise SystemExit(main())
