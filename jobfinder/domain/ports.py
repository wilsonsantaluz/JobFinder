"""Contratos (Ports) em typing.Protocol para inversão de dependência (DIP/ISP)."""
from typing import Any, Protocol

from jobfinder.domain.models import RenderedPage


class ClockPort(Protocol):
    """Fonte de timestamp UTC em segundos (facilita testes determinísticos)."""

    def __call__(self) -> float: ...


class HttpClientPort(Protocol):
    """Cliente HTTP seguro com suporte a JSON e páginas HTML sujeitas a robots.txt."""

    def get(self, url: str, headers: dict[str, str] | None = None) -> tuple[str, str]: ...

    def json(self, url: str, headers: dict[str, str] | None = None) -> Any: ...

    def page(self, url: str) -> tuple[str, str]: ...


class AtsAdapter(Protocol):
    """Contrato de um adaptador de plataforma ATS (OCP)."""

    def __call__(self, client: HttpClientPort, board: str) -> list[dict[str, Any]]: ...


class RateLimiterPort(Protocol):
    """Limitador de taxa por chave (em memória ou distribuído no futuro)."""

    def check(self, key: Any, now: float | None = None) -> bool: ...

    def hit(self, key: Any, now: float | None = None) -> None: ...

    def allow(self, key: Any, now: float | None = None) -> bool: ...


class TurnstileVerifierPort(Protocol):
    """Verificação anti-robô opcional no servidor."""

    def __call__(self, secret: str, token: str, ip: str = "") -> bool: ...


class MailerPort(Protocol):
    """Envio de mensagem de e-mail para o formulário de contato opcional."""

    def __call__(self, cfg: dict[str, Any], msg: Any) -> bool: ...


class PageRendererPort(Protocol):
    """Renderizador de páginas com JavaScript (navegador headless), isolado na borda da aplicação."""

    def render(self, url: str) -> RenderedPage: ...

    def close(self) -> None: ...


class LlmPort(Protocol):
    """Modelo de linguagem que devolve um objeto JSON; com cache e orçamento aplicados pela implementação."""

    def chat_json(self, system: str, user: str, *, max_tokens: int = 1200, cache_key: str | None = None) -> dict[str, Any]: ...
