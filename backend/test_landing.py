import unittest
from copy import deepcopy
from unittest.mock import patch

from apiflask import APIFlask
from flask_jwt_extended import JWTManager, create_access_token

from api.landing.routes import bp
from api.landing.service import DEFAULT_CONTENT


class LandingTests(unittest.TestCase):
    def setUp(self):
        self.app = APIFlask(__name__)
        self.app.config.update(TESTING=True, JWT_SECRET_KEY="landing-test-secret-key-long-enough")  # gitleaks:allow (test placeholder, not a credential)
        JWTManager(self.app)
        self.app.register_blueprint(bp)
        self.client = self.app.test_client()
        self.content = deepcopy(DEFAULT_CONTENT)

    def headers(self):
        with self.app.app_context():
            token = create_access_token(identity="0123456789abcdef01234567")
        return {"Authorization": f"Bearer {token}"}

    @patch("api.landing.repository.get_content", return_value=None)
    def test_public_defaults(self, _get):
        response = self.client.get("/api/landing")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, DEFAULT_CONTENT)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_anonymous_cannot_save(self):
        self.assertEqual(self.client.put("/api/landing", json=self.content).status_code, 401)

    @patch("api.landing.repository.save_content")
    @patch("api.landing.service.auth_repository.find_by_id")
    def test_only_active_admin_can_save(self, find_user, save):
        for user in [None, {"role": "Teacher"}, {"role": "Registrar"}, {"role": "Requestor"}, {"role": "Admin", "is_active": False}]:
            with self.subTest(user=user):
                find_user.return_value = user
                response = self.client.put("/api/landing", json=self.content, headers=self.headers())
                self.assertEqual(response.status_code, 403)
        save.assert_not_called()

    @patch("api.landing.repository.db")
    @patch("api.landing.service.auth_repository.find_by_id", return_value={"role": "Admin"})
    def test_save_and_public_read_use_persistent_singleton(self, _find, database):
        self.content["headline"] = "Updated headline"
        response = self.client.put("/api/landing", json=self.content, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        database.site_content.replace_one.assert_called_once_with(
            {"_id": "landing"}, self.content, upsert=True,
        )
        database.site_content.find_one.return_value = self.content
        public = self.client.get("/api/landing")
        self.assertEqual(public.json["headline"], "Updated headline")
        database.site_content.find_one.assert_called_once_with({"_id": "landing"}, {"_id": 0})

    @patch("api.landing.repository.save_content")
    def test_unsafe_links_and_images_are_rejected(self, save):
        for field in ["primary_href", "secondary_href", "logo_url", "hero_image_url"]:
            for value in ["javascript:alert(1)", "//evil.example", "/\\evil.example", "data:text/html,unsafe", "https://[invalid", "/\nevil"]:
                with self.subTest(field=field, value=value):
                    content = {**self.content, field: value}
                    response = self.client.put("/api/landing", json=content, headers=self.headers())
                    self.assertEqual(response.status_code, 422)
        save.assert_not_called()

    def test_missing_and_oversized_content_rejected(self):
        for content in [{}, {**self.content, "headline": "x" * 201}, {**self.content, "sections": []}, {**self.content, "extra": "unexpected"}]:
            self.assertEqual(self.client.put("/api/landing", json=content, headers=self.headers()).status_code, 422)


if __name__ == "__main__":
    unittest.main()