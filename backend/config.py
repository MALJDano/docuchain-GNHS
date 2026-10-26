import os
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

    API_TITLE = "Docuchain API"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.1.0"

    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,https://docuchain-revamp.vercel.app",
        ).split(",")
        if origin.strip()
    ]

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

    QUANTIZE_HWR = (
        os.getenv(
            "QUANTIZE_HWR",
            "true" if os.getenv("RENDER") else "false",
        ).lower()
        == "true"
    )
