import re
from datetime import datetime, timedelta
from functools import wraps

from flask import abort, current_app, g, redirect, request, session, url_for, flash
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

ROLES = ["ADMIN", "REGISTRAR", "LECTURER", "HOD", "STUDENT"]
ROLE_HOME = {"ADMIN": "admin.dashboard", "REGISTRAR": "registrar.dashboard", "LECTURER": "lecturer.dashboard",
             "HOD": "hod.dashboard", "STUDENT": "student.dashboard"}


def hash_password(pw):
    return generate_password_hash(pw)                       # werkzeug default = scrypt (salted)


def verify_password(pw, h):
    return check_password_hash(h, pw)


def password_problems(pw):
    p = []
    if len(pw) < 10: p.append("at least 10 characters")
    if not re.search(r"[a-z]", pw): p.append("a lowercase letter")
    if not re.search(r"[A-Z]", pw): p.append("an uppercase letter")
    if not re.search(r"\d", pw): p.append("a digit")
    if not re.search(r"[^\w\s]", pw): p.append("a symbol")
    return p


def load_user():
    g.user = None
    uid = session.get("uid")
    if uid:
        u = db.q_one("SELECT id, username, full_name, role, department_id, is_active FROM users WHERE id=%s", (uid,))
        if u and u["is_active"]:
            g.user = u
        else:
            session.clear()                                 # deactivated while logged in -> kicked out


def audit(action, entity=None, entity_id=None, detail=None, cur=None, user=None):
    """Write an audit row. Pass `cur` to make it part of the caller's transaction."""
    u = user or getattr(g, "user", None)
    args = (u["id"] if u else None, u["username"] if u else None, u["role"] if u else None, action, entity,
            None if entity_id is None else str(entity_id), (detail or "")[:500], request.remote_addr)
    sql = ("INSERT INTO audit_logs (user_id, username, role, action, entity, entity_id, detail, ip_address) "
           "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)")
    if cur is not None:
        cur.execute(sql, args)
    else:
        with db.tx() as c:
            c.execute(sql, args)


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return f(*a, **kw)
    return wrapper


def role_required(*roles):
    """Backend RBAC check - hiding a button in HTML is NOT access control."""
    def deco(f):
        @wraps(f)
        def wrapper(*a, **kw):
            if g.user is None:
                return redirect(url_for("auth.login", next=request.path))
            if g.user["role"] not in roles:
                audit("ACCESS_DENIED", "route", request.path, f"role {g.user['role']} attempted {request.method} {request.path}")
                abort(403)
            return f(*a, **kw)
        return wrapper
    return deco


def throttle_state(user_row):
    lu = user_row.get("locked_until")
    return bool(lu and lu > datetime.now())


def register_failed_login(user_id):
    mx, mins = current_app.config["MAX_FAILED_LOGINS"], current_app.config["LOCKOUT_MINUTES"]
    with db.tx() as cur:
        cur.execute("UPDATE users SET failed_logins = failed_logins + 1 WHERE id=%s", (user_id,))
        cur.execute("UPDATE users SET locked_until = %s WHERE id=%s AND failed_logins >= %s",
                    (datetime.now() + timedelta(minutes=mins), user_id, mx))


def clear_failed_logins(user_id):
    with db.tx() as cur:
        cur.execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE id=%s", (user_id,))
