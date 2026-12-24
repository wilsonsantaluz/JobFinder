"""API FastAPI e SPA do painel interno somente leitura."""
from jobfinder.api.dashboard.app import create_dashboard_app
from jobfinder.api.dashboard.queries import metrics

__all__ = ["create_dashboard_app", "metrics"]
