"""Normalização, escape HTML e extração de texto simples."""
import html as htmllib
import re
import unicodedata


def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold())
                   if not unicodedata.combining(c))


def esc(value):
    return htmllib.escape(str(value if value is not None else ""), quote=True)


def plain(markup, limit=3000):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", str(markup or ""), flags=re.S | re.I)
    text = htmllib.unescape(re.sub(r"<[^>]+>", " ", text))
    return " ".join(text.split())[:limit]
