"""Cliente de LLM para APIs compatíveis com OpenAI (Groq, DeepSeek, Ollama/llama.cpp local...). Somente stdlib.

Provedores são tentados em ordem (o primeiro é o preferido, os demais são reserva). Credenciais ficam em arquivo
JSON no servidor, nunca no git:
  {"providers": [{"name": "groq", "base_url": "https://api.groq.com/openai/v1", "api_key": "...", "model": "..."}, ...],
   "daily_calls": 400, "timeout": 60}
"""
import json
import re
import time
import urllib.error
import urllib.request
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

USER_AGENT = "JobFinder/1.0 (+https://jobfinder.wrluz.com)"     # Cloudflare (na frente dos provedores) recusa o UA padrão do urllib
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


class LlmError(RuntimeError):
    """Falha ao obter resposta utilizável de qualquer provedor."""


class BudgetExceeded(LlmError):
    """Teto diário de chamadas atingido."""


def load_llm_config(path):
    """Lê o arquivo de provedores; ausente ou inválido = IA desligada (o resto do sistema segue funcionando)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    providers = []
    for p in data.get("providers", []) if isinstance(data, dict) else []:
        if not isinstance(p, dict) or not all(isinstance(p.get(k), str) and p[k] for k in ("name", "base_url", "api_key", "model")):
            continue
        if urlsplit(p["base_url"]).scheme not in ("http", "https"):
            continue
        providers.append({"name": p["name"], "base_url": p["base_url"].rstrip("/"), "api_key": p["api_key"], "model": p["model"],
                          "extra": p.get("extra") if isinstance(p.get("extra"), dict) else {}})
    if not providers:
        return None
    return {"providers": providers, "daily_calls": int(data.get("daily_calls") or 400), "timeout": int(data.get("timeout") or 60)}


def parse_json_object(content):
    """Extrai o primeiro objeto JSON da resposta (tolera cercas de código e texto ao redor)."""
    text = FENCE.sub("", (content or "").strip())
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("resposta sem objeto JSON")
    value = json.loads(text[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("JSON não é um objeto")
    return value


class LlmClient:
    def __init__(self, config, ledger=None, urlopen=urllib.request.urlopen, sleep=time.sleep):
        self.providers, self.daily_calls, self.timeout = config["providers"], config["daily_calls"], config["timeout"]
        self.ledger, self.urlopen, self.sleep = ledger, urlopen, sleep
        self.dead = set()                # provedores com credencial recusada nesta execução
        if ledger:
            ledger.set_budget(self.daily_calls)

    def chat_json(self, system, user, *, max_tokens=1200, cache_key=None):
        if self.ledger and cache_key:
            hit = self.ledger.cached(cache_key)
            if hit:
                return json.loads(hit)
        if self.ledger and self.ledger.calls_today() >= self.daily_calls:
            raise BudgetExceeded(f"teto diário de {self.daily_calls} chamadas atingido")
        errors = []
        for provider in self.providers:
            if provider["name"] in self.dead:
                continue
            try:
                value, usage = self._ask(provider, system, user, max_tokens)
            except LlmError as exc:
                errors.append(f"{provider['name']}: {exc}")
                if self.ledger:
                    self.ledger.record(provider["name"], error=True)
                continue
            if self.ledger:
                self.ledger.record(provider["name"], usage.get("prompt_tokens"), usage.get("completion_tokens"))
                if cache_key:
                    self.ledger.store(cache_key, json.dumps(value, ensure_ascii=False), provider["name"])
            return value
        raise LlmError("; ".join(errors) or "nenhum provedor disponível")

    def _ask(self, provider, system, user, max_tokens):
        for attempt in range(2):
            try:
                body = self._request(provider, system, user, max_tokens, json_mode=attempt == 0)
                choice = body["choices"][0]["message"]["content"]
                return parse_json_object(choice), body.get("usage") or {}
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    self.dead.add(provider["name"])
                    raise LlmError(f"HTTP {exc.code} (credencial recusada)") from exc
                if exc.code == 429 and attempt == 0:
                    self.sleep(min(float(exc.headers.get("Retry-After") or 5), 20))
                    continue
                if exc.code == 400 and attempt == 0:
                    continue                          # alguns modelos não aceitam response_format: repete sem ele
                raise LlmError(f"HTTP {exc.code}") from exc
            except (OSError, HTTPException) as exc:
                raise LlmError(f"rede: {exc}") from exc
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                if attempt == 0:
                    continue
                raise LlmError(f"resposta inválida: {exc}") from exc
        raise LlmError("sem resposta utilizável")

    def _request(self, provider, system, user, max_tokens, json_mode):
        payload = {"model": provider["model"], "temperature": 0, "max_tokens": max_tokens,
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], **provider["extra"]}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        req = urllib.request.Request(provider["base_url"] + "/chat/completions", data=json.dumps(payload).encode(),
                                     headers={"Authorization": "Bearer " + provider["api_key"], "Content-Type": "application/json",
                                              "User-Agent": USER_AGENT})
        with self.urlopen(req, timeout=self.timeout) as response:
            return json.loads(response.read(2_000_000))
