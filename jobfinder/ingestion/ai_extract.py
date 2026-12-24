"""Extração de vagas de páginas de carreiras renderizadas com apoio de LLM — sempre verificada de forma determinística.

A IA só aponta QUAIS links da página são vagas. Quem decide o que entra é o código: o link tem de existir na página,
ser do domínio da empresa e o título tem de bater com o texto do link (ou, em links genéricos como "Ver vaga", constar
no texto da página). Nada que o modelo invente passa por essas verificações.
"""
import hashlib
import re
from urllib.parse import urlsplit

from jobfinder.domain.text import norm
from jobfinder.infra.http_client import canonical, safe_url, same_site
from jobfinder.ingestion.ats.adapters import _job

PROMPT_VERSION = "v1"
MAX_TEXT = 9000
MAX_LINKS = 150
MAX_JOBS = 80
GENERIC_LABEL = re.compile(r"^(ver|veja|saiba|conhe[cç]a|candidat|aplicar|apply|view|see|learn|read|mais|more|detalhes|details|clique|click|acessar|inscrev)", re.I)
SYSTEM = (
    "Você identifica vagas de emprego em páginas de carreiras. Receberá o texto visível da página e uma lista numerada de links. "
    "Responda SOMENTE com JSON no formato {\"jobs\":[{\"link\":<número do link>,\"title\":\"<título exato da vaga>\",\"location\":\"<cidade/estado/remoto ou vazio>\"}]}. "
    "Inclua apenas links que levam a UMA vaga específica. Não inclua menus, páginas institucionais, blog, políticas, redes sociais, "
    "filtros ou links genéricos de 'ver todas as vagas'. Use somente números de link da lista. Se não houver vagas, responda {\"jobs\":[]}."
)


def usable_links(page, domain):
    """Links https do domínio da empresa, sem duplicatas, na ordem da página."""
    seen, out = set(), []
    for href, label in page.links:
        try:
            url = canonical(href)
            if not same_site(safe_url(url), domain):
                continue
        except ValueError:
            continue
        path = urlsplit(url).path.lower()
        if url in seen or path.endswith((".pdf", ".jpg", ".png", ".svg", ".zip")):
            continue
        seen.add(url)
        out.append((url, " ".join(label.split())[:160]))
        if len(out) >= MAX_LINKS:
            break
    return out


def build_user_prompt(page, links):
    lines = [f"[{i}] {label or '(sem texto)'} -> {urlsplit(url).path or '/'}" for i, (url, label) in enumerate(links)]
    return f"URL da página: {page.url}\n\nTEXTO DA PÁGINA:\n{page.text[:MAX_TEXT]}\n\nLINKS NUMERADOS:\n" + "\n".join(lines)


def title_matches(title, label, page_norm):
    t, lab = norm(title), norm(label)
    if len(t) < 4:
        return False
    if lab and not GENERIC_LABEL.match(label.strip()):
        return t in lab or (len(lab) >= 6 and lab in t)       # o texto do link precisa ser (ou conter) o título
    return t in page_norm                                       # link genérico ("Ver vaga"): o título tem de estar na página


def verify(data, page, links):
    """Converte a resposta do modelo em vagas confirmadas pelo código; descarta o resto."""
    items = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    page_norm, jobs, used = norm(page.text), [], set()
    for item in items[:MAX_JOBS]:
        if not isinstance(item, dict) or not isinstance(item.get("link"), int) or isinstance(item.get("link"), bool):
            continue
        idx, title = item["link"], item.get("title")
        if not (0 <= idx < len(links)) or idx in used or not isinstance(title, str) or not 4 <= len(title.strip()) <= 200:
            continue
        url, label = links[idx]
        if not title_matches(title.strip(), label, page_norm):
            continue
        used.add(idx)
        location = item.get("location") if isinstance(item.get("location"), str) else ""
        jobs.append(_job(hashlib.sha1(url.encode()).hexdigest()[:16], title.strip(), url, location.strip()[:200]))
    return jobs


def extract_jobs(llm, page, domain):
    """Pede ao LLM as vagas da página e devolve só as verificadas. Mesma página (mesmo conteúdo) = resposta em cache."""
    links = usable_links(page, domain)
    if not links:
        return []
    user = build_user_prompt(page, links)
    key = "extract:" + PROMPT_VERSION + ":" + hashlib.sha256(user.encode()).hexdigest()
    return verify(llm.chat_json(SYSTEM, user, max_tokens=2500, cache_key=key), page, links)
