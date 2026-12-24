import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from jobfinder.infra.llm import BudgetExceeded, LlmClient, LlmError, load_llm_config, parse_json_object
from jobfinder.infra.llm_ledger import LlmLedger

PROVIDERS = [{"name": "a", "base_url": "https://a.example/v1", "api_key": "KEY-A", "model": "m-a", "extra": {}},
             {"name": "b", "base_url": "https://b.example/v1", "api_key": "KEY-B", "model": "m-b", "extra": {}}]
CONFIG = {"providers": PROVIDERS, "daily_calls": 5, "timeout": 5}


class Resp:
    def __init__(self, content, usage=None):
        self.body = json.dumps({"choices": [{"message": {"content": content}}], "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5}}).encode()
    def read(self, n=-1):
        return self.body
    def __enter__(self):
        return self
    def __exit__(self, *a):
        return False


def http_error(code, headers=None):
    return HTTPError("https://x", code, "err", headers or {}, io.BytesIO(b""))


class Script:
    """urlopen falso: cada chamada consome o próximo item (resposta ou exceção) e guarda a requisição."""
    def __init__(self, *steps):
        self.steps, self.requests = list(steps), []
    def __call__(self, req, timeout=None):
        self.requests.append(req)
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def client(script, ledger=None, config=CONFIG):
    return LlmClient(config, ledger, urlopen=script, sleep=lambda s: None)


class ParseTests(unittest.TestCase):
    def test_parse_tolerates_fences_and_text(self):
        self.assertEqual(parse_json_object('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_json_object('Claro! {"a": {"b": 2}} fim'), {"a": {"b": 2}})
        for bad in ("", "sem json", "[1,2]", "{quebrado"):
            with self.assertRaises(ValueError, msg=bad):
                parse_json_object(bad)

    def test_config_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "llm.json"
            self.assertIsNone(load_llm_config(f))
            f.write_text("lixo"); self.assertIsNone(load_llm_config(f))
            f.write_text(json.dumps({"providers": [{"name": "x"}, {"name": "ftp", "base_url": "ftp://x", "api_key": "k", "model": "m"}]}))
            self.assertIsNone(load_llm_config(f))
            f.write_text(json.dumps({"providers": [{"name": "ok", "base_url": "https://x/v1/", "api_key": "k", "model": "m"}], "daily_calls": 7}))
            cfg = load_llm_config(f)
            self.assertEqual((cfg["providers"][0]["base_url"], cfg["daily_calls"], cfg["timeout"]), ("https://x/v1", 7, 60))


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.ledger = LlmLedger(self.db)

    def test_success_request_shape_and_usage(self):
        script = Script(Resp('{"ok": true}'))
        self.assertEqual(client(script, self.ledger).chat_json("sys", "user", max_tokens=77), {"ok": True})
        req = script.requests[0]
        body = json.loads(req.data)
        self.assertEqual(req.full_url, "https://a.example/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer KEY-A")
        self.assertIn("JobFinder", req.get_header("User-agent"))
        self.assertEqual((body["model"], body["max_tokens"], body["temperature"], body["response_format"]), ("m-a", 77, 0, {"type": "json_object"}))
        self.assertEqual(self.ledger.summary()[0]["prompt_tokens"], 10)

    def test_fallback_to_second_provider_and_error_accounting(self):
        script = Script(http_error(500), Resp('{"from": "b"}'))
        self.assertEqual(client(script, self.ledger).chat_json("s", "u"), {"from": "b"})
        rows = {r["provider"]: r for r in self.ledger.summary()}
        self.assertEqual((rows["a"]["errors"], rows["b"]["calls"]), (1, 1))

    def test_rate_limit_retries_then_succeeds_and_400_retries_without_json_mode(self):
        script = Script(http_error(429, {"Retry-After": "1"}), Resp('{"x": 1}'))
        self.assertEqual(client(script).chat_json("s", "u"), {"x": 1})
        script = Script(http_error(400), Resp('{"y": 2}'))
        self.assertEqual(client(script).chat_json("s", "u"), {"y": 2})
        self.assertNotIn("response_format", json.loads(script.requests[1].data))

    def test_refused_credential_disables_provider_for_the_run(self):
        script = Script(http_error(401), Resp('{"b": 1}'), Resp('{"b": 2}'))
        c = client(script)
        self.assertEqual(c.chat_json("s", "u"), {"b": 1})
        self.assertEqual(c.chat_json("s", "u"), {"b": 2})
        self.assertEqual([r.full_url.split("/")[2] for r in script.requests], ["a.example", "b.example", "b.example"])

    def test_total_failure_raises_without_leaking_keys(self):
        script = Script(URLError("sem rede"), URLError("sem rede"), Resp("não é json"), Resp("ainda não"))
        with self.assertRaises(LlmError) as ctx:
            client(script).chat_json("s", "u")
        self.assertNotIn("KEY-", str(ctx.exception))

    def test_cache_and_daily_budget(self):
        script = Script(Resp('{"n": 1}'))
        c = client(script, self.ledger)
        self.assertEqual(c.chat_json("s", "u", cache_key="k1"), {"n": 1})
        self.assertEqual(c.chat_json("s", "u", cache_key="k1"), {"n": 1})          # do cache: sem nova chamada
        self.assertEqual(len(script.requests), 1)
        script = Script(*[Resp('{"n": 2}') for _ in range(10)])
        c = client(script, self.ledger)
        for i in range(4):                                                         # 1 já gasta + 4 = teto de 5
            c.chat_json("s", "u", cache_key=f"novo{i}")
        with self.assertRaises(BudgetExceeded):
            c.chat_json("s", "u", cache_key="estourou")
        self.assertEqual(self.ledger.calls_today(), 5)


if __name__ == "__main__":
    unittest.main()
