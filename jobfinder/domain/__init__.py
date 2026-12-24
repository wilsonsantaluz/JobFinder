"""Camada de domínio puro: modelos, contratos (ports), texto, taxonomia e evidências."""
from jobfinder.domain.models import BoardStatus, JobPostingData, SearchFilters
from jobfinder.domain.ports import (
    AtsAdapter,
    ClockPort,
    HttpClientPort,
    MailerPort,
    RateLimiterPort,
    TurnstileVerifierPort,
)

__all__ = [
    "AtsAdapter",
    "BoardStatus",
    "ClockPort",
    "HttpClientPort",
    "JobPostingData",
    "MailerPort",
    "RateLimiterPort",
    "SearchFilters",
    "TurnstileVerifierPort",
]
