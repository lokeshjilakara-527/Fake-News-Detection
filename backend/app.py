"""
app.py — Flask application factory for VeriFact AI.
Serves the API (routes.bp) and the static frontend.
"""
import os
import logging
from flask import Flask, send_from_directory
from flask_cors import CORS

import config
import db
from routes import bp

config.configure_logging()
log = logging.getLogger("verifact")

STATIC = os.path.join(os.path.dirname(__file__), "static")


def create_app():
    app = Flask(__name__, static_folder=STATIC, static_url_path="")
    CORS(app)
    db.init_db()
    app.register_blueprint(bp)

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    log.info("VeriFact AI ready | newsdata=%s llm=%s mongo=%s",
             bool(config.NEWSDATA_API_KEY),
             bool(config.GEMINI_API_KEY or config.ANTHROPIC_API_KEY), db.enabled())
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
