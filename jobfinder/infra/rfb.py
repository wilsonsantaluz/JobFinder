"""Download dos dados abertos do CNPJ no compartilhamento público (WebDAV) da Receita Federal."""
import base64
import logging
import re
import shutil
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree

LOGGER = logging.getLogger("jobfinder.cnpj")
BASE = "https://arquivos.receitafederal.gov.br/public.php/webdav/Dados/Cadastros/CNPJ/"
# Token do link público de compartilhamento (não é segredo). A Receita já o trocou antes: use --token se mudar.
SHARE_TOKEN = "gn672Ad4CF8N6TK"
MONTH = re.compile(r"/(\d{4}-\d{2})/$")
DAV = "{DAV:}"
MIN_FREE_BYTES = 5_000_000_000                    # folga que o download nunca consome


class Share:
    def __init__(self, token=SHARE_TOKEN, opener=urlopen):
        self.auth = "Basic " + base64.b64encode((token + ":").encode()).decode()
        self.opener = opener

    def _open(self, url, method="GET", headers=None):
        request = Request(url, method=method, headers={"Authorization": self.auth, "User-Agent": "JobFinder/0.2", **(headers or {})})
        return self.opener(request, timeout=120)

    def _listing(self, path):
        """Nome (ou caminho) e tamanho de cada item de uma pasta."""
        with self._open(BASE + path, "PROPFIND", {"Depth": "1"}) as response:
            root = ElementTree.fromstring(response.read())
        out = []
        for node in root.iter(DAV + "response"):
            size = node.find(f".//{DAV}getcontentlength")
            out.append((node.findtext(DAV + "href") or "", int(size.text) if size is not None else 0))
        return out

    def latest_month(self):
        months = sorted(m.group(1) for href, _ in self._listing("") if (m := MONTH.search(href)))
        if not months:
            raise OSError("Nenhuma pasta mensal encontrada no compartilhamento da Receita")
        return months[-1]

    def sizes(self, month):
        return {href.rsplit("/", 1)[-1]: size for href, size in self._listing(month + "/") if not href.endswith("/")}

    def download(self, month, name, folder, size):
        """Baixa um arquivo; reaproveita o que já está completo e só dá o nome final quando o tamanho confere."""
        target = Path(folder) / name
        if target.exists() and target.stat().st_size == size:
            return target
        partial = target.with_suffix(".part")
        done = partial.stat().st_size if partial.exists() else 0
        if done >= size:
            done = 0
        if shutil.disk_usage(folder).free < size - done + MIN_FREE_BYTES:
            raise OSError(f"Pouco espaço em disco para baixar {name}")
        LOGGER.info("Baixando %s (%.0f MB)", name, size / 1e6)
        headers = {"Range": f"bytes={done}-"} if done else {}
        with self._open(f"{BASE}{month}/{name}", headers=headers) as response:
            resumed = done and response.status == 206          # 200 = servidor mandou tudo de novo
            with open(partial, "ab" if resumed else "wb") as out:
                shutil.copyfileobj(response, out, 1 << 20)
        if partial.stat().st_size != size:
            raise OSError(f"Download incompleto: {name}")
        partial.replace(target)
        return target
