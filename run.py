"""Start the Flask development server:  python run.py"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    debug = app.config["APP_ENV"] != "production"
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", 5000)),
        debug=debug,
    )
