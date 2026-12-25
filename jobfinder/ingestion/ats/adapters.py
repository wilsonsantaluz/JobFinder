"""Adaptadores de APIs e páginas públicas de ATS."""
import json
import re
from datetime import datetime
from urllib.parse import quote

from jobfinder.domain.text import plain
from jobfinder.ingestion.ats import totvs

SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")
LABEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def to_epoch(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        v = float(value)
        return v / 1000 if v > 1e11 else v
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def load_json(client, url, headers=None):
    raw, _ = client.get(url, headers) if headers else client.get(url)
    return json.loads(raw)


def _job(ext_id, title, url, location="", department="", posted=None, description="",
         flag=None, workplace=None, country_hint="", company=""):
    """`company` só é preenchido quando o board agrupa várias empresas (ex.: InHire); vazio = nome do board."""
    return {"company": str(company or "").strip(), "ext_id": str(ext_id), "title": str(title or "").strip(), "url": str(url or ""),
            "location": str(location or "").strip(), "department": str(department or "").strip(),
            "posted": to_epoch(posted), "description": plain(description), "flag": flag,
            "workplace": workplace, "country_hint": country_hint}


def fetch_greenhouse(client, board):
    data = load_json(client, f"https://boards-api.greenhouse.io/v1/boards/{quote(board)}/jobs")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Greenhouse inválida")
    return [_job(j["id"], j.get("title"), j.get("absolute_url"), (j.get("location") or {}).get("name"),
                 posted=j.get("first_published") or j.get("updated_at")) for j in jobs if j.get("id")]


def fetch_lever(client, board):
    data = load_json(client, f"https://api.lever.co/v0/postings/{quote(board)}?mode=json")
    if not isinstance(data, list):
        raise ValueError("Resposta Lever inválida")
    out = []
    for j in data:
        cat = j.get("categories") or {}
        loc = cat.get("location") or ", ".join(cat.get("allLocations") or [])
        out.append(_job(j["id"], j.get("text"), j.get("hostedUrl"), loc, cat.get("department") or cat.get("team"),
                        j.get("createdAt"), j.get("descriptionPlain"), workplace=j.get("workplaceType"),
                        country_hint=j.get("country") or ""))
    return out


def fetch_ashby(client, board):
    data = load_json(client, f"https://api.ashbyhq.com/posting-api/job-board/{quote(board)}")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Ashby inválida")
    out = []
    for j in jobs:
        if j.get("isListed") is False:
            continue
        addr = ((j.get("address") or {}).get("postalAddress") or {})
        out.append(_job(j["id"], j.get("title"), j.get("jobUrl"), j.get("location"), j.get("department"),
                        j.get("publishedAt"), j.get("descriptionPlain"), flag=True if j.get("isRemote") else None,
                        workplace=j.get("workplaceType"), country_hint=addr.get("addressCountry") or ""))
    return out


def fetch_smartrecruiters(client, board):
    out, offset = [], 0
    for _ in range(30):
        data = load_json(client, f"https://api.smartrecruiters.com/v1/companies/{quote(board)}/postings?limit=100&offset={offset}")
        content = data["content"]
        if not isinstance(content, list):
            raise ValueError("Resposta SmartRecruiters inválida")
        for j in content:
            loc = j.get("location") or {}
            text = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
            out.append(_job(j["id"], j.get("name"), f"https://jobs.smartrecruiters.com/{quote(board)}/{j['id']}", text,
                            (j.get("department") or {}).get("label"), j.get("releasedDate"),
                            flag=True if loc.get("remote") else None,
                            workplace="hybrid" if loc.get("hybrid") else None, country_hint=loc.get("country") or ""))
        offset += len(content)
        if not content or offset >= int(data.get("totalFound") or 0):
            break
    return out


def fetch_workable(client, board):
    data = load_json(client, f"https://apply.workable.com/api/v1/widget/accounts/{quote(board)}?details=true")
    jobs = data["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Workable inválida")
    out = []
    for j in jobs:
        code = j.get("shortcode")
        url = j.get("url") or (f"https://apply.workable.com/{quote(board)}/j/{code}/" if code else "")
        loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        out.append(_job(code or j.get("id"), j.get("title"), url, loc, j.get("department"), j.get("published_on"),
                        j.get("description"), flag=True if j.get("telecommuting") else None,
                        country_hint=j.get("country") or ""))
    return out


def fetch_recruitee(client, board):
    if not LABEL.match(board):
        raise ValueError("Board Recruitee inválido")
    data = load_json(client, f"https://{board}.recruitee.com/api/offers/")
    offers = data["offers"]
    if not isinstance(offers, list):
        raise ValueError("Resposta Recruitee inválida")
    out = []
    for j in offers:
        if j.get("status") not in (None, "published"):
            continue
        loc = j.get("location") or ", ".join(x for x in (j.get("city"), j.get("country")) if x)
        out.append(_job(j["id"], j.get("title"), j.get("careers_url"), loc, j.get("department"),
                        j.get("published_at"), j.get("description"), flag=True if j.get("remote") else None,
                        country_hint=j.get("country_code") or ""))
    return out


def fetch_gupy(client, board):
    """Página pública da empresa (robots.txt permite a raiz); vagas vêm embutidas em __NEXT_DATA__."""
    if not LABEL.match(board):
        raise ValueError("Board Gupy inválido")
    markup, _ = client.page(f"https://{board}.gupy.io/")
    m = NEXT_DATA.search(markup)
    if not m:
        raise ValueError("Gupy: dados da página não encontrados")
    props = json.loads(m.group(1))["props"]["pageProps"]
    jobs = props["jobs"]
    if not isinstance(jobs, list):
        raise ValueError("Resposta Gupy inválida")
    out = []
    for j in jobs:
        if "talent_pool" in str(j.get("type", "")):
            continue
        wp = j.get("workplace") or {}
        a = wp.get("address") or {}
        loc = ", ".join(x for x in (a.get("city"), a.get("stateShortName") or a.get("state"), a.get("country")) if x)
        out.append(_job(j["id"], j.get("title"), f"https://{board}.gupy.io/jobs/{j['id']}", loc, j.get("department"),
                        workplace=wp.get("workplaceType"), country_hint="BR" if str(a.get("country", "")).lower() in ("brasil", "brazil") else ""))
    return out


INHIRE_API = "https://api.inhire.app"
INHIRE_MAX_PAGES = 12


def fetch_inhire(client, board):
    """InHire: o rótulo do host ({board}.inhire.app) é resolvido para o tenant; páginas-irmãs do grupo entram na mesma leitura.

    Qualquer falha (inclusive de uma página-irmã) propaga: leitura parcial nunca pode encerrar vagas.
    """
    if not LABEL.match(board):
        raise ValueError("Board InHire inválido")
    tenant = ((load_json(client, f"{INHIRE_API}/tenants/public/config/resolve/{board}").get("tenant") or {}).get("id") or "")
    if not LABEL.match(str(tenant)):
        raise ValueError("InHire: empresa não encontrada")
    headers = {"x-tenant": tenant}
    root = load_json(client, f"{INHIRE_API}/job-posts/public/pages", headers)
    pages = [("", root)]
    for other in (root.get("otherCareerPages") or [])[:INHIRE_MAX_PAGES]:
        slug = str((other or {}).get("careerPage") or "")
        if LABEL.match(slug):
            pages.append((slug, load_json(client, f"{INHIRE_API}/job-posts/public/pages/careerPage/{slug}", headers)))
    out, seen = [], set()
    for slug, page in pages:
        if not isinstance(page.get("jobsPage"), list):
            raise ValueError("Resposta InHire inválida")
        prefix = f"{slug}/" if slug else ""
        for j in page["jobsPage"]:
            job_id, name = str(j.get("jobId") or ""), str(j.get("displayName") or "").strip()
            if not job_id or job_id in seen or j.get("status") != "published" or "banco de talentos" in name.lower():
                continue
            seen.add(job_id)
            out.append(_job(job_id, name, f"https://{board}.inhire.app/{prefix}vagas/{job_id}", j.get("location"),
                            workplace=j.get("workplaceType"), company=page.get("tenantName"), country_hint="BR" if str(j.get("location", "")).endswith(", BR") else ""))
    return out


SOLIDES_API = "https://apigw.solides.com.br/jobs/v3/home/vacancy"
SOLIDES_MAX_PAGES = 20


def fetch_solides(client, board):
    """Sólides: vagas públicas da empresa ({board}.vagas.solides.com.br), paginadas; só vagas em andamento e não ocultas."""
    if not LABEL.match(board):
        raise ValueError("Board Sólides inválido")
    out, page = [], 1
    while True:
        data = load_json(client, f"{SOLIDES_API}?slug={board}&page={page}&take=50").get("data") or {}
        items = data.get("data")
        if not isinstance(items, list) or not isinstance(data.get("totalPages"), int):
            raise ValueError("Resposta Sólides inválida")
        for j in items:
            if j.get("currentState") != "em_andamento" or j.get("isHiddenJob") or not j.get("id"):
                continue
            addr = j.get("address") or {}
            place = ", ".join(x for x in ((j.get("city") or {}).get("name"), (j.get("state") or {}).get("code"),
                                          (addr.get("country") or {}).get("name")) if x)
            out.append(_job(j["id"], j.get("title"), f"https://{board}.vagas.solides.com.br/vaga/{j['id']}", place,
                            description=j.get("description"), workplace="remoto" if j.get("homeOffice") else j.get("jobType"),
                            country_hint=(addr.get("country") or {}).get("code") or ""))
        if page >= data["totalPages"] or page >= SOLIDES_MAX_PAGES:
            return out
        page += 1


def fetch_totvs(client, board):
    """TOTVS Atração de Talentos: HTML público (com robots.txt); banco de talentos não é vaga."""
    if not totvs.SLUG.match(board):
        raise ValueError("Board TOTVS inválido")
    markup, final = client.page(totvs.board_url(board))
    company, items = totvs.parse_board(markup, final, board)
    return [_job(i["data-code"], i.get("data-title"), i["href"], totvs.location_of(i), i.get("data-department-name"),
                 company=company, country_hint="BR") for i in items if not totvs.is_talent_pool(i.get("data-title") or "")]


ADAPTERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby,
            "smartrecruiters": fetch_smartrecruiters, "workable": fetch_workable,
            "recruitee": fetch_recruitee, "gupy": fetch_gupy,
            "inhire": fetch_inhire, "solides": fetch_solides, "totvs": fetch_totvs}
PROBE_ORDER = ("greenhouse", "lever", "ashby", "gupy", "smartrecruiters", "workable", "recruitee")
