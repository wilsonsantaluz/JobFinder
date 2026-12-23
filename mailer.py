"""Envio de e-mail pelo contato do site (SMTP com STARTTLS). Credenciais só em arquivo no servidor, nunca no git.

Arquivo JSON: {"username": "...", "password": "...", "to": "destino@...", "host": "smtp.gmail.com", "port": 587}
"""
import json
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path


def load_smtp(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("username") and data.get("password") and data.get("to"):
            return {"host": str(data.get("host") or "smtp.gmail.com"), "port": int(data.get("port") or 587),
                    "username": str(data["username"]), "password": str(data["password"]).replace(" ", ""), "to": str(data["to"])}
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return None


def one_line(text, limit):
    return re.sub(r"[\r\n\t]+", " ", text or "").strip()[:limit]


def build(cfg, name, reply_to, message, ip=""):
    """Remetente e destinatário são fixos; o visitante só controla Reply-To (validado) e o texto, sem quebras de linha nos cabeçalhos."""
    msg = EmailMessage()
    msg["From"] = cfg["username"]
    msg["To"] = cfg["to"]
    msg["Reply-To"] = one_line(reply_to, 254)
    msg["Subject"] = f"[JobFinder] Mensagem de {one_line(name, 60)}"
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain="jobfinder.local")
    msg.set_content(f"De: {one_line(name, 80)} <{one_line(reply_to, 254)}>\nIP: {ip}\n\n{message}")
    return msg


def send(cfg, msg):
    """True se o servidor SMTP aceitou a mensagem. Qualquer falha devolve False (o chamador mostra erro genérico)."""
    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(cfg["username"], cfg["password"])
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError, ssl.SSLError):
        return False
