"""
Hosted-deployment secret checks (staging readiness, item B).

On a hosted deployment (production or staging, see mongodb.deployment_environment)
the app refuses to start when a secret is missing or unsafe, instead of falling
back to a publicly known development value. Messages name the setting and the
problem, never a value.

  production  JWT_SECRET_KEY must be set, not the development default, and at
              least 32 characters (otherwise anyone could forge an Admin token).
  staging     the same, plus DOCUCHAIN_RECEIPT_KEY (>= 32 characters, different
              from JWT_SECRET_KEY) and cookie CSRF protection left on.

Development and tests are not affected.
"""

import os

MIN_SECRET_LENGTH = 32
DEV_DEFAULT_JWT_SECRET = "dev-secret-key-change-in-production-min-32-chars"


class UnsafeConfiguration(RuntimeError):
    """Raised at startup when a hosted deployment is missing a safe secret."""


def _environment(env):
    from mongodb import deployment_environment
    return deployment_environment(env)


def secret_problems(env=None):
    """List of problems (setting names only) for the current deployment environment."""
    env = os.environ if env is None else env
    kind = _environment(env)
    if kind == "development":
        return []

    problems = []
    signing_key = env.get("JWT_SECRET_KEY", "")
    if not signing_key:
        problems.append("JWT_SECRET_KEY is not set")
    elif signing_key == DEV_DEFAULT_JWT_SECRET:
        problems.append("JWT_SECRET_KEY is the development default")
    elif len(signing_key) < MIN_SECRET_LENGTH:
        problems.append(f"JWT_SECRET_KEY is shorter than {MIN_SECRET_LENGTH} characters")

    if kind == "staging":
        receipt_key = env.get("DOCUCHAIN_RECEIPT_KEY", "")
        if not receipt_key:
            problems.append("DOCUCHAIN_RECEIPT_KEY is not set")
        elif len(receipt_key) < MIN_SECRET_LENGTH:
            problems.append(f"DOCUCHAIN_RECEIPT_KEY is shorter than {MIN_SECRET_LENGTH} characters")
        elif receipt_key == signing_key:
            problems.append("DOCUCHAIN_RECEIPT_KEY must differ from JWT_SECRET_KEY")
        if env.get("JWT_COOKIE_CSRF_PROTECT", "true").strip().lower() != "true":
            problems.append("JWT_COOKIE_CSRF_PROTECT must stay true")
    return problems


def check_hosted_secrets(env=None):
    problems = secret_problems(env)
    if problems:
        raise UnsafeConfiguration("Refusing to start: " + "; ".join(problems) + ".")
