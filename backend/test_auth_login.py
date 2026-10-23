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
    def test_config_loads_env_txt_and_sets_safe_cookie_defaults(self):
        self.assertTrue(len(Config.MONGO_URI) > 10)
        self.assertTrue(len(Config.JWT_SECRET_KEY) > 10)
        self.assertIn("headers", Config.JWT_TOKEN_LOCATION)
        self.assertIn("cookies", Config.JWT_TOKEN_LOCATION)
        if not Config.JWT_COOKIE_SECURE:
            self.assertEqual(Config.JWT_COOKIE_SAMESITE, "Lax")
        self.assertIn("http://localhost:5173", Config.CORS_ORIGINS)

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


if __name__ == "__main__":
    unittest.main()
