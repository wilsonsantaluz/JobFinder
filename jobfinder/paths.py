"""Caminhos centralizados de recursos, configurações e arquivos padrão do JobFinder."""
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent

CONFIG_DIR = REPO_ROOT / "config"
ASSETS_DIR = REPO_ROOT / "assets"
STATIC_DIR = PACKAGE_DIR / "web" / "static"

SITE_CSS = STATIC_DIR / "site.css"
DASHBOARD_CSS = STATIC_DIR / "dashboard.css"
BRAND_SVG = ASSETS_DIR / "brand.svg"

DEFAULT_DB = REPO_ROOT / "jobfinder.sqlite3"
DEFAULT_USERS_DB = REPO_ROOT / "users.sqlite3"
DEFAULT_DISCOVERY_CONFIG = CONFIG_DIR / "discovery_sources.json"
DEFAULT_ATS_SEEDS = CONFIG_DIR / "ats_seeds.json"
DEFAULT_COMPANIES_CONFIG = CONFIG_DIR / "companies.json"
