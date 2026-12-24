"""Validação, hashing de senhas, códigos de recuperação e regras de apelido/comentário."""
import base64
import hashlib
import hmac
import re
import secrets
import unicodedata

SESSION_DAYS = 30
MIN_PASSWORD = 6
MAX_PASSWORD = 200
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,}$")
SCRYPT = (2 ** 14, 8, 1)
COMMON = {"123456", "654321", "1234567", "12345678", "qwerty", "abcdef", "abc123", "senha1", "senha123", "password", "1234567890", "12345678910", "0123456789", "password12", "senha12345", "qwertyuiop", "1q2w3e4r5t", "abcdefghij",
          "passw0rd123", "123456789a", "brasil2026", "senha123456"}
COMMENT_MIN, COMMENT_MAX = 3, 1000
REPORTS_TO_HIDE = 3
RESERVED_NICKS = {"admin", "administrador", "moderador", "jobfinder", "suporte", "sistema", "root"}
NICK_RE = re.compile(r"^[\w .\-]{3,24}$")
URL_RE = re.compile(r"(https?:|www\.|\b[a-z0-9-]+\.(com|net|org|io|br|dev|app|xyz|info|me|co|ly)\b)", re.I)


class AccountError(Exception):
    """Erro de validação mostrável ao usuário (mensagem em português)."""


def hash_password(password):
    n, r, p = SCRYPT
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return "scrypt$%d$%d$%d$%s$%s" % (n, r, p, base64.b64encode(salt).decode(), base64.b64encode(digest).decode())


def verify_password(password, stored):
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=len(expected))
        return hmac.compare_digest(got, expected)
    except (ValueError, TypeError):
        return False


_DUMMY = hash_password("senha-falsa-para-igualar-o-tempo")


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_email(email):
    email = (email or "").strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise AccountError("Informe um e-mail válido.")
    return email


def check_password(password, email=""):
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"A senha precisa ter pelo menos {MIN_PASSWORD} caracteres.")
    if len(password) > MAX_PASSWORD:
        raise AccountError("Senha longa demais.")
    low = password.lower()
    if low in COMMON or len(set(password)) < 4 or (email and low == email.split("@")[0]):
        raise AccountError("Escolha uma senha menos previsível.")


def nick_key(nickname):
    folded = "".join(c for c in unicodedata.normalize("NFKD", nickname.casefold()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", folded)


def check_nickname(nickname):
    nickname = " ".join((nickname or "").split())
    if not NICK_RE.match(nickname) or not re.search(r"[^\W_]", nickname):
        raise AccountError("Apelido: 3 a 24 caracteres (letras, números, espaço, ponto, hífen ou _).")
    key = nick_key(nickname)
    if len(key) < 3 or key in RESERVED_NICKS or key.isdigit() and len(key) > 8:
        raise AccountError("Escolha outro apelido.")
    return nickname, key


def clean_comment(body):
    body = "\n".join(line.rstrip() for line in (body or "").replace("\r", "").strip().split("\n"))
    while "\n\n\n" in body:
        body = body.replace("\n\n\n", "\n\n")
    if len(body) < COMMENT_MIN:
        raise AccountError("Escreva pelo menos algumas palavras.")
    if len(body) > COMMENT_MAX:
        raise AccountError(f"Comentário longo demais (máximo {COMMENT_MAX} caracteres).")
    if URL_RE.search(body):
        raise AccountError("Links e endereços de sites não são permitidos nos comentários.")
    if re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", body) or re.search(r"\(?\d{2}\)?\s?9?\d{4}[-\s]?\d{4}", body):
        raise AccountError("Não publique e-mails ou telefones (seus ou de outras pessoas).")
    return body


def new_recovery_code():
    raw = base64.b32encode(secrets.token_bytes(15)).decode().rstrip("=")      # 24 caracteres, 120 bits
    return "-".join(raw[i:i + 6] for i in range(0, 24, 6))


def norm_code(code):
    return re.sub(r"[^A-Z2-7]", "", (code or "").upper())
