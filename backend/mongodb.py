from pathlib import Path
from pymongo import MongoClient
import os
import re

from config import _load_env_file, _BACKEND_DIR

_load_env_file(_BACKEND_DIR / ".env")
_load_env_file(_BACKEND_DIR / "env.txt")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/docuchain")

# Database name: "docuchaindb-v2" (the production database) unless
# DOCUCHAIN_DB_NAME is set. The name in the URI is ignored. Outside production
# and staging, startup is refused unless every MongoDB host is local (fork /
# development isolation, fail closed). Staging (DOCUCHAIN_ENV=staging) may use a
# remote cluster, but only with an explicit DOCUCHAIN_DB_NAME that is NOT the
# production database name; it must also use its own cluster and database user
# (an operational rule this code cannot check).
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PRODUCTION_DB_NAME = "docuchaindb-v2"
_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,63}$")
DEFAULT_TIMEOUT_MS = 5000


class UnsafeMongoTarget(RuntimeError):
    """Raised at import when a non-production process points at a remote MongoDB."""


def deployment_environment(env=None) -> str:
    """"staging" (DOCUCHAIN_ENV=staging), "production" (RENDER or
    DOCUCHAIN_ENV=production) or "development". Staging wins over RENDER, because
    a staging service on Render also has RENDER set."""
    env = os.environ if env is None else env
    declared = env.get("DOCUCHAIN_ENV", "").strip().lower()
    if declared == "staging":
        return "staging"
    if declared == "production" or env.get("RENDER"):
        return "production"
    return "development"


def is_production_environment(env=None) -> bool:
    return deployment_environment(env) == "production"


def database_name(env=None) -> str:
    """The database to open. Staging must name its own, non-production database."""
    env = os.environ if env is None else env
    name = env.get("DOCUCHAIN_DB_NAME", "").strip()
    if name and not _DB_NAME_RE.match(name):
        raise UnsafeMongoTarget("Refusing to start: DOCUCHAIN_DB_NAME is not a valid database name.")
    if deployment_environment(env) == "staging":
        if not name:
            raise UnsafeMongoTarget(
                "Refusing to start: staging requires DOCUCHAIN_DB_NAME (a dedicated staging database).")
        if name.lower() == PRODUCTION_DB_NAME.lower():
            raise UnsafeMongoTarget(
                "Refusing to start: staging may not open the production database name.")
    return name or PRODUCTION_DB_NAME


def client_timeout_ms(env=None) -> int:
    """Server selection / connect timeout, so an unreachable MongoDB fails in
    seconds instead of pymongo's 30 s default."""
    env = os.environ if env is None else env
    try:
        value = int(env.get("DOCUCHAIN_MONGO_TIMEOUT_MS", DEFAULT_TIMEOUT_MS))
    except ValueError:
        value = DEFAULT_TIMEOUT_MS
    return max(500, min(value, 30000))


def mongo_hosts(uri: str):
    """Hosts of a mongodb:// URI (no DNS lookups). mongodb+srv is reported as remote."""
    m = re.match(r"^(mongodb(?:\+srv)?)://(?:[^@/]*@)?([^/?#]+)", (uri or "").strip())
    if not m:
        return None, []
    hosts = []
    for part in m.group(2).split(","):
        part = part.strip()
        if part.startswith("["):                      # [::1]:27017
            host = part[1:part.index("]")] if "]" in part else part
        else:
            host = part.rsplit(":", 1)[0] if part.count(":") == 1 else part
        hosts.append(host.lower())
    return m.group(1), hosts


def is_local_mongo_uri(uri: str) -> bool:
    scheme, hosts = mongo_hosts(uri)
    return scheme == "mongodb" and bool(hosts) and all(h in _LOCAL_HOSTS for h in hosts)


def check_mongo_target(uri: str, env=None) -> None:
    """Fail closed: development may only use a local MongoDB; staging needs a
    dedicated, non-production database name. Never echoes the URI."""
    kind_of_env = deployment_environment(env)
    if kind_of_env == "production":
        return
    if kind_of_env == "staging":
        database_name(env)          # raises unless a dedicated staging database is named
        return
    if not is_local_mongo_uri(uri):
        scheme, hosts = mongo_hosts(uri)
        kind = "unparseable URI" if scheme is None else (
            "SRV (cluster) URI" if scheme == "mongodb+srv" else "non-local host")
        raise UnsafeMongoTarget(
            f"Refusing to start: MONGO_URI points to a {kind} outside production. "
            "Development and test runs may only use a local MongoDB (localhost / 127.0.0.1 / ::1). "
            "Production sets RENDER or DOCUCHAIN_ENV=production; staging sets "
            "DOCUCHAIN_ENV=staging and a dedicated DOCUCHAIN_DB_NAME.")


check_mongo_target(MONGO_URI)

_timeout = client_timeout_ms()
client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=_timeout, connectTimeoutMS=_timeout)
db = client[database_name()]
