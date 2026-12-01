"""
Phase 1B: production start-up must not load the Model Lab / training stack.

Each check runs `from app import app` in a fresh interpreter (module caches
from other tests would otherwise hide what start-up really imports).
"""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent

PROBE = r"""
import json, os, sys
sys.path.insert(0, os.getcwd())
from app import app
rules = [r.rule for r in app.url_map.iter_rules()]
print(json.dumps({
    "model_lab_routes": any(r.startswith("/api/model-lab") for r in rules),
    "extract_route": "/api/form137/extract" in rules,
    "sklearn": "sklearn" in sys.modules,
    "training": sorted(m for m in sys.modules if m.startswith(("CV.training", "training"))),
    "torch": "torch" in sys.modules,
}))
"""


def _probe(extra_env):
    env = dict(os.environ)
    env.pop("DOCUCHAIN_ENABLE_MODEL_LAB", None)
    env.update(extra_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=str(BACKEND_DIR), env=env,
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr[-2000:]
    return json.loads(out.stdout.strip().splitlines()[-1])


class TestModelLabIsolation(unittest.TestCase):
    def test_default_startup_excludes_model_lab_and_training_stack(self):
        r = _probe({})
        self.assertTrue(r["extract_route"])
        self.assertFalse(r["model_lab_routes"])
        self.assertFalse(r["sklearn"])
        self.assertEqual(r["training"], [])
        self.assertFalse(r["torch"])

    def test_enabled_model_lab_registers_routes_but_imports_lazily(self):
        r = _probe({"DOCUCHAIN_ENABLE_MODEL_LAB": "true"})
        self.assertTrue(r["model_lab_routes"])
        self.assertFalse(r["sklearn"], "training stack must load only on first Model Lab call")
        self.assertEqual(r["training"], [])


if __name__ == "__main__":
    unittest.main()
