from pathlib import Path
from pymongo import MongoClient
import os
import re

from config import _load_env_file, _BACKEND_DIR

_load_env_file(_BACKEND_DIR / ".env")
_load_env_file(_BACKEND_DIR / "env.txt")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/docuchain")

# The database name below is fixed ("docuchaindb-v2") and the name in the URI
# is ignored, so a URI on the production cluster always opens the production
# database. Outside production, startup is therefore refused unless every
# MongoDB host is local (fork / development isolation, fail closed).
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class UnsafeMongoTarget(RuntimeError):
    """Raised at import when a non-production process points at a remote MongoDB."""


def is_production_environment(env=None) -> bool:
    env = os.environ if env is None else env
    return bool(env.get("RENDER")) or env.get("DOCUCHAIN_ENV", "").strip().lower() == "production"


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
    """Fail closed: outside production only a local MongoDB may be used. Never echoes the URI."""
    if is_production_environment(env):
        return
    if not is_local_mongo_uri(uri):
        scheme, hosts = mongo_hosts(uri)
        kind = "unparseable URI" if scheme is None else (
            "SRV (cluster) URI" if scheme == "mongodb+srv" else "non-local host")
        raise UnsafeMongoTarget(
            f"Refusing to start: MONGO_URI points to a {kind} outside production. "
            "Development and test runs may only use a local MongoDB (localhost / 127.0.0.1 / ::1). "
            "Production sets RENDER or DOCUCHAIN_ENV=production.")


check_mongo_target(MONGO_URI)

client = MongoClient(MONGO_URI)
db = client["docuchaindb-v2"]
