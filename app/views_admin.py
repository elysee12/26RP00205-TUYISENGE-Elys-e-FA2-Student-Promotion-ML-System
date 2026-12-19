import re

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import db, paginate, services
from .security import audit, hash_password, password_problems, role_required

bp = Blueprint("admin", __name__, url_prefix="/admin")
STAFF_ROLES = ["ADMIN", "REGISTRAR", "LECTURER", "HOD"]


@bp.route("/")
@role_required("ADMIN")
def dashboard():
    stats = {
        "users": db.q_one("SELECT COUNT(*) n FROM users")["n"],
        "forwarded": db.q_one("SELECT COUNT(*) n FROM results WHERE status='FORWARDED'")["n"],
        "awaiting_approval": db.q_one("SELECT COUNT(*) n FROM predictions WHERE status='CONFIRMED'")["n"],
        "published": db.q_one("SELECT COUNT(*) n FROM predictions WHERE status='PUBLISHED'")["n"],
        "stale": db.q_one("SELECT COUNT(*) n FROM predictions WHERE status='STALE'")["n"],
    }
    by_role = db.q_all("SELECT role, COUNT(*) n, SUM(is_active) active FROM users GROUP BY role ORDER BY role")
    recent = db.q_all("SELECT created_at, username, role, action, detail FROM audit_logs ORDER BY id DESC LIMIT 8")
    return render_template("admin/dashboard.html", stats=stats, by_role=by_role, recent=recent)


@bp.route("/users", methods=["GET", "POST"])
@role_required("ADMIN")
def users():
    depts = db.q_all("SELECT id, name FROM departments ORDER BY name")
    if request.method == "POST":
        f = request.form
        username, full, email, role = (f.get(k, "").strip() for k in ("username", "full_name", "email", "role"))
        dept, pw = f.get("department_id") or None, f.get("password", "")
        errs = []
        if not re.fullmatch(r"[A-Za-z0-9._-]{3,50}", username): errs.append("Username: 3-50 letters, digits, . _ -")
        if not full: errs.append("Full name is required")
        if role not in STAFF_ROLES: errs.append("Role must be one of " + ", ".join(STAFF_ROLES) + " (student accounts are created by the Registrar with the student record)")
        if role in ("LECTURER", "HOD") and not dept: errs.append("Lecturers and HoDs must belong to a department")
        errs += ["Password needs " + ", ".join(password_problems(pw))] if password_problems(pw) else []
        if db.q_one("SELECT id FROM users WHERE username=%s", (username,)): errs.append("Username already exists")
        if role == "HOD" and dept and db.q_one("SELECT id FROM users WHERE role='HOD' AND department_id=%s AND is_active=1", (dept,)):
            errs.append("That department already has an active HoD")
        if errs:
            for e in errs: flash(e, "error")
        else:
            with db.tx() as cur:
                cur.execute("INSERT INTO users (username, full_name, email, password_hash, role, department_id) VALUES (%s,%s,%s,%s,%s,%s)",
                            (username, full, email or None, hash_password(pw), role, dept if role in ("LECTURER", "HOD") else None))
                audit("USER_CREATED", "user", cur.lastrowid, f"{username} role {role}", cur=cur)
            flash(f"User {username} created.", "success")
            return redirect(url_for("admin.users"))
    q, role_f = request.args.get("q", "").strip(), request.args.get("role", "")
    where, args = ["1=1"], []
    if q: where.append("(u.username LIKE %s OR u.full_name LIKE %s)"); args += [f"%{q}%"] * 2
    if role_f in STAFF_ROLES + ["STUDENT"]: where.append("u.role=%s"); args.append(role_f)
    w = " AND ".join(where)
    page = paginate(f"SELECT COUNT(*) n FROM users u WHERE {w}",
                    f"SELECT u.id, u.username, u.full_name, u.role, u.is_active, d.name dept FROM users u LEFT JOIN departments d ON d.id=u.department_id WHERE {w} ORDER BY u.role, u.username",
                    args, int(request.args.get("page", 1) or 1), 12)
    return render_template("admin/users.html", page=page, depts=depts, q=q, role_f=role_f, staff_roles=STAFF_ROLES)


@bp.route("/users/<int:uid>/toggle", methods=["POST"])
@role_required("ADMIN")
def toggle_user(uid):
    u = db.q_one("SELECT id, username, is_active FROM users WHERE id=%s", (uid,))
    if not u: return redirect(url_for("admin.users"))
    if uid == g.user["id"]:
        flash("You cannot deactivate your own account.", "error")
    else:
        with db.tx() as cur:
            cur.execute("UPDATE users SET is_active = 1 - is_active WHERE id=%s", (uid,))
            audit("USER_DEACTIVATED" if u["is_active"] else "USER_ACTIVATED", "user", uid, u["username"], cur=cur)
        flash(f"{u['username']} {'deactivated' if u['is_active'] else 'activated'}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:uid>/role", methods=["POST"])
@role_required("ADMIN")
def assign_role(uid):
    role, dept = request.form.get("role"), request.form.get("department_id") or None
    u = db.q_one("SELECT id, username, role FROM users WHERE id=%s", (uid,))
    if not u or u["role"] == "STUDENT" or role not in STAFF_ROLES:
        flash("Invalid role change (student accounts cannot be re-roled; role must be a staff role).", "error")
    elif uid == g.user["id"]:
        flash("You cannot change your own role.", "error")
    elif role in ("LECTURER", "HOD") and not dept:
        flash("Select a department for Lecturer/HoD.", "error")
    else:
        with db.tx() as cur:
            cur.execute("UPDATE users SET role=%s, department_id=%s WHERE id=%s", (role, dept if role in ("LECTURER", "HOD") else None, uid))
            audit("ROLE_CHANGED", "user", uid, f"{u['username']}: {u['role']} -> {role}", cur=cur)
        flash(f"{u['username']} is now {role}.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/audit")
@role_required("ADMIN")
def audit_logs():
    f_user, f_action, f_from = (request.args.get(k, "").strip() for k in ("user", "action", "date"))
    where, args = ["1=1"], []
    if f_user: where.append("username LIKE %s"); args.append(f"%{f_user}%")
    if f_action: where.append("action LIKE %s"); args.append(f"%{f_action}%")
    if f_from: where.append("DATE(created_at) >= %s"); args.append(f_from)
    w = " AND ".join(where)
    page = paginate(f"SELECT COUNT(*) n FROM audit_logs WHERE {w}",
                    f"SELECT id, created_at, username, role, action, entity, entity_id, detail, ip_address FROM audit_logs WHERE {w} ORDER BY id DESC",
                    args, int(request.args.get("page", 1) or 1), 20)
    return render_template("admin/audit.html", page=page, f_user=f_user, f_action=f_action, f_from=f_from)


@bp.route("/model")
@role_required("ADMIN")
def model_status():
    bundle, err = services.get_model()
    return render_template("admin/model.html", bundle=bundle, error=err, drift=services.drift_report())
