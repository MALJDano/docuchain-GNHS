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
        # Environment-independent: checks the EFFECTIVE configuration against
        # whatever source supplied it (.env, process env or defaults).
        from config import DEFAULT_CORS_ORIGINS, parse_cors_origins
        self.assertTrue(len(Config.MONGO_URI) > 10)
        self.assertTrue(len(Config.JWT_SECRET_KEY) > 10)
        self.assertIn("headers", Config.JWT_TOKEN_LOCATION)
        self.assertIn("cookies", Config.JWT_TOKEN_LOCATION)
        if not Config.JWT_COOKIE_SECURE:
            self.assertEqual(Config.JWT_COOKIE_SAMESITE, "Lax")
        expected, _ = parse_cors_origins(os.environ.get("CORS_ORIGINS", DEFAULT_CORS_ORIGINS))
        self.assertEqual(Config.CORS_ORIGINS, expected)
        for o in Config.CORS_ORIGINS:
            self.assertRegex(o, r"^https?://[^*?$^\\[\]()/]+$", "exact origins only")

    def test_production_default_cors_origins(self):
        # Production defaults, tested explicitly (not through the local .env)
        from config import DEFAULT_CORS_ORIGINS, parse_cors_origins
        allowed, rejected = parse_cors_origins(DEFAULT_CORS_ORIGINS)
        self.assertEqual(rejected, [])
        self.assertIn("http://localhost:5173", allowed)
        self.assertIn("http://127.0.0.1:5173", allowed)
        self.assertIn("https://docuchain-revamp.vercel.app", allowed)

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
        # H3: the production default lives in apiBaseUrl.js (production builds
        # only); development must name a local backend explicitly.
        axios_dir = Path(__file__).resolve().parent.parent / "frontend" / "src" / "shared" / "lib" / "axios"
        client_js = (axios_dir / "api.client.js").read_text(encoding="utf-8")
        resolver_js = (axios_dir / "apiBaseUrl.js").read_text(encoding="utf-8")
        self.assertIn("https://docuchain-backend-v2.onrender.com", resolver_js)
        self.assertIn("resolveApiBaseUrl(import.meta.env)", client_js)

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
            self.assertNotIn("***REMOVED-CREDENTIAL***", content)
            self.assertNotIn("***REMOVED-CREDENTIAL***", content)
            self.assertNotIn("***REMOVED-CREDENTIAL***", content)


if __name__ == "__main__":
    unittest.main()
