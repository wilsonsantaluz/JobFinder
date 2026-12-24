"""Painel interno somente leitura do JobFinder."""
from jobfinder.infra.db import readonly
from jobfinder.web.dashboard.app import handler
from jobfinder.web.dashboard.queries import metrics
from jobfinder.web.dashboard.views import render

__all__ = ["handler", "metrics", "readonly", "render"]
