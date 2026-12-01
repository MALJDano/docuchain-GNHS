"""
CORS policy tests against ACTUAL response behaviour of the real app (both the
flask-cors extension and app.ensure_cors_headers), independent of backend/.env:
each scenario imports `app` in a child process with an explicit CORS_ORIGINS
(process environment takes precedence over .env). No network; no database
access (the requests hit routes that do not touch MongoDB).
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))

PROD_FRONTEND = "https://docuchain-revamp.vercel.app"

_CHILD = r"""
import json, sys
from app import app
c = app.test_client()
out = {"config": app.config["CORS_ORIGINS"], "rejected": app.config.get("CORS_REJECTED_ORIGINS", []), "probes": []}
for method, path, origin in json.loads(sys.argv[1]):
    h = {"Origin": origin} if origin else {}
    if method == "OPTIONS":
        h["Access-Control-Request-Method"] = "POST"
        h["Access-Control-Request-Headers"] = "Authorization, Content-Type"
    r = c.open(path, method=method, headers=h)
    out["probes"].append({"method": method, "path": path, "origin": origin, "status": r.status_code,
                          "acao": r.headers.get("Access-Control-Allow-Origin"),
                          "acac": r.headers.get("Access-Control-Allow-Credentials")})
print("@@JSON@@" + json.dumps(out))
"""


def probe(cors_origins, requests):
    env = dict(os.environ, CORS_ORIGINS=cors_origins, PYTHONDONTWRITEBYTECODE="1")
    env.pop("RENDER", None)
    res = subprocess.run([sys.executable, "-c", _CHILD, json.dumps(requests)], cwd=str(BACKEND),
                         env=env, capture_output=True, text=True, timeout=300)
    line = next((l for l in res.stdout.splitlines() if l.startswith("@@JSON@@")), None)
    if line is None:
        raise AssertionError(f"child failed: {res.stderr[-2000:]}")
    return json.loads(line[len("@@JSON@@"):])


# paths: an API GET, the records API (preflight + unauthenticated 401), and an error (404)
PATHS = [("GET", "/api"), ("OPTIONS", "/api/form137/records"), ("POST", "/api/form137/records"),
         ("GET", "/api/does-not-exist")]


class TestCorsAllowlistBehaviour(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        origins = [PROD_FRONTEND, "http://localhost:5173", "http://127.0.0.1:5173",
                   "https://evil.vercel.app", "https://docuchain-revamp-git-feature-x.vercel.app",
                   "https://docuchain-revamp.vercel.app.evil.example", "https://evil.example",
                   "http://localhost:5174", "null", "HTTPS://DOCUCHAIN-REVAMP.VERCEL.APP", None]
        cls.res = probe(f"{PROD_FRONTEND},http://localhost:5173,http://127.0.0.1:5173",
                        [[m, p, o] for o in origins for m, p in PATHS])
        cls.by = {}
        for pr in cls.res["probes"]:
            cls.by.setdefault(pr["origin"], []).append(pr)

    def assert_allowed(self, origin):
        for pr in self.by[origin]:
            self.assertEqual(pr["acao"].lower() if pr["acao"] else None, origin.lower(), pr)
            self.assertEqual(pr["acac"], "true", pr)

    def assert_denied(self, origin):
        for pr in self.by[origin]:
            self.assertIsNone(pr["acao"], pr)
            self.assertIsNone(pr["acac"], pr)

    def test_trusted_production_vercel_origin_allowed_with_credentials_incl_errors(self):
        self.assert_allowed(PROD_FRONTEND)
        statuses = {pr["path"]: pr["status"] for pr in self.by[PROD_FRONTEND] if pr["method"] != "OPTIONS"}
        self.assertEqual(statuses["/api/does-not-exist"], 404)   # headers present on error responses too

    def test_local_development_origins_allowed(self):
        self.assert_allowed("http://localhost:5173")
        self.assert_allowed("http://127.0.0.1:5173")

    def test_untrusted_vercel_origins_denied(self):
        self.assert_denied("https://evil.vercel.app")
        self.assert_denied("https://docuchain-revamp-git-feature-x.vercel.app")   # preview deploys: not listed

    def test_lookalike_arbitrary_and_null_origins_denied(self):
        for o in ("https://docuchain-revamp.vercel.app.evil.example", "https://evil.example",
                  "http://localhost:5174", "null"):
            self.assert_denied(o)

    def test_origin_case_is_not_a_bypass_or_breakage(self):
        # Origins are case-insensitive; an upper-case variant is the same origin, nothing more.
        self.assert_allowed("HTTPS://DOCUCHAIN-REVAMP.VERCEL.APP")

    def test_no_origin_no_cors_headers(self):
        self.assert_denied(None)


class TestCorsConfigValidation(unittest.TestCase):
    def test_wildcard_and_pattern_entries_never_open_access(self):
        res = probe("*,https://*.vercel.app,^https://.*$,https://ok.example.org/,https://ok.example.org/path",
                    [["GET", "/api", "https://evil.example"], ["OPTIONS", "/api/form137/records", "https://evil.vercel.app"],
                     ["GET", "/api", "https://ok.example.org"]])
        self.assertEqual(res["config"], ["https://ok.example.org"])
        self.assertEqual(set(res["rejected"]), {"*", "https://*.vercel.app", "^https://.*$", "https://ok.example.org/path"})
        p = {(x["method"], x["origin"]): x for x in res["probes"]}
        self.assertIsNone(p[("GET", "https://evil.example")]["acao"])
        self.assertIsNone(p[("OPTIONS", "https://evil.vercel.app")]["acao"])
        self.assertEqual(p[("GET", "https://ok.example.org")]["acao"], "https://ok.example.org")

    def test_parse_cors_origins_unit(self):
        from config import parse_cors_origins
        ok, bad = parse_cors_origins(" HTTP://LOCALHOST:5173/ , https://a.example.org,https://a.example.org, ftp://x.org, https://x.org:99999999")
        self.assertEqual(ok, ["http://localhost:5173", "https://a.example.org"])
        self.assertEqual(bad, ["ftp://x.org", "https://x.org:99999999"])


class TestProductionDefaults(unittest.TestCase):
    def test_default_allowlist_is_exact_and_contains_the_production_frontend(self):
        from config import DEFAULT_CORS_ORIGINS, parse_cors_origins
        ok, bad = parse_cors_origins(DEFAULT_CORS_ORIGINS)
        self.assertEqual(bad, [])
        self.assertEqual(ok, ["http://localhost:5173", "http://127.0.0.1:5173", PROD_FRONTEND])

    def test_no_suffix_or_pattern_rule_remains_in_app(self):
        src = (BACKEND / "app.py").read_text(encoding="utf-8")
        self.assertNotIn("endswith(", src)
        self.assertNotIn(".vercel.app", src)


if __name__ == "__main__":
    unittest.main()
