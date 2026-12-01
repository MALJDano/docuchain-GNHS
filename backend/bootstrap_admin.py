"""
One-time, LOCAL-ONLY creation of the first Admin account.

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
    args = ap.parse_args(argv)

    # 1. never in production (checked before any database module is imported)
    if _is_production(env):
        say("REFUSED: production environment detected (RENDER / DOCUCHAIN_ENV=production). "
            "Create Admin accounts through the authorized production procedure.")
        return 2

    # 2. local MongoDB only (import runs the fail-closed guard)
    try:
        import mongodb
    except Exception as e:  # UnsafeMongoTarget or connection-string errors
        say(f"REFUSED: {type(e).__name__}: {e}")
        return 2
    if not mongodb.is_local_mongo_uri(mongodb.MONGO_URI):
        say("REFUSED: MONGO_URI is not a local MongoDB.")
        return 2
    db = mongodb.db
    try:
        db.client.admin.command("ping")
    except Exception as e:
        say(f"REFUSED: local MongoDB is not reachable ({type(e).__name__}).")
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
        "mongo_target": "local",
        "database": db.name,
    })
    say(f"CREATED: Admin {user['email']} (id {user['id']}). Event recorded in security_events.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
