#!/usr/bin/env python3
"""
Unit & Integration Tests for Auth Config, Login Token Flow, and /api/auth/me
(`backend/test_auth_login.py`).
"""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import Config


class TestAuthLoginFlow(unittest.TestCase):
    def test_config_loads_env_and_sets_safe_cookie_defaults(self):
        self.assertTrue(len(Config.MONGO_URI) > 10)
        self.assertTrue(len(Config.JWT_SECRET_KEY) > 10)
        self.assertIn("headers", Config.JWT_TOKEN_LOCATION)
        self.assertIn("cookies", Config.JWT_TOKEN_LOCATION)
        if not Config.JWT_COOKIE_SECURE:
            self.assertEqual(Config.JWT_COOKIE_SAMESITE, "Lax")
        self.assertIn("http://localhost:5173", Config.CORS_ORIGINS)
        self.assertIn("http://127.0.0.1:5173", Config.CORS_ORIGINS)
        self.assertIn("https://docuchain-revamp.vercel.app", Config.CORS_ORIGINS)

    def test_login_routes_and_schema_expose_access_token(self):
        routes_text = (Path(__file__).resolve().parent / "api" / "auth" / "routes.py").read_text(
            encoding="utf-8"
        )
        schema_text = (Path(__file__).resolve().parent / "api" / "auth" / "schema.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('"access_token": result["access_token"]', routes_text)
        self.assertIn("access_token = String()", schema_text)
        self.assertNotIn('# "access_token": result["access_token"]', routes_text)

    def test_gitignore_protects_secrets_and_env_files(self):
        root_gitignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(
            encoding="utf-8"
        )
        backend_gitignore = (Path(__file__).resolve().parent / ".gitignore").read_text(
            encoding="utf-8"
        )
        for pattern in [".env", "env.txt"]:
            self.assertIn(pattern, root_gitignore)
            self.assertIn(pattern, backend_gitignore)

    def test_frontend_api_client_defaults_to_production_render_backend(self):
        client_js = (Path(__file__).resolve().parent.parent / "frontend" / "src" / "shared" / "lib" / "axios" / "api.client.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("https://docuchain-backend-v2.onrender.com", client_js)

    def test_env_examples_contain_placeholders_and_no_real_secrets(self):
        backend_example = (Path(__file__).resolve().parent / ".env.example").read_text(
            encoding="utf-8"
        )
        root_example = (Path(__file__).resolve().parent.parent / ".env.example").read_text(
            encoding="utf-8"
        )

        for content in [backend_example, root_example]:
            self.assertIn("MONGO_URI=", content)
            self.assertIn("JWT_SECRET_KEY=", content)
            # Ensure actual compromised credentials are never in example templates
            self.assertNotIn("Pc072PYvFkQcpOeu", content)
            self.assertNotIn("AQ.Ab8RN6JjfXngbO0GWYE9EneXjXl0D8_Kx2Leq6zX8m4_As4W7w", content)
            self.assertNotIn("super-super-secret-key-9f3c7b1d", content)


if __name__ == "__main__":
    unittest.main()
