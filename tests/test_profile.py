import tempfile
import unittest
from pathlib import Path

from jobfinder import accounts as acc
from jobfinder.accounts.profile import get_profile, load_owner_emails, put_profile
from jobfinder.api.public import create_public_app
from jobfinder.domain.profile import ProfileError, empty_profile, normalize_profile
from tests.test_site import ApiClientHelper, NICKS, seed

FULL = {
    "basics": {"full_name": "  Maria Dev ", "headline": "Engenheira de Software", "email": "m@x.com", "links": [{"label": "GitHub", "url": "https://github.com/m"}], "ignorado": 1},
    "experiences": [{"company": "Acme", "title": "Dev", "start": "2020-01", "end": "2022-06", "highlights": ["Reduziu custo em 30%", ""], "technologies": ["Python", "SQL"]},
                    {"company": "Beta", "title": "Tech Lead", "start": "2022-07", "end": "2099-01", "current": True}],
    "education": [{"institution": "USP", "degree": "Mestrado", "start": "2015-01", "end": "2017-12"}],
    "skills": [{"name": "Python", "level": "avancado", "years": 8}, {"name": "Docker"}],
    "languages": [{"name": "Inglês", "level": "Fluente"}],
    "certifications": [{"name": "AWS SAA", "issuer": "AWS", "year": "2023"}],
    "preferences": {"roles": ["Backend"], "work_modes": ["remote", "hybrid"], "contracts": ["clt", "pj"], "salary_min": 15000, "salary_currency": "brl"},
    "answers": [{"question": "Pretensão salarial?", "answer": "A combinar"}],
}


class DomainTests(unittest.TestCase):
    def test_normalizes_and_drops_unknown_keys(self):
        p = normalize_profile(FULL)
        self.assertEqual(p["basics"]["full_name"], "Maria Dev")
        self.assertNotIn("ignorado", p["basics"])
        self.assertEqual(p["experiences"][0]["highlights"], ["Reduziu custo em 30%"])
        self.assertEqual((p["experiences"][1]["current"], p["experiences"][1]["end"]), (True, ""))      # em andamento: sem data final
        self.assertEqual((p["languages"][0]["level"], p["preferences"]["salary_currency"], p["skills"][1]["years"]), ("fluente", "BRL", None))
        self.assertEqual(normalize_profile(p), p)                                                        # idempotente
        self.assertEqual(normalize_profile({}), empty_profile())

    def test_rejections(self):
        bad = [
            "texto", [], {"basics": {"links": [{"url": "http://x.com"}]}}, {"basics": {"links": [{"url": "javascript:alert(1)"}]}},
            {"basics": {"full_name": "x" * 121}}, {"experiences": [{"company": "A"}]}, {"experiences": [{"company": "A", "title": "B", "start": "2020-13"}]},
            {"experiences": "x"}, {"experiences": ["x"]}, {"experiences": [{"company": "A", "title": "B"}] * 31}, {"skills": [{"name": "X", "years": 99}]},
            {"skills": [{"name": "X", "years": True}]}, {"languages": [{"name": "X", "level": "deus"}]}, {"preferences": {"work_modes": ["praia"]}},
            {"preferences": {"contracts": ["escravo"]}}, {"preferences": {"salary_min": -1}}, {"answers": [{"question": "q"}]},
        ]
        for raw in bad:
            with self.assertRaises(ProfileError, msg=str(raw)[:60]):
                normalize_profile(raw)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.a = acc.Accounts(Path(self.tmp.name) / "u.sqlite3")
        self.uid, _ = self.a.register("m@x.com", "senha-bem-longa-1", "Maria Dev")

    def tearDown(self):
        self.tmp.cleanup()

    def test_roundtrip_export_and_cascade(self):
        self.assertEqual(get_profile(self.a, self.uid), (empty_profile(), None))
        saved, at = put_profile(self.a, self.uid, FULL)
        got, got_at = get_profile(self.a, self.uid)
        self.assertEqual((got, got_at), (saved, at))
        put_profile(self.a, self.uid, {"basics": {"full_name": "Outra"}})                      # sobrescreve
        self.assertEqual(get_profile(self.a, self.uid)[0]["basics"]["full_name"], "Outra")
        self.assertEqual(self.a.export(self.uid)["perfil"]["basics"]["full_name"], "Outra")      # LGPD: perfil sai na exportação
        self.assertTrue(self.a.delete_user(self.uid, "senha-bem-longa-1"))
        with self.a.db() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM profiles").fetchone()[0], 0)       # e some com a conta

    def test_invalid_does_not_overwrite_and_owner_file(self):
        put_profile(self.a, self.uid, FULL)
        with self.assertRaises(ProfileError):
            put_profile(self.a, self.uid, {"skills": [{"name": ""}]})
        self.assertEqual(get_profile(self.a, self.uid)[0]["basics"]["full_name"], "Maria Dev")
        f = Path(self.tmp.name) / "owner.json"
        self.assertEqual(load_owner_emails(f), frozenset())
        f.write_text('{"emails": [" Dono@X.com ", 5, "sem-arroba"]}')
        self.assertEqual(load_owner_emails(f), frozenset({"dono@x.com"}))
        f.write_text("lixo")
        self.assertEqual(load_owner_emails(f), frozenset())


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "t.sqlite3")
        seed(self.path)
        self.app = create_public_app(self.path, per_minute=10000, users_db=str(Path(self.tmp.name) / "u.sqlite3"), secure_cookies=False,
                                     owners=frozenset({"dono@example.com"}))

    def tearDown(self):
        self.tmp.cleanup()

    def signup(self, email):
        api = ApiClientHelper(self.app)
        api.sync_csrf()
        res = api.post("/api/v1/auth/register", json={"email": email, "password": "senha-bem-longa-1", "nickname": next(NICKS), "accepted_terms": True})
        self.assertEqual(res.status_code, 200)
        api.csrf = res.json()["csrf_token"]
        return api, res.json()["user"]

    def test_owner_flag_and_profile_crud(self):
        owner, user = self.signup("Dono@Example.com")
        self.assertTrue(user["is_owner"])
        self.assertTrue(owner.sync_csrf()["user"]["is_owner"])
        res = owner.client.get("/api/v1/me/profile")
        self.assertEqual((res.status_code, res.json()["updated_at"], res.headers["Cache-Control"]), (200, None, "no-store"))
        self.assertEqual(res.json()["profile"], empty_profile())
        res = owner.client.put("/api/v1/me/profile", json={"profile": FULL}, headers={"X-CSRF-Token": owner.csrf})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(owner.client.get("/api/v1/me/profile").json()["profile"]["basics"]["full_name"], "Maria Dev")
        res = owner.client.put("/api/v1/me/profile", json={"profile": {"skills": [{"name": ""}]}}, headers={"X-CSRF-Token": owner.csrf})
        self.assertEqual(res.status_code, 422)
        self.assertIn("skills[0].name", res.json()["detail"])
        self.assertEqual(owner.client.put("/api/v1/me/profile", json={"profile": FULL}).status_code, 403)       # sem CSRF

    def test_spa_route_exists_and_is_private(self):
        res = ApiClientHelper(self.app).client.get("/conta/perfil")
        self.assertEqual(res.status_code, 200)
        self.assertIn("no-store", res.headers["Cache-Control"])

    def test_non_owner_and_anonymous_cannot_see_it(self):
        other, user = self.signup("outro@example.com")
        self.assertFalse(user["is_owner"])
        self.assertEqual(other.client.get("/api/v1/me/profile").status_code, 404)                              # nem revela que existe
        self.assertEqual(other.client.put("/api/v1/me/profile", json={"profile": FULL}, headers={"X-CSRF-Token": other.csrf}).status_code, 404)
        anon = ApiClientHelper(self.app)
        self.assertEqual(anon.client.get("/api/v1/me/profile").status_code, 401)


if __name__ == "__main__":
    unittest.main()
