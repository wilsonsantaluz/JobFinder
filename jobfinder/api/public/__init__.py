"""API FastAPI e SPA do portal público JobFinder."""
from jobfinder.api.public.app import create_public_app
from jobfinder.api.security import PROJECT_URL, PUBLIC_URL

__all__ = ["PROJECT_URL", "PUBLIC_URL", "create_public_app"]
