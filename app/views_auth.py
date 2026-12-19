from datetime import datetime
from urllib.parse import urlparse

from flask import Blueprint, flash, g, redirect, render_template, request, session, url_for

from . import db, security
from .security import audit, login_required

bp = Blueprint("auth", __name__)


def _safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and not urlparse(target).netloc:
        return target
    return None


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for(security.ROLE_HOME[g.user["role"]]))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        u = db.q_one("SELECT * FROM users WHERE username=%s OR email=%s", (username, username))
        generic = "Invalid username or password, or the account is locked/inactive."
        if not u:
            audit("LOGIN_FAILED", "user", username, "unknown username", user={"id": None, "username": username, "role": None})
            flash(generic, "error")
        elif security.throttle_state(u):
            audit("LOGIN_LOCKED", "user", u["id"], "login attempt while locked", user=u)
            flash(generic, "error")
        elif not u["is_active"] or not security.verify_password(password, u["password_hash"]):
            if u["is_active"]:
                security.register_failed_login(u["id"])
            audit("LOGIN_FAILED", "user", u["id"], "bad password or inactive", user=u)
            flash(generic, "error")
        else:
            security.clear_failed_logins(u["id"])
            session.clear()                                   # new session id => no session fixation
            session["uid"] = u["id"]
            session.permanent = True
            audit("LOGIN", "user", u["id"], "login ok", user=u)
            return redirect(_safe_next(request.args.get("next")) or url_for(security.ROLE_HOME[u["role"]]))
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    audit("LOGOUT", "user", g.user["id"], "logout")
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("auth.login"))


@bp.route("/account/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        row = db.q_one("SELECT password_hash FROM users WHERE id=%s", (g.user["id"],))
        cur_pw, new_pw, again = (request.form.get(k, "") for k in ("current", "new", "again"))
        probs = security.password_problems(new_pw)
        if not security.verify_password(cur_pw, row["password_hash"]):
            flash("Current password is incorrect.", "error")
        elif new_pw != again:
            flash("The two new passwords do not match.", "error")
        elif probs:
            flash("New password needs: " + ", ".join(probs) + ".", "error")
        else:
            with db.tx() as cur:
                cur.execute("UPDATE users SET password_hash=%s WHERE id=%s", (security.hash_password(new_pw), g.user["id"]))
                audit("PASSWORD_CHANGED", "user", g.user["id"], "own password changed", cur=cur)
            flash("Password changed.", "success")
            return redirect(url_for("index"))
    return render_template("password.html")
