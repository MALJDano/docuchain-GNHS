"""
Phase 0 regression test G: unauthorized API requests.

Covers anonymous and wrong-role access to extraction, model management,
external OCR, account management and academic-record (request) endpoints,
plus error-message leakage. MongoDB is never contacted: the user lookup used
by api.authz is patched, as in test_landing.py.
"""

import io
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from flask_jwt_extended import create_access_token

# Phase 1B: the Model Lab blueprint is only registered when explicitly
# enabled. These tests check its authorization rules, so they enable it.
# If another test module already imported the app without it, re-import.
import importlib  # noqa: E402
import config  # noqa: E402
# Set the flag on the existing Config class (do not reload the config module:
# other test modules hold references to this class and patch it).
config.Config.ENABLE_MODEL_LAB = True
if "app" in sys.modules:
    importlib.reload(sys.modules["app"])
from app import app  # noqa: E402

STAFF = {
    "aaaaaaaaaaaaaaaaaaaaaaaa": {"_id": "a", "role": "Admin", "is_active": True},
    "bbbbbbbbbbbbbbbbbbbbbbbb": {"_id": "b", "role": "Registrar", "is_active": True},
    "cccccccccccccccccccccccc": {"_id": "c", "role": "Teacher", "is_active": True},
    "dddddddddddddddddddddddd": {"_id": "d", "role": "Admin", "is_active": False},
}
REQUESTOR_ID = "eeeeeeeeeeeeeeeeeeeeeeee"  # a requestor: not in the users collection


def fake_find_by_id(user_id):
    return STAFF.get(str(user_id))


class TestUnauthorizedRequests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.patcher = patch("api.auth.repository.find_by_id", side_effect=fake_find_by_id)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()

    def headers(self, identity):
        with app.app_context():
            return {"Authorization": f"Bearer {create_access_token(identity=identity)}"}

    ADMIN = "aaaaaaaaaaaaaaaaaaaaaaaa"
    REGISTRAR = "bbbbbbbbbbbbbbbbbbbbbbbb"
    TEACHER = "cccccccccccccccccccccccc"
    INACTIVE_ADMIN = "dddddddddddddddddddddddd"

    def upload(self):
        return {"image": (io.BytesIO(b"not-really-an-image"), "page.png"), "template": "auto"}

    # --- extraction -------------------------------------------------------
    def test_anonymous_extraction_rejected(self):
        resp = self.client.post("/api/form137/extract", data=self.upload(),
                                content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 401)

    def test_requestor_cannot_extract(self):
        resp = self.client.post("/api/form137/extract", data=self.upload(),
                                content_type="multipart/form-data", headers=self.headers(REQUESTOR_ID))
        self.assertEqual(resp.status_code, 403)

    def test_inactive_staff_cannot_extract(self):
        resp = self.client.post("/api/form137/extract", data=self.upload(),
                                content_type="multipart/form-data",
                                headers=self.headers(self.INACTIVE_ADMIN))
        self.assertEqual(resp.status_code, 403)

    def test_malformed_identity_is_rejected_not_500(self):
        resp = self.client.post("/api/form137/extract", data=self.upload(),
                                content_type="multipart/form-data", headers=self.headers("not-an-id"))
        self.assertEqual(resp.status_code, 403)

    @patch("api.cv.service.extract_form137", return_value={"document_status": "unknown_template"})
    def test_registrar_can_extract(self, mock_extract):
        resp = self.client.post("/api/form137/extract", data=self.upload(),
                                content_type="multipart/form-data", headers=self.headers(self.REGISTRAR))
        self.assertEqual(resp.status_code, 200)
        mock_extract.assert_called_once()

    # --- model management ---------------------------------------------------
    def test_anonymous_model_management_rejected(self):
        for method, url in (("get", "/api/model-lab/status"), ("post", "/api/model-lab/train"),
                            ("post", "/api/model-lab/toggle-production"),
                            ("post", "/api/model-lab/generate-dataset"),
                            ("post", "/api/model-lab/predict")):
            resp = getattr(self.client, method)(url, json={})
            self.assertEqual(resp.status_code, 401, url)

    def test_non_admin_model_management_rejected(self):
        for who in (self.REGISTRAR, self.TEACHER, REQUESTOR_ID):
            for url in ("/api/model-lab/train", "/api/model-lab/toggle-production",
                        "/api/model-lab/generate-dataset"):
                resp = self.client.post(url, json={}, headers=self.headers(who))
                self.assertEqual(resp.status_code, 403, f"{who} {url}")

    def test_admin_cannot_put_unvalidated_models_in_production(self):
        resp = self.client.post("/api/model-lab/toggle-production",
                                json={"use_trained_models_in_production": True},
                                headers=self.headers(self.ADMIN))
        self.assertEqual(resp.status_code, 409)

    def test_training_disabled_by_default_even_for_admin(self):
        with patch.dict(os.environ, {"MODEL_LAB_TRAINING_ENABLED": "false"}):
            for url in ("/api/model-lab/train", "/api/model-lab/generate-dataset"):
                resp = self.client.post(url, json={}, headers=self.headers(self.ADMIN))
                self.assertEqual(resp.status_code, 409, url)

    # --- external transmission ---------------------------------------------
    def test_external_ocr_requires_auth_and_is_disabled_by_default(self):
        data = {"image": (io.BytesIO(b"x"), "page.png")}
        resp = self.client.post("/api/cv-external/", data=data, content_type="multipart/form-data")
        self.assertEqual(resp.status_code, 401)
        with patch.dict(os.environ, {"ALLOW_EXTERNAL_OCR": "false"}):
            data = {"image": (io.BytesIO(b"x"), "page.png")}
            resp = self.client.post("/api/cv-external/", data=data, content_type="multipart/form-data",
                                    headers=self.headers(self.ADMIN))
        self.assertEqual(resp.status_code, 403)
        data = {"image": (io.BytesIO(b"x"), "page.png")}
        resp = self.client.post("/api/cv-external/", data=data, content_type="multipart/form-data",
                                headers=self.headers(self.REGISTRAR))
        self.assertEqual(resp.status_code, 403)

    # --- accounts and academic records ---------------------------------------
    def test_account_management_requires_admin(self):
        body = {"email": "x@example.invalid", "role": "Admin"}
        self.assertEqual(self.client.patch("/api/users/edit", json=body).status_code, 401)
        self.assertEqual(self.client.patch("/api/users/edit", json=body,
                                           headers=self.headers(self.REGISTRAR)).status_code, 403)
        create = {"email": "x@example.invalid", "password": "p", "confirm_password": "p", "role": "Admin"}
        self.assertEqual(self.client.post("/api/users/create", json=create).status_code, 401)
        self.assertEqual(self.client.post("/api/users/create", json=create,
                                          headers=self.headers(self.TEACHER)).status_code, 403)

    def test_anonymous_record_access_rejected(self):
        self.assertEqual(self.client.get("/api/requests").status_code, 401)

    # --- error handling -------------------------------------------------------
    def test_unexpected_errors_do_not_leak_details(self):
        with patch("api.requests.service.get_requests",
                   side_effect=RuntimeError("SYNTHETIC-SENSITIVE-DETAIL")):
            resp = self.client.get("/api/requests", headers=self.headers(self.ADMIN))
        self.assertEqual(resp.status_code, 500)
        self.assertNotIn("SYNTHETIC-SENSITIVE-DETAIL", resp.get_data(as_text=True))

    def test_upload_size_limit_configured(self):
        self.assertTrue(app.config.get("MAX_CONTENT_LENGTH"))


if __name__ == "__main__":
    unittest.main()
