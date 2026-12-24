"""Perfil mestre do usuário (base para currículos e candidaturas). Validação e normalização puras, só stdlib.

O perfil guarda FATOS informados pela própria pessoa. Qualquer geração futura (currículo, carta, respostas) deve
apenas reorganizar e destacar o que está aqui, nunca inventar experiência.
"""
import re

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
WORK_MODES = {"remote", "hybrid", "onsite"}
CONTRACTS = {"clt", "pj", "estagio", "freelancer", "temporario"}
LEVELS = {"", "basico", "intermediario", "avancado", "fluente", "nativo"}


class ProfileError(ValueError):
    """Perfil inválido; a mensagem é segura para exibir ao usuário."""


def _text(value, limit, field, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ProfileError(f"{field}: texto esperado")
    value = value.strip()
    if len(value) > limit:
        raise ProfileError(f"{field}: no máximo {limit} caracteres")
    if required and not value:
        raise ProfileError(f"{field}: obrigatório")
    return value


def _list(value, limit, field):
    if value is None:
        return []
    if not isinstance(value, list):
        raise ProfileError(f"{field}: lista esperada")
    if len(value) > limit:
        raise ProfileError(f"{field}: no máximo {limit} itens")
    return value


def _strings(value, count, size, field):
    return [s for s in (_text(x, size, field) for x in _list(value, count, field)) if s]


def _month(value, field):
    value = _text(value, 7, field)
    if value and not MONTH.match(value):
        raise ProfileError(f"{field}: use AAAA-MM")
    return value


def _link(item, field):
    if not isinstance(item, dict):
        raise ProfileError(f"{field}: objeto esperado")
    url = _text(item.get("url"), 300, field + ".url", required=True)
    if not url.startswith("https://"):
        raise ProfileError(f"{field}.url: use um endereço https://")
    return {"label": _text(item.get("label"), 60, field + ".label"), "url": url}


def _objects(value, limit, field, build):
    out = []
    for i, item in enumerate(_list(value, limit, field)):
        if not isinstance(item, dict):
            raise ProfileError(f"{field}[{i}]: objeto esperado")
        out.append(build(item, f"{field}[{i}]"))
    return out


def _basics(raw):
    raw = raw if isinstance(raw, dict) else {}
    return {"full_name": _text(raw.get("full_name"), 120, "basics.full_name"), "headline": _text(raw.get("headline"), 160, "basics.headline"),
            "summary": _text(raw.get("summary"), 2000, "basics.summary"), "email": _text(raw.get("email"), 254, "basics.email"),
            "phone": _text(raw.get("phone"), 40, "basics.phone"), "location": _text(raw.get("location"), 120, "basics.location"),
            "links": [_link(x, "basics.links") for x in _list(raw.get("links"), 10, "basics.links")]}


def _experience(item, f):
    current = bool(item.get("current"))
    end = "" if current else _month(item.get("end"), f + ".end")
    return {"company": _text(item.get("company"), 120, f + ".company", True), "title": _text(item.get("title"), 120, f + ".title", True),
            "location": _text(item.get("location"), 120, f + ".location"), "start": _month(item.get("start"), f + ".start"), "end": end,
            "current": current, "description": _text(item.get("description"), 2000, f + ".description"),
            "highlights": _strings(item.get("highlights"), 10, 300, f + ".highlights"),
            "technologies": _strings(item.get("technologies"), 30, 40, f + ".technologies")}


def _education(item, f):
    return {"institution": _text(item.get("institution"), 120, f + ".institution", True), "degree": _text(item.get("degree"), 120, f + ".degree"),
            "field": _text(item.get("field"), 120, f + ".field"), "start": _month(item.get("start"), f + ".start"),
            "end": _month(item.get("end"), f + ".end"), "description": _text(item.get("description"), 1000, f + ".description")}


def _skill(item, f):
    years = item.get("years")
    if years not in (None, "") and (isinstance(years, bool) or not isinstance(years, (int, float)) or not 0 <= years <= 60):
        raise ProfileError(f"{f}.years: número entre 0 e 60")
    return {"name": _text(item.get("name"), 60, f + ".name", True), "level": _text(item.get("level"), 20, f + ".level"),
            "years": years if isinstance(years, (int, float)) and not isinstance(years, bool) else None}


def _language(item, f):
    level = _text(item.get("level"), 20, f + ".level").lower()
    if level not in LEVELS:
        raise ProfileError(f"{f}.level: use {', '.join(sorted(x for x in LEVELS if x))}")
    return {"name": _text(item.get("name"), 40, f + ".name", True), "level": level}


def _certification(item, f):
    return {"name": _text(item.get("name"), 160, f + ".name", True), "issuer": _text(item.get("issuer"), 120, f + ".issuer"),
            "year": _text(item.get("year"), 4, f + ".year")}


def _answer(item, f):
    return {"question": _text(item.get("question"), 200, f + ".question", True), "answer": _text(item.get("answer"), 2000, f + ".answer", True)}


def _preferences(raw):
    raw = raw if isinstance(raw, dict) else {}
    modes = [m for m in _strings(raw.get("work_modes"), 3, 10, "preferences.work_modes")]
    contracts = [c for c in _strings(raw.get("contracts"), 5, 20, "preferences.contracts")]
    if not set(modes) <= WORK_MODES:
        raise ProfileError("preferences.work_modes: use remote, hybrid ou onsite")
    if not set(contracts) <= CONTRACTS:
        raise ProfileError("preferences.contracts: use " + ", ".join(sorted(CONTRACTS)))
    salary = raw.get("salary_min")
    if salary not in (None, "") and (isinstance(salary, bool) or not isinstance(salary, (int, float)) or salary < 0 or salary > 10_000_000):
        raise ProfileError("preferences.salary_min: número positivo")
    return {"roles": _strings(raw.get("roles"), 10, 80, "preferences.roles"), "locations": _strings(raw.get("locations"), 10, 80, "preferences.locations"),
            "work_modes": modes, "contracts": contracts, "seniority": _text(raw.get("seniority"), 30, "preferences.seniority"),
            "salary_min": salary if isinstance(salary, (int, float)) and not isinstance(salary, bool) else None,
            "salary_currency": _text(raw.get("salary_currency"), 3, "preferences.salary_currency").upper(),
            "notice_period": _text(raw.get("notice_period"), 60, "preferences.notice_period")}


def normalize_profile(raw):
    """Valida e devolve o perfil limpo (chaves desconhecidas são descartadas). Levanta ProfileError."""
    if not isinstance(raw, dict):
        raise ProfileError("perfil: objeto esperado")
    return {"basics": _basics(raw.get("basics")),
            "experiences": _objects(raw.get("experiences"), 30, "experiences", _experience),
            "education": _objects(raw.get("education"), 15, "education", _education),
            "skills": _objects(raw.get("skills"), 100, "skills", _skill),
            "languages": _objects(raw.get("languages"), 10, "languages", _language),
            "certifications": _objects(raw.get("certifications"), 30, "certifications", _certification),
            "preferences": _preferences(raw.get("preferences")),
            "answers": _objects(raw.get("answers"), 30, "answers", _answer)}


def empty_profile():
    return normalize_profile({})
