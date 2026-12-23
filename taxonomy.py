"""Classificação determinística de vagas de tecnologia (PT/EN). Sem IA, sem rede."""
import re
import unicodedata

def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold())
                   if not unicodedata.combining(c))

# Cargos que não são tecnologia da informação, mesmo contendo "engenheiro"/"engineer"/"analista".
NOT_TECH = re.compile(
    r"\b(engenheir[oa] (civil|mecanic[oa]|eletric[oa]|de producao|de processos|quimic[oa]|ambiental|de seguranca do trabalho|"
    r"agronom[oa]|de obras|de manutencao|industrial|de campo|de producao)|"
    r"mechanical|civil|electrical engineer|chemical|manufacturing|production engineer|sales engineer\w*|"
    r"engenheir[oa] de vendas|vendedor|motorista|estoquista|operador|auxiliar|ajudante|"
    r"recruit\w*|sourcer|talent acquisition|recrutador|counsel\w*|attorney|paralegal\w*|legal|juridic\w*|"
    r"field engineer\w*|customer engineer\w*|support engineer\w*|solutions? engineer\w*|technical account|customer success|"
    r"account (executive|manager|director)|gerente de (negocios|agencia|contas|relacionamento|vendas)|gerente comercial|"
    r"sales (engineer\w*|specialist|manager|director)|business development|"
    r"banco de talentos|talent pool|talent community|estagi[aoá]ri[oa]?\b.*(administrativ|juridic|marketing))\b", re.I)

TECH = re.compile(
    r"\b(software|developer|desenvolvedor[a]?|programador[a]?|dev\b|devops|devsecops|sre|site reliability|"
    r"back.?end|front.?end|full.?stack|fullstack|web ?developer|mobile|android|ios|flutter|react|angular|vue|node(\.?js)?|"
    r"java\b|python|golang|\bgo developer|rust|c#|\.net|dotnet|php|ruby|kotlin|swift|typescript|javascript|delphi|cobol|abap|"
    r"data (engineer|scientist|analyst|architect|platform|science|analytics)|dados|analytics engineer|bi\b|business intelligence|"
    r"machine learning|\bml\b|\bai\b|\bia\b|inteligencia artificial|artificial intelligence|llm|mlops|nlp|computer vision|"
    r"cloud|aws|azure|gcp|kubernetes|infraestrutura|infrastructure|platform engineer|sysadmin|administrador de (redes|sistemas|banco)|dba\b|"
    r"seguranca (da informacao|cibernetica)|security (engineer|analyst|architect)|appsec|infosec|pentest|cyber|soc analyst|"
    r"qa\b|quality assurance|\bsdet\b|test(e|er|ing)? (engineer|automation)|automacao de testes|engenheir[oa] de qualidade|"
    r"arquitet[oa] (de (software|solucoes|sistemas|dados|nuvem|cloud|ti|infraestrutura))|solutions? architect|software architect|tech(nical)? lead|"
    r"engineering (manager|director|lead)|gerente de (engenharia|desenvolvimento|tecnologia|ti)|\bcto\b|head of (engineering|technology|data)|"
    r"engenheir[oa] de (software|dados|machine learning|ia|plataforma|confiabilidade|sistemas|computacao|nuvem|infraestrutura|ti)|"
    r"analista de (sistemas|desenvolvimento|ti|dados|infraestrutura|suporte|seguranca|qualidade de software|bi|banco)|"
    r"embedded|firmware|sistemas embarcados|game (developer|engineer)|unity|unreal|blockchain|smart contract|"
    r"sap\b|salesforce developer|erp developer|integracao de sistemas|api\b|sdk|backoffice engineer|staff engineer|principal engineer|"
    r"product engineer|engineer(ing)?\b|engenheir[oa]\b)", re.I)

FAMILIES = (
    ("ai_ml", r"research (engineer|scientist)|cientista pesquisador|machine learning|\bml\b|\bai\b|\bia\b|inteligencia artificial|artificial intelligence|llm|mlops|nlp|computer vision|data scientist|cientista de dados|ai engineer|engenheir[oa] de ia"),
    ("data", r"data (engineer|analyst|architect|platform|analytics)|engenheir[oa] de dados|analista de (dados|bi)|analytics engineer|business intelligence|\bbi\b|\bdba\b|banco de dados|\bdados\b|big data|etl"),
    ("security", r"seguranca (da informacao|cibernetica)|security|appsec|infosec|pentest|cyber|soc analyst|devsecops"),
    ("devops_sre", r"reliability|network engineer|devops|\bsre\b|site reliability|platform engineer|engenheir[oa] de plataforma|infraestrutura|infrastructure|sysadmin|kubernetes|cloud|aws|azure|gcp|administrador de (redes|sistemas)|nuvem"),
    ("qa", r"\bqa\b|quality assurance|\bsdet\b|test|qualidade de software|engenheir[oa] de qualidade|automacao de testes"),
    ("mobile", r"mobile|android|\bios\b|flutter|react native|swift|kotlin"),
    ("architecture", r"arquitet[oa]|architect"),
    ("leadership", r"tech(nical)? lead|engineering (manager|director|lead)|gerente de (engenharia|desenvolvimento|tecnologia|ti)|\bcto\b|head of|lider tecnic|coordenador de (desenvolvimento|ti)"),
    ("fullstack", r"full.?stack"),
    ("frontend", r"front.?end|\breact\b|angular|\bvue\b|\bui engineer|web developer"),
    ("backend", r"distributed systems|systems? engineer|kernel|product engineer|back.?end|java\b|python|golang|\bgo\b|c#|\.net|dotnet|node|php|ruby|rust|kotlin|delphi|cobol|abap|api\b|software (engineer|developer)|desenvolvedor|programador|engenheir[oa] de software|developer"),
)
FAMILY_RE = [(name, re.compile(rx, re.I)) for name, rx in FAMILIES]
FAMILY_LABELS = {
    "backend": "Back-end", "frontend": "Front-end", "fullstack": "Full stack", "mobile": "Mobile",
    "data": "Dados", "ai_ml": "IA / Machine Learning", "devops_sre": "DevOps / SRE / Cloud",
    "security": "Segurança", "qa": "QA / Testes", "architecture": "Arquitetura",
    "leadership": "Liderança técnica", "other_tech": "Outras (tecnologia)",
}
SENIORITY_LABELS = {
    "intern": "Estágio", "junior": "Júnior", "mid": "Pleno", "senior": "Sênior",
    "staff": "Staff / Especialista", "lead": "Líder / Gestão",
}
REMOTE_LABELS = {"remote": "Remoto", "hybrid": "Híbrido", "onsite": "Presencial"}

def is_tech(title, department=""):
    t = norm(title)
    if not t.strip():
        return False
    if NOT_TECH.search(t):
        return False
    if TECH.search(t):
        return True
    if re.search(r"\b(estagio|estagiari[oa]|intern(ship)?|trainee)\b.*\b(desenvolv|software|dados|data|ti\b|tecnologia|programa|sistemas)", t):
        return True
    # Departamento técnico ajuda só quando o título é genérico ("Especialista Pleno").
    d = norm(department)
    if re.search(r"negocios|comercial|vendas|sales|marketing|\brh\b|people|financ|juridic|legal|suporte|support|customer", d):
        return False
    return bool(re.search(r"\b(engineering|engenharia de software|tecnologia da informacao|technology|desenvolvimento de (software|sistemas)|data|dados|\bti\b)\b", d)) and \
        bool(re.search(r"\b(specialist|especialista|analista|analyst)\b", t))

def family(title, department=""):
    t = norm(title)
    for name, rx in FAMILY_RE:
        if rx.search(t):
            return name
    d = norm(department)
    for name, rx in FAMILY_RE:
        if rx.search(d):
            return name
    return "other_tech"

def seniority(title):
    t = norm(title)
    if re.search(r"\b(estagi|intern\b|internship|trainee|jovem aprendiz|aprendiz)", t):
        return "intern"
    if re.search(r"\b(head of|diretor|director|vp\b|cto\b|gerente|manager|coordenador|tech lead|lider|team lead|engineering lead|lead engineer|\blead\b)", t):
        return "lead"
    if re.search(r"\b(staff|principal|distinguished|especialista|specialist|architect|arquitet)", t):
        return "staff"
    if re.search(r"\b(senior|sr\.?|sênior|senior)\b|\bsr\b|\bsenior\b", t):
        return "senior"
    if re.search(r"\b(junior|jr\.?|entry.?level|iniciante|associate)\b|\bjr\b", t):
        return "junior"
    if re.search(r"\b(pleno|pl\b|mid.?level|intermediate|intermediario)\b", t):
        return "mid"
    m = re.search(r"\b(i{1,3}|iv|v|[1-5])\s*$", t.strip(" -()"))
    if m:
        level = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5}.get(m.group(1)) or (int(m.group(1)) if m.group(1).isdigit() else 0)
        return {1: "junior", 2: "mid", 3: "senior", 4: "staff", 5: "staff"}.get(level, "")
    return ""

def remote_kind(*texts, flag=None, workplace=None):
    """Retorna remote/hybrid/onsite ou '' quando não há evidência."""
    w = norm(workplace or "")
    if w:
        if "remote" in w or "remot" in w:
            return "remote"
        if "hybrid" in w or "hibrid" in w:
            return "hybrid"
        if "on-site" in w or "onsite" in w or "presencial" in w or "on site" in w:
            return "onsite"
    blob = norm(" ".join(str(t or "") for t in texts))
    if re.search(r"\b(hibrid|hybrid)", blob):
        return "hybrid"
    if flag is True or re.search(r"\b(remot|home.?office|anywhere|work from home|teletrabalho)", blob):
        return "remote"
    if re.search(r"\b(presencial|on-?site|in.?office)\b", blob):
        return "onsite"
    return ""

BR_WORDS = re.compile(r"\b(brasil|brazil|sao paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|florianopolis|campinas|recife|"
                      r"brasilia|fortaleza|salvador|goiania|manaus|belem|vitoria|natal|joinville|blumenau|uberlandia|ribeirao preto|"
                      r"santos|osasco|barueri|sao jose dos campos|maringa|londrina|cuiaba|campo grande|joao pessoa|maceio|teresina|"
                      r"aracaju|sao luis|palmas|porto velho|rio branco|macapa|boa vista|niteroi|jundiai|sorocaba)\b")
BR_UF = re.compile(r"(,|\-|/)\s*(sp|rj|mg|rs|pr|sc|ba|go|df|pe|ce|es|am|pa|mt|ms|pb|rn|al|se|pi|ma|to|ro|ac|ap|rr)\b")

def country_of(location, hint=""):
    h = norm(hint)
    if h in ("br", "bra", "brasil", "brazil"):
        return "BR"
    loc = norm(location)
    if BR_WORDS.search(loc) or BR_UF.search(loc) or re.search(r"\bbr\b", loc):
        return "BR"
    if h and len(h) == 2:
        return h.upper()
    return ""

def is_global_remote(location, remote):
    """Vaga remota sem país específico (candidato do Brasil pode se interessar, mas confirme elegibilidade)."""
    return remote == "remote" and not country_of(location)

def tags(title, description=""):
    blob = norm(title + " " + description[:1500])
    found = []
    for tag, rx in (("python", r"\bpython\b"), ("java", r"\bjava\b"), ("javascript", r"\bjavascript\b|\bjs\b"),
                    ("typescript", r"\btypescript\b"), ("react", r"\breact\b"), ("angular", r"\bangular\b"),
                    ("node", r"\bnode(\.?js)?\b"), ("dotnet", r"\.net|\bdotnet\b|\bc#"), ("go", r"\bgolang\b|\bgo developer\b"),
                    ("rust", r"\brust\b"), ("php", r"\bphp\b"), ("ruby", r"\bruby\b"), ("kotlin", r"\bkotlin\b"),
                    ("swift", r"\bswift\b"), ("aws", r"\baws\b"), ("azure", r"\bazure\b"), ("gcp", r"\bgcp\b|google cloud"),
                    ("kubernetes", r"\bkubernetes\b|\bk8s\b"), ("docker", r"\bdocker\b"), ("sql", r"\bsql\b"),
                    ("llm", r"\bllm\b|\bgenai\b|generative ai"), ("delphi", r"\bdelphi\b"), ("sap", r"\bsap\b|\babap\b")):
        if re.search(rx, blob):
            found.append(tag)
    return ",".join(found)

# ------------------------------------------------------------------ local (cidade / UF)
BR_STATES = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
    "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul", "MG": "Minas Gerais",
    "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
    "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins",
}
_STATE_BY_NAME = {norm(name): uf for uf, name in BR_STATES.items()}
_STATE_BY_NAME["federal district"] = "DF"
_CITY_UF = {
    "sao paulo": "SP", "rio de janeiro": "RJ", "belo horizonte": "MG", "curitiba": "PR", "porto alegre": "RS", "florianopolis": "SC",
    "brasilia": "DF", "recife": "PE", "salvador": "BA", "fortaleza": "CE", "goiania": "GO", "campinas": "SP", "manaus": "AM", "belem": "PA",
    "vitoria": "ES", "joinville": "SC", "blumenau": "SC", "uberlandia": "MG", "ribeirao preto": "SP", "londrina": "PR", "maringa": "PR",
    "osasco": "SP", "barueri": "SP", "santos": "SP", "niteroi": "RJ", "sao jose dos campos": "SP", "jundiai": "SP", "sorocaba": "SP",
    "natal": "RN", "joao pessoa": "PB", "maceio": "AL", "teresina": "PI", "aracaju": "SE", "sao luis": "MA", "cuiaba": "MT",
    "campo grande": "MS", "palmas": "TO", "santo andre": "SP", "sao bernardo do campo": "SP", "guarulhos": "SP", "contagem": "MG",
}
_NOT_CITY = re.compile(r"^(brasil|brazil|br|remote|remoto|hybrid|hibrido|on.?site|presencial|anywhere|latam|latin america|home ?office|"
                       r"(remote|remoto|hybrid|hibrido)\b.*|worldwide|global|n/?a|-+)$")

def parse_place(location, country=""):
    """(cidade, UF) de um texto de localização brasileiro. Retorna ('','') quando não há evidência."""
    if country != "BR" or not location:
        return "", ""
    text = re.split(r"\s+(?:or|ou)\s+", str(location), maxsplit=1)[0]     # "Curitiba or São Paulo": fica a 1ª opção
    text = re.sub(r"[()]", ",", text)
    parts = [p.strip(" .") for p in re.split(r"[,;|/]|\s[-–]\s", text) if p.strip(" .")]
    uf, city = "", ""
    for part in parts:
        n = norm(part)
        if len(n) == 2 and n.upper() in BR_STATES:
            uf = uf or n.upper()
        elif n in _STATE_BY_NAME and (city or n not in ("sao paulo", "rio de janeiro")):
            uf = uf or _STATE_BY_NAME[n]      # "Campinas, São Paulo": o 2º "São Paulo" é o estado
        elif _NOT_CITY.match(n):
            continue
        elif not city:
            city = part
    if city and not uf:
        uf = _CITY_UF.get(norm(city), "")
    return city[:80], uf
