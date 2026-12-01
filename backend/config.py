import os
import re
from datetime import timedelta
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent


def _load_env_file(filepath: Path) -> None:
    if not filepath.exists():
        return
    try:
        from dotenv import load_dotenv
        load_dotenv(filepath)
    except ImportError:
        for line in filepath.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


# Load .env first (standard convention), fall back to local uncommitted env.txt if present
_load_env_file(_BACKEND_DIR / ".env")
_load_env_file(_BACKEND_DIR / "env.txt")


# Production default allowlist (used when CORS_ORIGINS is not set).
DEFAULT_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173,https://docuchain-revamp.vercel.app"

# An origin is exactly scheme://host[:port] - no path, no wildcard, no pattern.
# flask-cors treats entries containing any of * \ ] ? $ ^ [ ( ) as regular
# expressions (prefix match) and "*" as "every origin"; such entries are
# rejected here so the allowlist is always exact.
_ORIGIN_RE = re.compile(r"^https?://(?:\[[0-9a-f:]+\]|[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?)(?::\d{1,5})?$")


def parse_cors_origins(raw: str):
    """Returns (allowed, rejected). Allowed origins are normalized (lower case, no trailing slash)."""
    allowed, rejected = [], []
    for item in (raw or "").split(","):
        o = item.strip()
        if not o:
            continue
        norm = o.rstrip("/").lower()
        if _ORIGIN_RE.match(norm):
            if norm not in allowed:
                allowed.append(norm)
        else:
            rejected.append(o)
    if rejected:
        print(f"WARNING: CORS_ORIGINS entries ignored (only exact scheme://host[:port] origins are allowed): {rejected}")
    return allowed, rejected


class Config:
    MONGO_URI = os.getenv(
        "MONGO_URI",
        "mongodb://localhost:27017/docuchain",
    )

    JWT_SECRET_KEY = os.getenv(
        "JWT_SECRET_KEY",
        "dev-secret-key-change-in-production-min-32-chars",
    )

    JWT_TOKEN_LOCATION = ["headers", "cookies"]

    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=1500)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)

    JWT_COOKIE_SECURE = (
        os.getenv(
            "JWT_COOKIE_SECURE",
            "true" if os.getenv("RENDER") else "false",
        ).lower()
        == "true"
    )

    JWT_COOKIE_SAMESITE = os.getenv(
        "JWT_COOKIE_SAMESITE",
        "None" if JWT_COOKIE_SECURE else "Lax",
    )

    JWT_COOKIE_CSRF_PROTECT = (
        os.getenv("JWT_COOKIE_CSRF_PROTECT", "true").lower() == "true"
    )

    JWT_REFRESH_COOKIE_NAME = "refresh_token"
    JWT_REFRESH_COOKIE_PATH = "/api/auth"

    # Phase 1B: the Model Lab (research/training UI and endpoints) is not part of
    # production inference. Its blueprint is registered only when explicitly
    # enabled; even then its training stack is imported lazily on first use.
    ENABLE_MODEL_LAB = os.getenv("DOCUCHAIN_ENABLE_MODEL_LAB", "false").strip().lower() == "true"

    # Phase 1C resource controls. Defaults reproduce the previous behaviour
    # (no bound, library-default threads); values should be chosen from
    # measurements on the actual deployment (see the Phase 1A-1C report).
    #   DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS  0 = unbounded; N = at most N
    #       extractions run at once in this process, others wait up to
    #       DOCUCHAIN_EXTRACTION_QUEUE_TIMEOUT_S seconds, then get HTTP 503.
    #   DOCUCHAIN_CV_THREADS     OpenCV worker threads (unset = OpenCV default)
    #   DOCUCHAIN_TORCH_THREADS  PyTorch intra-op threads (unset = default)
    MAX_CONCURRENT_EXTRACTIONS = int(os.getenv("DOCUCHAIN_MAX_CONCURRENT_EXTRACTIONS", "0"))
    EXTRACTION_QUEUE_TIMEOUT_S = float(os.getenv("DOCUCHAIN_EXTRACTION_QUEUE_TIMEOUT_S", "60"))

    # Upload size limit (Flask rejects larger requests with 413). Phone HEIC
    # photos of Form 137 are ~2-4 MB; 25 MB leaves room for PNG/TIFF scans.
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", "25")) * 1024 * 1024

    API_TITLE = "Docuchain API"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.1.0"

    # Exact-match allowlist for credentialed cross-origin requests (see
    # parse_cors_origins). Wildcards / patterns are never accepted.
    CORS_ORIGINS, CORS_REJECTED_ORIGINS = parse_cors_origins(
        os.getenv("CORS_ORIGINS", DEFAULT_CORS_ORIGINS))

    # Handwriting Recognition (HWR) Configuration:
    # On memory-constrained cloud hosts like Render (512MB RAM), use the lightweight
    # 'microsoft/trocr-small-handwritten' model (~65MB quantized) with dynamic INT8 quantization.
    ENABLE_HWR = (
        os.getenv(
            "ENABLE_HWR",
            "true",
        ).lower()
        == "true"
    )

    HWR_MODEL = os.getenv(
        "HWR_MODEL",
        "microsoft/trocr-small-handwritten"
        if os.getenv("RENDER")
        else "microsoft/trocr-base-handwritten",
    )

    # HWR_MODEL above is the DEFAULT model: fields without a per-field route
    # (hwr_trocr.FIELD_MODELS) use it, and routed fields keep their route.
    # HWR_MODEL_OVERRIDE, when set, is an intentional single model for every
    # field and disables per-field routing. Empty by default.
    HWR_MODEL_OVERRIDE = os.getenv("HWR_MODEL_OVERRIDE", "").strip() or None

    QUANTIZE_HWR = (
        os.getenv(
            "QUANTIZE_HWR",
            "true" if os.getenv("RENDER") else "false",
        ).lower()
        == "true"
    )
