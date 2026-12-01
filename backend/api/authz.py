"""
Role-based authorization for staff endpoints (Phase 0).

Follows the existing application pattern (see api/landing/service.py): the JWT
identity is a user id, and the role is read from the `users` collection at
request time, so deactivating a user or changing a role takes effect
immediately. Requestor tokens (identities from the `requestors` collection)
never satisfy a staff role.

Role sets:
    ADMIN_ROLES       model management, account management
    EXTRACTION_ROLES  document extraction (staff who can open /admin/*;
                      mirrors frontend ProtectedRoute: Admin/Teacher/Registrar)

Whether Teachers should keep extraction access is an institutional decision;
it is configurable with DOCUCHAIN_EXTRACTION_ROLES (comma-separated).
"""

import os
from functools import wraps

from apiflask import HTTPError
from flask import g
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request

ADMIN_ROLES = frozenset({"Admin"})
EXTRACTION_ROLES = frozenset(
    r.strip() for r in os.getenv("DOCUCHAIN_EXTRACTION_ROLES", "Admin,Registrar,Teacher").split(",")
    if r.strip()
)


def _load_staff_user(user_id):
    """The staff user for a JWT identity, or None (invalid id, requestor, unknown)."""
    from api.auth import repository as auth_repository
    try:
        return auth_repository.find_by_id(user_id)
    except Exception:
        # Non-ObjectId identities (malformed tokens) are simply not staff.
        return None


def roles_required(*allowed_roles):
    """
    Require a valid JWT whose identity is an ACTIVE staff user holding one of
    `allowed_roles`. 401 without a valid token, 403 otherwise. Error messages
    never echo user data.
    """
    allowed = frozenset(r for group in allowed_roles
                        for r in (group if isinstance(group, (set, frozenset, list, tuple)) else [group]))

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            user = _load_staff_user(get_jwt_identity())
            if not user or not user.get("is_active", True):
                raise HTTPError(403, message="You do not have permission to perform this action.")
            if user.get("role") not in allowed:
                raise HTTPError(403, message="You do not have permission to perform this action.")
            g.current_staff_role = user.get("role")
            return fn(*args, **kwargs)
        return wrapper
    return decorator
