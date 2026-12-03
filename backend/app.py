import os
import threading

from apiflask import APIFlask
from flask import request
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from pymongo.errors import PyMongoError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from api.auth import revocation
from api.auth.routes import bp as auth_bp
from api.requests.routes import bp as requests_bp
from api.requestor.routes import bp as requestor_bp
from api.users.routes import bp as users_bp
from api.cv.routes import bp as cv_bp
from api.cv_external.routes import bp as cv_external_bp
from api.landing.routes import bp as landing_bp
from api.records.routes import bp as records_bp
from config import Config
import mongodb
import startup_checks
from api.requestor import otp_delivery

# Hosted deployments (production / staging) refuse to start with a missing or
# development-default secret. Development and tests are unaffected.
startup_checks.check_hosted_secrets()


app = APIFlask(
    __name__,
    title="Docuchain API",
    version="1.0.0",
)

app.config.from_object(Config)

# Behind the hosting proxy (Render: one hop) the client address comes from
# X-Forwarded-For; it is used for request rate limiting. Never trusted locally.
_proxy_hops = int(os.getenv("DOCUCHAIN_PROXY_HOPS", "1" if os.getenv("RENDER") else "0"))
if _proxy_hops > 0:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=_proxy_hops, x_proto=_proxy_hops)
print("CORS_ORIGINS:", app.config["CORS_ORIGINS"])
jwt = JWTManager(app)
# Server-side logout: a token whose jti was revoked is refused everywhere (401),
# from a cookie or a manually supplied Bearer header. See api/auth/revocation.py.
jwt.token_in_blocklist_loader(revocation.is_revoked)
if mongodb.deployment_environment() != "development":
    # Create and verify the revoked_tokens TTL index once at startup, without
    # blocking startup if MongoDB is slow; problems are logged.
    threading.Thread(target=revocation.startup_check, name="revocation-index-check", daemon=True).start()
otp_delivery.log_startup_status()

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": app.config["CORS_ORIGINS"],   # exact origins only (config.parse_cors_origins)
            "supports_credentials": True,
            "always_send": False,                    # no CORS headers without an Origin header
        }
    },
)

app.register_blueprint(users_bp)
app.register_blueprint(requests_bp)
app.register_blueprint(requestor_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(cv_bp)
app.register_blueprint(cv_external_bp)
app.register_blueprint(records_bp)
if app.config.get("ENABLE_MODEL_LAB"):
    # Research/training endpoints (Admin only, Phase 0 policies apply). Off in
    # production by default so that scikit-learn and the CV.training stack
    # are not part of the inference process (Phase 1B).
    from api.model_lab.routes import bp as model_lab_bp
    app.register_blueprint(model_lab_bp)
app.register_blueprint(landing_bp)

app.security_schemes = {
    "bearerAuth": {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
    }
}


@app.get("/api")
def list_routes():
    routes = []
    for rule in app.url_map.iter_rules():
        methods = sorted(rule.methods - {"HEAD", "OPTIONS"})
        if methods:
            routes.append({
                "path": rule.rule,
                "methods": methods,
                "endpoint": rule.endpoint,
            })

    return {"routes": sorted(routes, key=lambda route: route["path"])}


@app.after_request
def ensure_cors_headers(response):
    # Exact allowlist only (CORS_ORIGINS, validated in config.parse_cors_origins).
    # Credentials are allowed only for those origins. No suffix or pattern rules
    # (previously every origin under the Vercel hosting domain was trusted with
    # credentials).
    origin = request.headers.get("Origin")
    allowed_origins = set(app.config.get("CORS_ORIGINS", []))
    if origin and origin.lower() in allowed_origins:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = (
            "Content-Type, Authorization, X-CSRF-TOKEN, X-Requested-With"
        )
        response.headers["Access-Control-Allow-Methods"] = (
            "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        )
        response.headers["Vary"] = "Origin"
    return response


@app.errorhandler(ValueError)
def handle_value_error(e):
    return {"message": str(e)}, 400


@app.errorhandler(HTTPException)
def handle_http_exception(e):
    return {"message": e.description}, e.code


@app.errorhandler(PyMongoError)
def handle_database_unavailable(e):
    # Fail closed with a retryable status; the driver error is logged by type only.
    app.logger.error("Database error: %s", type(e).__name__)
    return {"message": "Service temporarily unavailable. Please try again."}, 503


@app.errorhandler(Exception)
def handle_unexpected_exception(e):
    # The exception text is logged server-side only: it can contain document
    # content, file paths or query details and must not reach the client.
    app.logger.exception("Unhandled exception occurred")
    return {"message": "Internal server error"}, 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))

    # Local development only (production runs under gunicorn). Loopback only and
    # no debugger: 0.0.0.0 + debug=True exposed the interactive debugger to the LAN.
    app.run(
        host="127.0.0.1",
        port=port,
        debug=False,
    )