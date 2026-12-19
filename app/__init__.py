import logging
import os
from logging.handlers import RotatingFileHandler

from flask import Flask, g, render_template, request, session, redirect, url_for
from flask_wtf.csrf import CSRFProtect, CSRFError

from .config import Config
from . import db, security

csrf = CSRFProtect()


def create_app(overrides=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if overrides:
        app.config.update(overrides)
    problems = Config.validate() if not overrides else []
    if overrides and len(app.config.get("SECRET_KEY", "")) < 32:
        problems.append("SECRET_KEY too short")
    if app.config["DEPLOY_DB_NAME"] == app.config["TRAIN_DB_NAME"]:
        problems.append("DEPLOY_DB_NAME must differ from TRAIN_DB_NAME (training DB must never be the operational DB)")
    if problems:
        raise RuntimeError("Configuration problem(s):\n - " + "\n - ".join(problems))

    os.makedirs(app.config["LOG_DIR"], exist_ok=True)
    handler = RotatingFileHandler(os.path.join(app.config["LOG_DIR"], "app.log"), maxBytes=1_000_000, backupCount=3)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    app.logger.addHandler(handler); app.logger.setLevel(logging.INFO)
    logging.getLogger("promotion_ml").addHandler(handler); logging.getLogger("promotion_ml").setLevel(logging.INFO)

    csrf.init_app(app)
    app.teardown_appcontext(db.close_db)

    # ---- ML model: validated at START-UP; the app keeps running (predictions blocked) if it is unusable
    from promotion_ml import service
    try:
        app.extensions["model_bundle"] = service.load_bundle(app.config["MODEL_PATH"])
        app.extensions["model_error"] = None
        app.logger.info("Model %s loaded", app.extensions["model_bundle"].version)
    except service.ModelError as e:
        app.extensions["model_bundle"], app.extensions["model_error"] = None, str(e)
        app.logger.error("MODEL NOT LOADED: %s", e)

    @app.before_request
    def _load_user():
        security.load_user()
        session.permanent = True

    @app.after_request
    def _headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' https://fonts.googleapis.com https://fonts.gstatic.com; font-src 'self' https://fonts.gstatic.com; script-src 'self'; frame-ancestors 'none'"
        if g.get("user"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.template_global()
    def page_url(n):
        args = {**(request.view_args or {}), **request.args.to_dict(), "page": n}
        return url_for(request.endpoint, **args)

    @app.context_processor
    def _ctx():
        return {"me": g.get("user"), "year": app.config["ACADEMIC_YEAR"],
                "model_ok": app.extensions.get("model_bundle") is not None}

    from .views_auth import bp as auth_bp
    from .views_admin import bp as admin_bp
    from .views_registrar import bp as registrar_bp
    from .views_lecturer import bp as lecturer_bp
    from .views_hod import bp as hod_bp
    from .views_student import bp as student_bp
    from .views_workflow import bp as workflow_bp
    for b in (auth_bp, admin_bp, registrar_bp, lecturer_bp, hod_bp, student_bp, workflow_bp):
        app.register_blueprint(b)

    @app.route("/")
    def index():
        if g.user is None:
            return redirect(url_for("auth.login"))
        return redirect(url_for(security.ROLE_HOME[g.user["role"]]))

    @app.errorhandler(403)
    def _403(e): return render_template("error.html", code=403, title="Access denied",
                                         msg="Your role is not permitted to perform this action. The attempt has been logged."), 403

    @app.errorhandler(404)
    def _404(e): return render_template("error.html", code=404, title="Not found", msg="The page or record does not exist (or is not visible to you)."), 404

    @app.errorhandler(CSRFError)
    def _csrf(e): return render_template("error.html", code=400, title="Security check failed",
                                         msg="Your form session expired or the CSRF token was missing. Go back, reload the page and try again."), 400

    @app.errorhandler(500)
    def _500(e):
        app.logger.exception("Unhandled error")
        return render_template("error.html", code=500, title="Something went wrong", msg="The error was logged. No data was changed by the failed action."), 500

    return app


def paginate(sql_count, sql_rows, args, page, size):
    total = db.q_one(sql_count, args)["n"]
    pages = max(1, -(-total // size))
    page = min(max(page, 1), pages)
    rows = db.q_all(sql_rows + " LIMIT %s OFFSET %s", tuple(args) + (size, (page - 1) * size))
    return {"rows": rows, "page": page, "pages": pages, "total": total}
