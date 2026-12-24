"""Integração opcional com Cloudflare Turnstile (anti-robô)."""
import json
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

TURNSTILE_VERIFY = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_CSP = ("default-src 'none'; img-src 'self'; style-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
                 "script-src https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; "
                 "connect-src https://challenges.cloudflare.com")


def load_turnstile(path):
    """Lê {"sitekey","secret"}; ausente ou inválido = Turnstile desligado (as chaves nunca ficam no git)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("sitekey") and data.get("secret"):
            return {"sitekey": str(data["sitekey"]), "secret": str(data["secret"])}
    except (OSError, ValueError, AttributeError):
        pass
    return None


def turnstile_verify(secret, token, ip=""):
    """Confirma o desafio no servidor da Cloudflare. Qualquer falha de rede conta como reprovado."""
    if not token or len(token) > 2048:
        return False
    body = urlencode({"secret": secret, "response": token, **({"remoteip": ip} if ip else {})}).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TURNSTILE_VERIFY, data=body), timeout=8) as r:
            return json.loads(r.read(20000)).get("success") is True
    except (urllib.error.URLError, OSError, ValueError):
        return False
