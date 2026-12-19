from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, url_for

from . import db, services
from .security import audit, role_required

bp = Blueprint("student", __name__, url_prefix="/student")


def _me():
    s = db.q_one("SELECT s.*, d.name dept FROM students s JOIN departments d ON d.id=s.department_id WHERE s.user_id=%s", (g.user["id"],))
    if not s: abort(403)
    return s


@bp.route("/")
@role_required("STUDENT")
def dashboard():
    s = _me(); y = current_app.config["ACADEMIC_YEAR"]
    pub = db.q_one("SELECT official_decision, approved_at FROM predictions WHERE student_id=%s AND academic_year=%s AND status='PUBLISHED' AND published=1 ORDER BY id DESC LIMIT 1", (s["id"], y))
    marks = []
    if pub:   # marks AND status appear only after Registrar confirmation + Administrator approval/publication
        marks = db.q_all("""SELECT m.code, m.title, m.credits, r.cat_mark, r.sa_mark, r.final_mark FROM enrollments e JOIN modules m ON m.id=e.module_id
                            JOIN results r ON r.enrollment_id=e.id WHERE e.student_id=%s AND m.academic_year=%s AND r.status='FORWARDED' ORDER BY m.code""", (s["id"], y))
    regs = db.q_all("SELECT m.code, m.title, m.credits FROM enrollments e JOIN modules m ON m.id=e.module_id WHERE e.student_id=%s AND m.academic_year=%s ORDER BY m.code", (s["id"], y))
    return render_template("student/dashboard.html", s=s, pub=pub, marks=marks, regs=regs)


@bp.route("/modules")
@role_required("STUDENT")
def modules():
    s = _me(); y = current_app.config["ACADEMIC_YEAR"]
    mods = db.q_all("""SELECT m.id, m.code, m.title, m.credits, m.is_core, (e.id IS NOT NULL) registered
                       FROM modules m LEFT JOIN enrollments e ON e.module_id=m.id AND e.student_id=%s
                       WHERE m.department_id=%s AND m.programme=%s AND m.level=%s AND m.academic_year=%s ORDER BY m.code""",
                    (s["id"], s["department_id"], s["programme"], s["level"], y))
    return render_template("student/modules.html", s=s, mods=mods)


@bp.route("/modules/<int:mid>/register", methods=["POST"])
@role_required("STUDENT")
def register(mid):
    s = _me(); y = current_app.config["ACADEMIC_YEAR"]
    m = db.q_one("SELECT * FROM modules WHERE id=%s", (mid,))
    if not m or (m["department_id"], m["programme"], m["level"], m["academic_year"]) != (s["department_id"], s["programme"], s["level"], y):
        audit("REGISTRATION_REJECTED", "module", mid, "ineligible student/module combination")
        flash("You are not eligible to register for that module (programme, department, level or year do not match).", "error")
    elif db.q_one("SELECT id FROM enrollments WHERE student_id=%s AND module_id=%s", (s["id"], mid)):
        flash("You are already registered for this module (registration cannot be duplicated).", "error")
    else:
        with db.tx() as cur:
            cur.execute("INSERT INTO enrollments (student_id, module_id) VALUES (%s,%s)", (s["id"], mid))
            n = services.invalidate_predictions(cur, s["id"], y, "student registration changed")
            audit("MODULE_REGISTERED", "module", mid, f"{s['student_code']} registered for {m['code']}", cur=cur)
        flash(f"Registered for {m['code']}.", "success")
    return redirect(url_for("student.modules"))
