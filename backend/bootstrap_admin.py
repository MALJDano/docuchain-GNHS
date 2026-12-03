"""
One-time creation of the first Admin account: on a LOCAL development
database, or (with --staging) on a dedicated STAGING database. Never production.

    cd backend
    .venv-prod/Scripts/python bootstrap_admin.py --email admin@school.test            # prompts twice (hidden)
    <password source> | .venv-prod/Scripts/python bootstrap_admin.py --email ... --password-stdin

Safety rules (all fail closed):
  * refuses to run in production (RENDER set or DOCUCHAIN_ENV=production);
  * refuses unless every MongoDB host is local (mongodb.check_mongo_target) and
    the server answers;
  * refuses if ANY Admin already exists (later accounts are created by an
    Admin through /api/users/create);
  * password only from a hidden prompt or stdin - never a command-line
    argument, never a default; minimum length 12; never printed;
  * account created with the application's own logic
    (api.users.service.create_user: hashing, fields, duplicate check);
  * the action is recorded in the append-only `security_events` collection.
There is deliberately no HTTP endpoint for this.

Staging mode (--staging), run from an operator's machine; all fail closed:
  * DOCUCHAIN_ENV must be exactly "staging" (RENDER / production refused);
  * DOCUCHAIN_DB_NAME must be set, must not be the production name
    (mongodb.database_name) and must contain "staging";
  * --confirm-database must repeat that name exactly;
  * the URI must use TLS (mongodb+srv:// or tls=true / ssl=true);
  * the credentials must NOT be able to see the production database
    (docuchaindb-v2): a staging user is limited to the staging database;
  * the database must be empty or already carry the staging marker
    (deployment_marker {_id: "environment", value: "staging"}), so a copy of
    another database under a new name is refused;
  * the URI and host are never printed or recorded.

Exit codes: 0 created, 2 refused (environment / database), 3 refused (Admin exists),
4 invalid input.
"""

import argparse
import getpass
import os
import re
import socket
import sys
from datetime import datetime, timezone

MIN_PASSWORD_LEN = 12
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _is_production(env):
    return bool(env.get("RENDER")) or env.get("DOCUCHAIN_ENV", "").strip().lower() == "production"


PRODUCTION_DB_NAME = "docuchaindb-v2"
_MARKER = {"_id": "environment", "value": "staging"}


def _staging_settings_problem(env, confirm):
    """Checks needing no database. None when the settings are acceptable."""
    if env.get("DOCUCHAIN_ENV", "").strip().lower() != "staging":
        return "--staging requires DOCUCHAIN_ENV=staging."
    name = env.get("DOCUCHAIN_DB_NAME", "").strip()
    if not name:
        return "--staging requires DOCUCHAIN_DB_NAME."
    if name.lower() == PRODUCTION_DB_NAME:
        return "DOCUCHAIN_DB_NAME is the production database name."
    if "staging" not in name.lower():
        return "the staging database name must contain 'staging'."
    if confirm != name:
        return "--confirm-database does not match DOCUCHAIN_DB_NAME."
    return None


def _uses_tls(uri):
    u = (uri or "").strip().lower()
    return u.startswith("mongodb+srv://") or "tls=true" in u or "ssl=true" in u


def _staging_database_problem(db, env):
    """Checks against the connected server. None when it is a dedicated staging database."""
    if db.name != env.get("DOCUCHAIN_DB_NAME", "").strip():
        return "the connected database is not DOCUCHAIN_DB_NAME."
    try:
        visible = db.client.list_database_names()
    except Exception as e:
        return f"could not check which databases these credentials can see ({type(e).__name__})."
    if PRODUCTION_DB_NAME in visible:
        return ("these credentials can see the production database; use a dedicated staging "
                "cluster and a database user limited to the staging database.")
    marker = db.deployment_marker.find_one({"_id": "environment"})
    if marker is not None and marker.get("value") != "staging":
        return "the database is marked as a non-staging environment."
    if marker is None:
        used = [c for c in db.list_collection_names() if db[c].estimated_document_count()]
        if used:
            return "the database is not empty and has no staging marker (refusing an unknown database)."
    return None


def _read_password(use_stdin, stdin):
    if use_stdin:
        line = stdin.readline()
        return line.rstrip("\r\n") if line else ""
    first = getpass.getpass("New Admin password (hidden): ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise ValueError("passwords do not match")
    return first


def _password_problem(password, email):
    if len(password) < MIN_PASSWORD_LEN:
        return f"password must be at least {MIN_PASSWORD_LEN} characters"
    if len(set(password)) < 4:
        return "password is too repetitive"
    if password.strip().lower() == (email or "").lower():
        return "password must not equal the email address"
    return None


def main(argv=None, stdin=None, env=None, out=None):
    env = os.environ if env is None else env
    stdin = sys.stdin if stdin is None else stdin
    out = sys.stdout if out is None else out
    say = lambda msg: print(msg, file=out)

    ap = argparse.ArgumentParser(description="Create the first Admin (local development only).")
    ap.add_argument("--email", required=True)
    ap.add_argument("--password-stdin", action="store_true",
                    help="read the password from the first line of stdin instead of a hidden prompt")
    ap.add_argument("--staging", action="store_true",
                    help="target the dedicated staging database (see the module docstring)")
    ap.add_argument("--confirm-database", default="",
                    help="with --staging: repeat DOCUCHAIN_DB_NAME exactly")
    args = ap.parse_args(argv)

    # 1. never in production (checked before any database module is imported)
    if _is_production(env):
        say("REFUSED: production environment detected (RENDER / DOCUCHAIN_ENV=production). "
            "Create Admin accounts through the authorized production procedure.")
        return 2

    if args.staging:
        problem = _staging_settings_problem(env, args.confirm_database)
        if problem:
            say(f"REFUSED: {problem}")
            return 2
    elif env.get("DOCUCHAIN_ENV", "").strip().lower() == "staging":
        say("REFUSED: DOCUCHAIN_ENV=staging requires --staging.")
        return 2

    # 2. local MongoDB only, or the dedicated staging database (import runs the fail-closed guard)
    try:
        import mongodb
    except Exception as e:  # UnsafeMongoTarget or connection-string errors
        say(f"REFUSED: {type(e).__name__}: {e}")
        return 2
    if args.staging:
        if not _uses_tls(mongodb.MONGO_URI) and not mongodb.is_local_mongo_uri(mongodb.MONGO_URI):
            say("REFUSED: a remote staging MONGO_URI must use TLS (mongodb+srv:// or tls=true).")
            return 2
    elif not mongodb.is_local_mongo_uri(mongodb.MONGO_URI):
        say("REFUSED: MONGO_URI is not a local MongoDB.")
        return 2
    db = mongodb.db
    try:
        db.client.admin.command("ping")
    except Exception as e:
        say(f"REFUSED: MongoDB is not reachable ({type(e).__name__}).")
        return 2
    if args.staging:
        problem = _staging_database_problem(db, env)
        if problem:
            say(f"REFUSED: {problem}")
            return 2

    # 3. one-time: refuse when any Admin exists
    if db.users.count_documents({"role": "Admin"}, limit=1):
        say("REFUSED: an Admin account already exists. Use that account to create further users.")
        return 3

    email = args.email.strip().lower()
    if not _EMAIL_RE.match(email):
        say("INVALID: email address")
        return 4
    try:
        password = _read_password(args.password_stdin, stdin)
    except (ValueError, EOFError) as e:
        say(f"INVALID: {e}")
        return 4
    problem = _password_problem(password, email)
    if problem:
        say(f"INVALID: {problem}")
        return 4

    # 4. the application's own account-creation logic
    from api.users import service
    try:
        user = service.create_user(email, password, password, "Admin")
    except Exception as e:  # e.g. apiflask HTTPError 409 duplicate email
        say(f"REFUSED: account not created ({getattr(e, 'message', None) or type(e).__name__}).")
        return 3
    finally:
        password = None

    # 5. audit (append-only; no secret material)
    db.security_events.insert_one({
        "type": "admin_bootstrapped",
        "at": datetime.now(timezone.utc),
        "user_id": user["id"],
        "email": user["email"],
        "role": "Admin",
        "method": "local CLI bootstrap_admin.py",
        "os_user": getpass.getuser(),
        "host": socket.gethostname(),
        "mongo_target": "staging" if args.staging else "local",
        "database": db.name,
    })
    if args.staging:
        db.deployment_marker.update_one({"_id": "environment"},
                                        {"$setOnInsert": {"value": "staging", "at": datetime.now(timezone.utc)}},
                                        upsert=True)
    say(f"CREATED: Admin {user['email']} (id {user['id']}). Event recorded in security_events.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
