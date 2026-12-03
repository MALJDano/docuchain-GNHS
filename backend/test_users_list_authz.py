#!/usr/bin/env python3
"""
Regression tests: GET /api/users is Admin-only (local smoke test 2026-12-03,
issue 1). Before the fix any authenticated staff user (e.g. a Registrar)
could list every account's email, role and status.

No database: the staff lookup and the users repository are patched, as in
test_phase0_security.py. Synthetic identities only.
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from flask_jwt_extended import create_access_token  # noqa: E402

from app import app  # noqa: E402

ADMIN, REGISTRAR, TEACHER, INACTIVE_ADMIN = ("a" * 24, "b" * 24, "c" * 24, "d" * 24)
REQUESTOR = "e" * 24
STAFF = {
    ADMIN: {"_id": ADMIN, "email": "admin@docuchain.test", "role": "Admin", "is_active": True},
    REGISTRAR: {"_id": REGISTRAR, "email": "registrar@docuchain.test", "role": "Registrar", "is_active": True},
    TEACHER: {"_id": TEACHER, "email": "teacher@docuchain.test", "role": "Teacher", "is_active": True},
    INACTIVE_ADMIN: {"_id": INACTIVE_ADMIN, "email": "old@docuchain.test", "role": "Admin", "is_active": False},
}
LISTING = [{"_id": ADMIN, "email": "admin@docuchain.test", "role": "Admin", "is_active": True}]


class TestUsersListIsAdminOnly(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.patches = [
            patch("api.auth.repository.find_by_id", side_effect=lambda uid: STAFF.get(str(uid))),
            patch("api.users.service.get_by_id", side_effect=lambda uid: STAFF.get(str(uid))),
            patch("api.users.repository.get_all", return_value=LISTING),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def get(self, who=None):
        headers = {}
        if who:
            with app.app_context():
                headers["Authorization"] = f"Bearer {create_access_token(identity=who)}"
        return self.client.get("/api/users", headers=headers)

    def test_unauthenticated_is_401(self):
        self.assertEqual(self.get().status_code, 401)

    def test_registrar_is_403(self):
        r = self.get(REGISTRAR)
        self.assertEqual(r.status_code, 403)
        self.assertNotIn("admin@docuchain.test", r.get_data(as_text=True))

    def test_teacher_is_403(self):
        self.assertEqual(self.get(TEACHER).status_code, 403)

    def test_requestor_identity_is_403(self):
        # Requestor ids are not in the users collection: never staff.
        self.assertEqual(self.get(REQUESTOR).status_code, 403)

    def test_inactive_admin_is_403(self):
        self.assertEqual(self.get(INACTIVE_ADMIN).status_code, 403)

    def test_admin_still_lists_users_without_password_fields(self):
        r = self.get(ADMIN)
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual([u["email"] for u in body], ["admin@docuchain.test"])
        self.assertTrue(all("password" not in u for u in body))

    def test_route_uses_the_shared_admin_role_pattern(self):
        # Same guard as /api/users/create and /api/users/edit.
        from api.authz import ADMIN_ROLES
        self.assertEqual(ADMIN_ROLES, frozenset({"Admin"}))


if __name__ == "__main__":
    unittest.main()
