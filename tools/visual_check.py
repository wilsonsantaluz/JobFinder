"""Smoke test visual/interativo opcional (requer Playwright + Chromium instalados)."""
import argparse
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobfinder.api.public import create_public_app
from tests.test_site import seed

parser = argparse.ArgumentParser(description="Local visual/interaction smoke test (synthetic data only)")
parser.add_argument("--output", default="visual-check")
parser.add_argument("--chromium", help="Optional existing Chromium binary")
args = parser.parse_args()
output = Path(args.output)
output.mkdir(parents=True, exist_ok=True)

with tempfile.TemporaryDirectory() as d:
    db = str(Path(d) / "test.sqlite3")
    users = str(Path(d) / "users.sqlite3")
    seed(db)
    con = sqlite3.connect(db)
    for ext, title, company in [
        ("1", "Engenheiro de Dados Sênior", "Nuvem Digital"),
        ("2", "Senior Software Engineer · .NET", "Arco Tecnologia"),
        ("3", "AI Architect", "Horizonte Labs"),
        ("5", "Mobile Developer Jr", "Mobi Studio"),
    ]:
        con.execute("UPDATE postings SET title=?, company=? WHERE ext_id=?", (title, company, ext))
    con.commit()
    job = con.execute("SELECT id FROM postings WHERE ext_id=1").fetchone()[0]
    con.close()

    app = create_public_app(db, users_db=users, secure_cookies=False, per_minute=1000)
    config = uvicorn.Config(app, host="127.0.0.1", port=18799, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(0.8)
    base = "http://127.0.0.1:18799"
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=args.chromium, headless=True)
            for kind, viewport, scheme in [
                ("desktop", {"width": 1440, "height": 1000}, "light"),
                ("mobile", {"width": 390, "height": 844}, "light"),
                ("dark", {"width": 1440, "height": 1000}, "dark"),
            ]:
                page = browser.new_page(viewport=viewport, color_scheme=scheme)
                for path, name in [("/", "home"), ("/empresas", "companies"), (f"/vaga/{job}", "detail"), ("/entrar", "login"), ("/cadastro", "register")]:
                    result = page.goto(base + path, wait_until="networkidle")
                    assert result.status == 200, (kind, path, result.status)
                    page.screenshot(path=str(output / f"{kind}-{name}.png"), full_page=True)
                page.close()
                print("PASS", kind, flush=True)
            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
