"""Adaptadores de APIs e páginas públicas de ATS."""
import json
import re
from datetime import datetime
from urllib.parse import quote

from jobfinder.domain.text import plain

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


def load_json(client, url):
    raw, _ = client.get(url)
    return json.loads(raw)


def _job(ext_id, title, url, location="", department="", posted=None, description="",
         flag=None, workplace=None, country_hint=""):
    return {"ext_id": str(ext_id), "title": str(title or "").strip(), "url": str(url or ""),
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


ADAPTERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever, "ashby": fetch_ashby,
            "smartrecruiters": fetch_smartrecruiters, "workable": fetch_workable,
            "recruitee": fetch_recruitee, "gupy": fetch_gupy}
PROBE_ORDER = ("greenhouse", "lever", "ashby", "gupy", "smartrecruiters", "workable", "recruitee")
