"""Regras conservadoras de evidência de candidatura em HTML estático."""
import re
from html.parser import HTMLParser

from jobfinder.domain.text import norm

CLOSED = (
    "esta vaga nao aceita mais candidaturas", "vaga encerrada",
    "nao estamos mais aceitando candidaturas", "no longer accepting applications",
    "this job is no longer available", "job is no longer open",
    "this position has been filled", "job not found",
)

ROLE = re.compile(r"\b(software|developer|desenvolvedor[a]?|engenheir[oa] de dados|data engineer|data scientist|"
                  r"analista de sistemas|backend|back.end|full.stack|frontend|front.end|"
                  r"tech lead|arquiteto|arquitet[oa] de solucoes|devops|machine learning|"
                  r"engenheir[oa] de software|staff engineer|programador|platform engineer)\b", re.I)


class PageEvidence(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.text = []
        self.fields = set()
        self.submit = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag in ("script", "style", "template"):
            self.hidden += 1
        if self.hidden:
            return
        if tag == "input" and "disabled" not in data:
            field = (data.get("name") or data.get("id") or "").lower()
            if field:
                self.fields.add(field)
        if tag in ("button", "input") and data.get("type") == "submit" and "disabled" not in data:
            self.submit = True

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.text.append(data)


def classify_application(markup):
    page = PageEvidence()
    page.feed(markup)
    visible = norm(" ".join(page.text))
    if any(marker in visible for marker in CLOSED):
        return "closed", "Mensagem explícita de encerramento"
    # Evidência conservadora: não confundir botão genérico ou login com formulário.
    email = any("email" in field for field in page.fields)
    resume = any(any(word in field for word in ("resume", "curriculum", "curriculo", "cv"))
                 for field in page.fields)
    if page.submit and email and resume:
        return "confirmed", "Campos de e-mail e currículo e botão de envio presentes no HTML"
    return "uncertain", "Formulário não verificável no HTML estático"


def candidate(title, location):
    t = norm(title)
    loc = norm(location)
    if any(w in t for w in ("banco de talentos", "talent pool", "estagio", "internship")):
        return False
    if not ROLE.search(t):
        return False
    # localização ambígua não é eliminatória; relatório exibe o texto original
    if any(w in loc for w in ("united states", "canada", "united kingdom", "portugal", "mexico", "colombia", "argentina")) and not any(w in loc for w in ("brasil", "brazil")):
        return False
    return True
