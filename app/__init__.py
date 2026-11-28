"""Flask application factory."""
import logging

from flask import Flask, jsonify
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from config import Config
from app.routes import register_blueprints
from app.services.json_storage import COLLECTIONS, JsonStore, StorageError
from app.utils.errors import APIError
from app.utils.rate_limit import RateLimiter


def _error_response(status, code, message, details=None, headers=None):
    body = {"success": False, "error": {"code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    response = jsonify(body)
    response.status_code = status
    for key, value in (headers or {}).items():
        response.headers[key] = value
    return response


def create_app(config_object=None, overrides=None):
    app = Flask(__name__)
    app.config.from_object(config_object or Config)
    if overrides:
        app.config.update(overrides)
    app.json.sort_keys = False
    app.url_map.strict_slashes = False

    logging.basicConfig(level=logging.INFO)

    if (
        app.config["APP_ENV"] == "production"
        and not app.config["SECRET_KEY_IS_EXPLICIT"]
        and not app.config["TESTING"]
    ):
        raise RuntimeError("SECRET_KEY must be set in the environment when APP_ENV=production.")
    if not app.config["SECRET_KEY_IS_EXPLICIT"]:
        app.logger.warning(
            "SECRET_KEY is not set: using a temporary key (sessions reset on restart). "
            "Set it in backend/.env - see .env.example."
        )

    store = JsonStore(app.config["DATA_DIR"])
    store.initialize(COLLECTIONS)
    app.extensions["store"] = store
    app.extensions["rate_limiter"] = RateLimiter()

    # Restricted CORS: only the listed development origins may call the API from a browser.
    CORS(
        app,
        resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}},
        allow_headers=["Content-Type", "Authorization"],
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        supports_credentials=False,
        max_age=600,
    )

    register_blueprints(app)

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"  # never cache medical data
        return response

    @app.errorhandler(APIError)
    def handle_api_error(err):
        return _error_response(err.status_code, err.code, err.message, err.details, err.headers)

    @app.errorhandler(StorageError)
    def handle_storage_error(err):
        return _error_response(500, "storage_error", "A data storage problem occurred. Please try again.")

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        messages = {
            404: "The requested resource was not found.",
            405: "This HTTP method is not allowed for this endpoint.",
            413: "The request body is too large.",
        }
        code = err.name.lower().replace(" ", "_")
        return _error_response(err.code, code, messages.get(err.code, err.description))

    @app.errorhandler(Exception)
    def handle_unexpected_error(err):
        app.logger.exception("Unhandled error")
        return _error_response(500, "server_error", "An unexpected server error occurred.")

    return app
