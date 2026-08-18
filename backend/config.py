import os

class Config:
    MONGO_URI = os.getenv("MONGO_URI")
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
    JWT_TOKEN_LOCATION = ["cookies"]
    JWT_ACCESS_COOKIE_NAME = "access_token"
    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    # Development
    # JWT_COOKIE_SECURE = False

    # Production
    JWT_COOKIE_SECURE = True

    # JWT_COOKIE_SAMESITE = "Lax"
    JWT_COOKIE_SAMESITE = "None"


    # Development
    JWT_COOKIE_CSRF_PROTECT = False

    # Production
    # JWT_COOKIE_CSRF_PROTECT = True

    API_TITLE = "Docuchain API"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.1.0"

    CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*")