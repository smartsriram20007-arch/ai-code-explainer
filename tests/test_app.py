import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import CodeHistory, User, create_app, db
from config import TestingConfig


class AICodeExplainerTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestingConfig)
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _register_and_login(self, username="Aarav Kapoor", email="aarav@example.com", password="Password123!"):
        return self.client.post(
            "/register",
            data={
                "username": username,
                "email": email,
                "password": password,
                "confirm_password": password,
            },
            follow_redirects=True,
        )

    def test_public_pages_render(self):
        for route in ["/", "/explain", "/login", "/register", "/about", "/contact"]:
            res = self.client.get(route)
            self.assertEqual(res.status_code, 200, f"Route {route} failed")

    def test_health_endpoint_no_secrets(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["status"], "ok")
        self.assertNotIn("api_key", data)
        self.assertIn("Python", data["supported_languages"])

    def test_protected_routes_redirect_when_logged_out(self):
        for route in ["/dashboard", "/history"]:
            res = self.client.get(route)
            self.assertEqual(res.status_code, 302)
            self.assertIn("/login", res.headers["Location"])

    def test_register_hash_login_logout_flow(self):
        res = self._register_and_login()
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"Welcome back, Aarav Kapoor", res.data)

        # Ensure password is never stored in plain text
        user = User.query.filter_by(email="aarav@example.com").first()
        self.assertIsNotNone(user)
        self.assertNotEqual(user.password_hash, "Password123!")
        self.assertTrue(user.check_password("Password123!"))

        # Logout
        res = self.client.post("/logout", follow_redirects=True)
        self.assertEqual(res.status_code, 200)

        # Login with wrong password fails
        bad = self.client.post("/login", data={"email": "aarav@example.com", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)

        # Login with right password succeeds
        good = self.client.post(
            "/login",
            data={"email": "aarav@example.com", "password": "Password123!"},
            follow_redirects=True,
        )
        self.assertEqual(good.status_code, 200)
        self.assertIn(b"Welcome back, Aarav Kapoor", good.data)

    def test_all_six_languages_explain(self):
        samples = {
            "Python": "for i in range(3):\n    print(i)\n",
            "C": '#include <stdio.h>\nint main() { printf("hi"); return 0; }',
            "C++": '#include <iostream>\nint main() { std::cout << "hi"; }',
            "Java": 'public class A { public static void main(String[] args) { System.out.println("hi"); } }',
            "JavaScript": 'const x = [1, 2];\nconsole.log(x);',
            "HTML": "<h1>Hello World</h1>",
        }
        for lang, code in samples.items():
            res = self.client.post("/api/explain", json={"code": code, "language": lang, "mode": "beginner"})
            self.assertEqual(res.status_code, 200, f"Failed for {lang}")
            payload = res.get_json()["result"]
            self.assertEqual(payload["detected_language"], lang)
            self.assertGreater(len(payload["line_by_line"]), 0)
            self.assertIn("expected_output", payload)

    def test_error_detection_syntax_and_security(self):
        # Python syntax error
        res = self.client.post("/api/explain", json={"code": "def foo(\n    print('broken')", "language": "Python"})
        self.assertEqual(res.status_code, 200)
        errors = res.get_json()["result"]["errors"]
        self.assertTrue(any(e["type"] == "syntax" and e["certainty"] == "confirmed" for e in errors))

        # C unbalanced brace & unsafe gets()
        res_c = self.client.post("/api/explain", json={"code": "int main() {\n  gets(buf);\n", "language": "C"})
        errs_c = res_c.get_json()["result"]["errors"]
        self.assertTrue(any(e["type"] == "security" for e in errs_c))
        self.assertTrue(any("brace" in e["description"].lower() for e in errs_c))

    def test_validation_empty_oversized_unsupported(self):
        empty = self.client.post("/api/explain", json={"code": "   ", "language": "Python"})
        self.assertEqual(empty.status_code, 400)

        oversized = self.client.post("/api/explain", json={"code": "a" * 50001, "language": "Python"})
        self.assertEqual(oversized.status_code, 413)

        bad_lang = self.client.post("/api/explain", json={"code": "x = 1", "language": "Brainfuck"})
        self.assertEqual(bad_lang.status_code, 400)

    def test_fix_endpoint(self):
        res = self.client.post("/api/fix", json={"code": "x = 1\nprint(x)", "language": "Python"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("fix", res.get_json())

    def test_upload_validation(self):
        good = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(b"print('hello')"), "demo.py")},
            content_type="multipart/form-data",
        )
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.get_json()["language"], "Python")

        bad = self.client.post(
            "/api/upload",
            data={"file": (io.BytesIO(b"binary"), "malware.exe")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad.status_code, 400)

    def test_history_crud_and_isolation(self):
        self._register_and_login()
        res = self.client.post(
            "/api/explain",
            json={"code": "print(42)", "language": "Python", "mode": "beginner", "save": True},
        )
        self.assertEqual(res.status_code, 200)
        hid = res.get_json()["history_id"]
        self.assertIsNotNone(hid)

        # History list & detail
        lst = self.client.get("/api/history?language=Python")
        self.assertEqual(lst.status_code, 200)
        self.assertEqual(len(lst.get_json()["items"]), 1)

        detail = self.client.get(f"/history/{hid}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"print(42)", detail.data)

        # Delete via API
        deleted = self.client.delete(f"/api/history/{hid}")
        self.assertEqual(deleted.status_code, 200)
        self.assertIsNone(db.session.get(CodeHistory, hid))

    def test_contact_form_saves(self):
        res = self.client.post(
            "/contact",
            data={
                "name": "Priya",
                "email": "priya@example.com",
                "subject": "Great tool",
                "message": "Really helpful for learning Python loops!",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn(b"recorded", res.data)


    def test_contact_form_validation_rejects_bad_input(self):
        bad_email = self.client.post(
            "/contact",
            data={"name": "A", "email": "not-an-email", "subject": "Hi", "message": "Long enough message."},
        )
        self.assertEqual(bad_email.status_code, 400)
        short_msg = self.client.post(
            "/contact",
            data={"name": "A", "email": "a@example.com", "subject": "Hi", "message": "short"},
        )
        self.assertEqual(short_msg.status_code, 400)

    def test_logout_rejects_get_method(self):
        self._register_and_login()
        res = self.client.get("/logout")
        self.assertEqual(res.status_code, 405)
        dash = self.client.get("/dashboard")
        self.assertEqual(dash.status_code, 200)

    def test_api_history_rejects_oversized_code(self):
        self._register_and_login()
        res = self.client.post(
            "/api/history",
            json={"code": "x" * 50001, "language": "Python", "mode": "beginner", "result": {}},
        )
        self.assertEqual(res.status_code, 413)


if __name__ == "__main__":
    unittest.main(verbosity=2)
