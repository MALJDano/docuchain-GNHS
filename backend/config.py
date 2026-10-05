import os
from datetime import timedelta


class Config:
    MONGO_URI = os.environ["MONGO_URI"]

    JWT_SECRET_KEY = os.environ["JWT_SECRET_KEY"]

    JWT_TOKEN_LOCATION = ["headers", "cookies"]

    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    JWT_ACCESS_TOKEN_EXPIRES = timedelta(minutes=1500)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=30)

    JWT_COOKIE_SECURE = (
        os.getenv("JWT_COOKIE_SECURE", "false").lower() == "true"
    )

    JWT_COOKIE_SAMESITE = os.getenv(
        "JWT_COOKIE_SAMESITE",
        "None",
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
        "http://localhost:5173",
    ).split(",")
    if origin.strip()
]