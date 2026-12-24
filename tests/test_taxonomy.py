import unittest
from jobfinder.domain import taxonomy as t

class TaxonomyTests(unittest.TestCase):
    def test_tech_detection(self):
        for title in ("Desenvolvedor Backend Sênior (Java)", "Senior Software Engineer, Platform", "Engenheiro de Dados Pleno",
                      "AI Architect", "Arquiteto de Soluções Cloud", "SRE", "Cientista de Dados Sênior", "QA Automation Engineer",
                      "Programador Delphi", "Software Engineer II, Data Enablement Platform", "Machine Learning Engineer (LLMs)", "Estágio em Desenvolvimento", "Gerente de Engenharia"):
            self.assertTrue(t.is_tech(title), title)
        for title in ("Engenheiro Civil Sênior", "Sales Engineer", "Vendedor Externo", "Motorista", "Analista de Marketing",
                      "Product Designer", "Customer Success Manager", "Analista Contábil", "Engenheiro de Produção",
                      "Banco de Talentos Software", "Gerente de Negócios PJ - Agência Mairiporã/SP", "Technical Recruiter - Engineering",
                      "Senior Solutions Engineer", "Customer Engineer", "Product Counsel, Spend Software", "Manager, Field Engineering"):
            self.assertFalse(t.is_tech(title), title)

    def test_department_only_helps_for_generic_titles(self):
        self.assertTrue(t.is_tech("Especialista Sênior", "Engineering"))
        self.assertFalse(t.is_tech("Gerente de Contas", "Desenvolvimento de Negócios"))
        self.assertFalse(t.is_tech("Especialista Pleno", "Marketing"))

    def test_family_and_seniority(self):
        self.assertEqual(t.family("Engenheiro de Dados Pleno"), "data")
        self.assertEqual(t.family("AI Architect"), "ai_ml")
        self.assertEqual(t.family("Full Stack Developer"), "fullstack")
        self.assertEqual(t.family("Mobile Developer Jr"), "mobile")
        self.assertEqual(t.family("Research Engineer, Alignment"), "ai_ml")
        self.assertEqual(t.seniority("Mobile Developer Jr"), "junior")
        self.assertEqual(t.seniority("Desenvolvedor Backend Sênior"), "senior")
        self.assertEqual(t.seniority("Software Engineer II"), "mid")
        self.assertEqual(t.seniority("Tech Lead"), "lead")
        self.assertEqual(t.seniority("Estágio em TI"), "intern")
        self.assertEqual(t.seniority("Programador Delphi"), "")

    def test_remote_and_country(self):
        self.assertEqual(t.remote_kind("Remote - Brazil"), "remote")
        self.assertEqual(t.remote_kind("Curitiba", workplace="Hybrid"), "hybrid")
        self.assertEqual(t.remote_kind("Curitiba", workplace="on-site"), "onsite")
        self.assertEqual(t.remote_kind("Curitiba"), "")
        self.assertEqual(t.remote_kind("Anywhere", flag=True), "remote")
        self.assertEqual(t.country_of("São Paulo, SP"), "BR")
        self.assertEqual(t.country_of("Remote - Brazil"), "BR")
        self.assertEqual(t.country_of("Austin, TX", "US"), "US")
        self.assertEqual(t.country_of("Remote - EU"), "")
        self.assertTrue(t.is_global_remote("Remote - EU", "remote"))
        self.assertFalse(t.is_global_remote("Remote - Brazil", "remote"))

    def test_tags(self):
        self.assertEqual(t.tags("Senior Python Developer", "We use AWS and Kubernetes with Docker"), "python,aws,kubernetes,docker")

if __name__ == "__main__":
    unittest.main()

class PlaceTests(unittest.TestCase):
    def test_parse_place(self):
        cases = {"São Paulo, SP": ("São Paulo", "SP"), "Campinas, São Paulo, Brasil": ("Campinas", "SP"),
                 "Remote - Brazil": ("", ""), "Curitiba or São Paulo": ("Curitiba", "PR"), "São Paulo": ("São Paulo", "SP"),
                 "Porto Alegre / RS": ("Porto Alegre", "RS"), "Brazil (São Paulo - Hybrid)": ("São Paulo", "SP"),
                 "Rio de Janeiro, Rio de Janeiro, Brazil": ("Rio de Janeiro", "RJ"), "Florianópolis, Santa Catarina": ("Florianópolis", "SC"),
                 "Brasília, Distrito Federal": ("Brasília", "DF"), "Mairiporã/SP": ("Mairiporã", "SP"), "Cidade Pequena, MG": ("Cidade Pequena", "MG"),
                 "Brazil": ("", "")}
        for text, expected in cases.items():
            self.assertEqual(t.parse_place(text, "BR"), expected, text)
        self.assertEqual(t.parse_place("Austin, TX", "US"), ("", ""))
