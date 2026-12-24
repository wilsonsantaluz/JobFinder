"""Modelos imutáveis de domínio do JobFinder (apenas stdlib)."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class JobPostingData:
    """Representação normalizada de uma vaga observada em um ATS oficial."""

    ext_id: str
    title: str
    url: str
    location: str = ""
    department: str = ""
    posted: float | None = None
    description: str = ""
    flag: bool | None = None
    workplace: str | None = None
    country_hint: str = ""


@dataclass(frozen=True, slots=True)
class SearchFilters:
    """Critérios tipados de busca e ordenação sobre o catálogo de vagas."""

    q: str = ""
    familia: str = ""
    nivel: str = ""
    modo: str = ""
    pais: str = ""
    uf: str = ""
    cidade: str = ""
    empresa: str = ""
    periodo: str = ""
    ordem: str = "recentes"


@dataclass(frozen=True, slots=True)
class BoardStatus:
    """Resumo imutável da leitura de um board de ATS."""

    ats: str
    board: str
    state: str
    listed: int = 0
    tech: int = 0
    new: int = 0
    reopened: int = 0
    closed: int = 0
    error: str = ""


@dataclass(frozen=True, slots=True)
class RenderedPage:
    """Página após execução de JavaScript: HTML final, texto visível e links (href absoluto, rótulo)."""

    url: str
    html: str
    text: str
    links: tuple[tuple[str, str], ...] = ()
