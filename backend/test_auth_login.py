#!/usr/bin/env python3
"""
Unit & Integration Tests for Auth Config, Login Token Flow, and /api/auth/me
(`backend/test_auth_login.py`).
"""

import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import Config


# Keys whose example values must be placeholders.
_SECRET_KEYS = ("MONGO_URI", "JWT_SECRET_KEY", "GEMINI_API_KEY", "DOCUCHAIN_RECEIPT_KEY",
                "SECRET_KEY", "API_KEY", "PASSWORD", "TOKEN")
_PLACEHOLDER = re.compile(r"(?i)(<[^>]+>|change[-_ ]?this|your[-_]|example|placeholder|xxx|replace[-_]?me|^$)")


def env_example_problems(content: str) -> list:
    """
    Shape check for .env.example files. Returns 'KEY: reason' strings and
    never echoes a value. A secret-bearing key passes only when it is empty
    or visibly a placeholder; a URI passes only when it carries no
    credentials, or placeholder credentials and a placeholder/local host.
    """
    problems = []
    for raw in content.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        value = value.strip("'\"")
        if not any(marker in key.upper() for marker in _SECRET_KEYS):
            continue
        if re.search(r"AIza[0-9A-Za-z_-]{20,}", value):
            problems.append(f"{key}: looks like a Google API key")
            continue
        uri = re.match(r"(?i)^[a-z][a-z0-9+.-]*://(?:([^:@/]*):([^@/]*)@)?([^/?#]*)", value)
        if uri:
            user, password, host = uri.groups()
            if password is not None:
                if not (_PLACEHOLDER.search(user or "") and _PLACEHOLDER.search(password)):
                    problems.append(f"{key}: URI carries non-placeholder credentials")
                elif not (_PLACEHOLDER.search(host) or host.startswith(("localhost", "127.0.0.1"))):
                    problems.append(f"{key}: URI points at a non-placeholder host")
            continue
        if not _PLACEHOLDER.search(value):
            problems.append(f"{key}: value is not an obvious placeholder")
    return problems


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

    def test_frontend_api_client_has_no_production_backend_fallback(self):
        # Staging readiness C (replaces the H3 production default): every build
        # must name its own backend in VITE_API_URL, so a staging or preview
        # build can never fall back to the production backend. Behaviour is
        # covered by frontend/src/shared/lib/axios/apiBaseUrl.test.mjs.
        frontend_dir = Path(__file__).resolve().parent.parent / "frontend"
        axios_dir = frontend_dir / "src" / "shared" / "lib" / "axios"
        client_js = (axios_dir / "api.client.js").read_text(encoding="utf-8")
        resolver_js = (axios_dir / "apiBaseUrl.js").read_text(encoding="utf-8")
        vite_config = (frontend_dir / "vite.config.js").read_text(encoding="utf-8")
        self.assertNotIn("onrender.com", resolver_js)
        self.assertNotIn("PRODUCTION_API_URL", resolver_js)
        self.assertIn("resolveApiBaseUrl(import.meta.env)", client_js)
        self.assertIn("resolveApiBaseUrl", vite_config)          # the build is refused without VITE_API_URL

    def test_env_examples_contain_placeholders_and_no_real_secrets(self):
        # Privacy cleanup (docs/REPOSITORY_PRIVACY_CLEANUP_PLAN.md, C4): this
        # test used to embed the leaked production values to assert they were
        # absent - which published them again. It now checks by SHAPE only:
        # every secret-bearing key must hold an obvious placeholder.
        backend_dir = Path(__file__).resolve().parent
        for path in (backend_dir / ".env.example", backend_dir.parent / ".env.example"):
            content = path.read_text(encoding="utf-8")
            self.assertIn("MONGO_URI=", content)
            self.assertIn("JWT_SECRET_KEY=", content)
            self.assertEqual(env_example_problems(content), [], str(path.name))

    def test_env_example_checker_rejects_realistic_credentials(self):
        # Clearly SYNTHETIC fixtures, assembled at runtime so that secret
        # scanners do not mistake this file for a leak. None of them is, or
        # was ever, a real credential.
        fake_host = "cluster-synthetic." + "q1w2e3" + ".mongodb.net"
        fake_uri = "mongodb+srv://" + "synthetic_user" + ":" + "Synth3tic" + "Pass" + "@" + fake_host + "/db"
        fake_jwt = "synthetic" + "-jwt-" + "a1b2c3d4e5f60718293a4b5c6d7e8f90"
        fake_google = "AI" + "za" + "SyNTHETIC" + "0" * 26
        content = "\n".join([
            "MONGO_URI=" + fake_uri,
            "JWT_SECRET_KEY=" + fake_jwt,
            "GEMINI_API_KEY=" + fake_google,
        ])
        problems = env_example_problems(content)
        self.assertEqual(sorted(p.split(":")[0] for p in problems),
                         ["GEMINI_API_KEY", "JWT_SECRET_KEY", "MONGO_URI"])
        # Problems name the key and the reason, never the value.
        for p in problems:
            self.assertNotIn("Synth3tic", p)
            self.assertNotIn("a1b2c3d4", p)

    def test_env_example_checker_accepts_placeholders(self):
        # Placeholder lines (gitleaks:allow - these are the shapes we WANT).
        content = "\n".join([
            "MONGO_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/docuchain",
            "MONGO_URI_LOCAL=" + "mongodb://localhost:27017/docuchain",
            "JWT_SECRET_KEY=" + "change-this-to-a-secure-random-secret",
            "GEMINI_API_KEY=" + "your-gemini-api-key-here",
            "DOCUCHAIN_RECEIPT_KEY=",
        ])
        self.assertEqual(env_example_problems(content), [])


if __name__ == "__main__":
    unittest.main()
