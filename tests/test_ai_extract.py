import unittest
from jobfinder.domain.models import RenderedPage
from jobfinder.ingestion import ai_extract

BASE = "https://acme.com.br"


def page(links, text="Trabalhe conosco. Engenheiro de Software Sênior. Analista de Dados Pleno."):
    return RenderedPage(BASE + "/carreiras", "<html></html>", text, tuple(links))


class FakeLlm:
    def __init__(self, answer):
        self.answer, self.calls = answer, []
    def chat_json(self, system, user, *, max_tokens=1200, cache_key=None):
        self.calls.append((user, cache_key))
        return self.answer


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.links = [(BASE + "/vagas/1", "Engenheiro de Software Sênior"), (BASE + "/vagas/2", "Analista de Dados Pleno"),
                      (BASE + "/politica", "Política de privacidade"), (BASE + "/vagas/3", "Ver vaga")]
        self.page = page([(u, l) for u, l in self.links])

    def verify(self, jobs):
        return ai_extract.verify({"jobs": jobs}, self.page, self.links)

    def test_accepts_matching_title_and_label(self):
        got = self.verify([{"link": 0, "title": "Engenheiro de Software Sênior", "location": "São Paulo"}])
        self.assertEqual((got[0]["title"], got[0]["url"], got[0]["location"]), ("Engenheiro de Software Sênior", BASE + "/vagas/1", "São Paulo"))
        self.assertEqual(len(got[0]["ext_id"]), 16)

    def test_wrong_index_is_rejected(self):
        # caso real: o modelo apontou o link 2 (privacidade) para o título do link 0
        self.assertEqual(self.verify([{"link": 2, "title": "Engenheiro de Software Sênior"}]), [])

    def test_generic_label_needs_title_in_page_text(self):
        self.assertEqual(len(self.verify([{"link": 3, "title": "Engenheiro de Software Sênior"}])), 1)     # está no texto da página
        self.assertEqual(self.verify([{"link": 3, "title": "Diretor de Marte Interplanetário"}]), [])      # inventado

    def test_malformed_items_are_ignored(self):
        bad = [{"link": 99, "title": "Engenheiro de Software Sênior"}, {"link": -1, "title": "Engenheiro de Software Sênior"},
               {"link": True, "title": "Engenheiro de Software Sênior"}, {"link": "0", "title": "Engenheiro de Software Sênior"},
               {"link": 0, "title": 5}, {"link": 0, "title": "ab"}, "texto", None]
        self.assertEqual(self.verify(bad), [])
        for answer in (None, [], {"jobs": "x"}, {"outra": 1}):
            self.assertEqual(ai_extract.verify(answer, self.page, self.links), [])

    def test_duplicate_link_counted_once(self):
        item = {"link": 0, "title": "Engenheiro de Software Sênior"}
        self.assertEqual(len(self.verify([item, item])), 1)


class LinksAndPromptTests(unittest.TestCase):
    def test_only_company_domain_https_deduped(self):
        links = [(BASE + "/vagas/1", "A vaga"), (BASE + "/vagas/1", "A vaga"), ("https://outro.com/vaga", "Outra"), ("http://acme.com.br/x", "http"),
                 (BASE + "/doc.pdf", "PDF"), ("https://careers.acme.com.br/v/9", "Sub"), ("https://127.0.0.1/x", "ip")]
        got = ai_extract.usable_links(page(links), "acme.com.br")
        self.assertEqual([u for u, _ in got], [BASE + "/vagas/1", "https://careers.acme.com.br/v/9"])

    def test_extract_uses_cache_key_per_content_and_skips_without_links(self):
        p = page([(BASE + "/vagas/1", "Engenheiro de Software Sênior")])
        llm = FakeLlm({"jobs": [{"link": 0, "title": "Engenheiro de Software Sênior"}]})
        self.assertEqual(len(ai_extract.extract_jobs(llm, p, "acme.com.br")), 1)
        other = page([(BASE + "/vagas/1", "Engenheiro de Software Sênior")], text="outro texto")
        ai_extract.extract_jobs(llm, other, "acme.com.br")
        self.assertNotEqual(llm.calls[0][1], llm.calls[1][1])
        self.assertTrue(llm.calls[0][1].startswith("extract:"))
        self.assertEqual(ai_extract.extract_jobs(FakeLlm({}), page([]), "acme.com.br"), [])
        self.assertLessEqual(len(llm.calls[0][0]), ai_extract.MAX_TEXT + 20000)


if __name__ == "__main__":
    unittest.main()
