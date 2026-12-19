import re
from datetime import date

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, url_for

from . import db, paginate, services
from .security import audit, hash_password, password_problems, role_required
from promotion_ml.schema import APPROVED_PROGRAMMES

bp = Blueprint("registrar", __name__, url_prefix="/registrar")


def _auto_enroll(cur, student_id, programme, level, dept_id, year):
    """Enroll a student in ALL published modules that match their programme/level/dept/year.
    Returns the count of new enrollments created (skips any that already exist).
    `cur` must be an open transaction cursor."""
    cur.execute(
        "SELECT id FROM modules WHERE programme=%s AND level=%s AND department_id=%s AND academic_year=%s",
        (programme, level, dept_id, year)
    )
    mods = cur.fetchall()
    count = 0
    for m in mods:
        cur.execute("SELECT id FROM enrollments WHERE student_id=%s AND module_id=%s", (student_id, m["id"]))
        if cur.fetchone():
            continue   # already enrolled — skip silently
        cur.execute("INSERT INTO enrollments (student_id, module_id) VALUES (%s,%s)", (student_id, m["id"]))
        count += 1
    return count


@bp.route("/")
@role_required("REGISTRAR")
def dashboard():
    y = current_app.config["ACADEMIC_YEAR"]
    s = {
        "students": db.q_one("SELECT COUNT(*) n FROM students")["n"],
        "forwarded": db.q_one("SELECT COUNT(*) n FROM results WHERE status='FORWARDED'")["n"],
        "to_confirm": db.q_one("SELECT COUNT(*) n FROM predictions WHERE status='PREDICTED'")["n"],
        "awaiting_admin": db.q_one("SELECT COUNT(*) n FROM predictions WHERE status='CONFIRMED'")["n"],
        "no_summary": db.q_one("SELECT COUNT(*) n FROM students s LEFT JOIN semester_summaries m ON m.student_id=s.id AND m.academic_year=%s "
                               "WHERE m.id IS NULL OR m.semester_1_avg IS NULL OR m.semester_2_avg IS NULL OR m.attendance IS NULL "
                               "OR m.reassessment_modules IS NULL OR m.previous_repeats IS NULL", (y,))["n"],
    }
    return render_template("registrar/dashboard.html", s=s)


@bp.route("/students", methods=["GET", "POST"])
@role_required("REGISTRAR")
def students():
    depts = db.q_all("SELECT id, name FROM departments ORDER BY name")
    if request.method == "POST":
        f = request.form
        code, prog, lvl, adm, dept, pw = (f.get(k, "").strip() for k in ("student_code", "programme", "level", "admission_date", "department_id", "password"))
        errs = []
        code = code.upper()
        if not re.fullmatch(r"\d{2}RP\d{5}", code): errs.append("Student code must look like 26RP00901")
        if db.q_one("SELECT id FROM students WHERE student_code=%s", (code,)): errs.append("Student code already exists (identifiers must be unique)")
        if not prog: errs.append("Programme is required")
        if lvl not in ("5", "6", "7"): errs.append("Level must be 5, 6 or 7")
        try: adm_d = date.fromisoformat(adm); assert adm_d <= date.today()
        except Exception: errs.append("Admission date must be a valid past date (YYYY-MM-DD)")
        if not db.q_one("SELECT id FROM departments WHERE id=%s", (dept or 0,)): errs.append("Select a department")
        if password_problems(pw): errs.append("Initial password needs " + ", ".join(password_problems(pw)))
        if errs:
            for e in errs: flash(e, "error")
        else:
            n_mods = 0
            with db.tx() as cur:
                cur.execute("INSERT INTO users (username, full_name, password_hash, role) VALUES (%s,%s,%s,'STUDENT')",
                            (code.lower(), f"Student {code}", hash_password(pw)))
                uid = cur.lastrowid
                cur.execute("INSERT INTO students (student_code, user_id, department_id, programme, level, admission_date, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            (code, uid, dept, prog, int(lvl), adm_d, g.user["id"]))
                sid = cur.lastrowid
                audit("STUDENT_CREATED", "student", sid, f"{code} {prog} L{lvl}", cur=cur)
                # Auto-enroll in all matching modules for the academic year
                n_mods = _auto_enroll(cur, sid, prog, int(lvl), dept, current_app.config["ACADEMIC_YEAR"])
                if n_mods:
                    audit("BULK_ENROLLED", "student", sid,
                          f"{code} auto-enrolled in {n_mods} module(s) for {current_app.config['ACADEMIC_YEAR']}", cur=cur)
            if n_mods:
                flash(f"Student {code} registered and auto-enrolled in {n_mods} module(s). Login: {code.lower()}", "success")
            else:
                flash(f"Student {code} registered. Login: {code.lower()}. "
                      f"No modules found yet for this programme/level — the HoD must create them first, "
                      f"then click 'Enroll in modules' next to this student.", "warning")
            return redirect(url_for("registrar.students"))
    q = request.args.get("q", "").strip()
    page = _student_page(q, current_app.config["ACADEMIC_YEAR"])
    return render_template("registrar/students.html", page=page, depts=depts, q=q, programmes=APPROVED_PROGRAMMES)


def _student_page(q, y):
    like = f"%{q}%"
    cnt_sql = "SELECT COUNT(*) n FROM students s" + (" WHERE s.student_code LIKE %s" if q else "")
    rows_sql = """SELECT s.id, s.student_code, s.programme, s.level, d.name dept,
                  (m.id IS NOT NULL AND m.semester_1_avg IS NOT NULL AND m.semester_2_avg IS NOT NULL AND m.attendance IS NOT NULL
                   AND m.reassessment_modules IS NOT NULL AND m.previous_repeats IS NOT NULL) AS summary_ok,
                  (SELECT COUNT(*) FROM enrollments e JOIN modules mo ON mo.id=e.module_id WHERE e.student_id=s.id AND mo.academic_year=%s) AS n_modules
                  FROM students s JOIN departments d ON d.id=s.department_id
                  LEFT JOIN semester_summaries m ON m.student_id=s.id AND m.academic_year=%s""" + (" WHERE s.student_code LIKE %s" if q else "") + " ORDER BY s.student_code"
    page_no = int(request.args.get("page", 1) or 1)
    total = db.q_one(cnt_sql, (like,) if q else ())["n"]
    size = current_app.config["PAGE_SIZE"]
    pages = max(1, -(-total // size)); page_no = min(max(page_no, 1), pages)
    args = (y, y) + ((like,) if q else ()) + (size, (page_no - 1) * size)
    return {"rows": db.q_all(rows_sql + " LIMIT %s OFFSET %s", args), "page": page_no, "pages": pages, "total": total}


@bp.route("/summaries/<int:sid>", methods=["GET", "POST"])
@role_required("REGISTRAR")
def summary(sid):
    y = current_app.config["ACADEMIC_YEAR"]
    st = db.q_one("SELECT id, student_code, programme, level FROM students WHERE id=%s", (sid,))
    if not st: return render_template("error.html", code=404, title="Not found", msg="Unknown student."), 404
    row = db.q_one("SELECT * FROM semester_summaries WHERE student_id=%s AND academic_year=%s", (sid, y)) or {}
    if request.method == "POST":
        vals, errs = {}, []
        for k, hi, kind in (("semester_1_avg", 100, "dec"), ("semester_2_avg", 100, "dec"), ("attendance", 100, "dec"),
                            ("reassessment_modules", 20, "int"), ("previous_repeats", 5, "int")):
            raw = request.form.get(k, "").strip()
            if raw == "":
                vals[k] = None; continue          # left blank = stays MISSING (never auto-filled)
            pat = r"\d{1,3}(\.\d{1,2})?" if kind == "dec" else r"\d{1,2}"
            if not re.fullmatch(pat, raw) or float(raw) > hi:
                errs.append(f"{k}: enter a valid number between 0 and {hi}")
            else:
                vals[k] = float(raw) if kind == "dec" else int(raw)
        if errs:
            for e in errs: flash(e, "error")
        else:
            with db.tx() as cur:
                cur.execute("""INSERT INTO semester_summaries (student_id, academic_year, semester_1_avg, semester_2_avg, attendance, reassessment_modules, previous_repeats, updated_by)
                               VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON DUPLICATE KEY UPDATE semester_1_avg=VALUES(semester_1_avg), semester_2_avg=VALUES(semester_2_avg),
                               attendance=VALUES(attendance), reassessment_modules=VALUES(reassessment_modules), previous_repeats=VALUES(previous_repeats), updated_by=VALUES(updated_by)""",
                            (sid, y, vals["semester_1_avg"], vals["semester_2_avg"], vals["attendance"], vals["reassessment_modules"], vals["previous_repeats"], g.user["id"]))
                n = services.invalidate_predictions(cur, sid, y, "semester summary changed")
                audit("SUMMARY_SAVED", "student", sid, f"{st['student_code']} summary {y}; {n} prediction(s) invalidated", cur=cur)
            flash("Semester summary saved." + (" Earlier predictions were marked STALE." if n else ""), "success")
            return redirect(url_for("registrar.students"))
    return render_template("registrar/summary.html", st=st, row=row)


@bp.route("/students/<int:sid>/edit", methods=["GET", "POST"])
@role_required("REGISTRAR")
def edit_student(sid):
    """Allow the registrar to correct a student's programme, level, and department."""
    y = current_app.config["ACADEMIC_YEAR"]
    st = db.q_one("SELECT s.*, d.name dept_name FROM students s JOIN departments d ON d.id=s.department_id WHERE s.id=%s", (sid,))
    if not st:
        flash("Student not found.", "error")
        return redirect(url_for("registrar.students"))
    depts = db.q_all("SELECT id, name FROM departments ORDER BY name")
    # Show available modules so registrar knows what level/programme to pick
    avail = db.q_all(
        "SELECT programme, level, COUNT(*) n_modules FROM modules WHERE academic_year=%s GROUP BY programme, level ORDER BY programme, level",
        (y,)
    )
    if request.method == "POST":
        prog = request.form.get("programme", "").strip()
        lvl  = request.form.get("level", "")
        dept = request.form.get("department_id", "")
        errs = []
        if not prog:                           errs.append("Programme is required")
        if lvl not in ("5", "6", "7"):         errs.append("Level must be 5, 6 or 7")
        if not db.q_one("SELECT id FROM departments WHERE id=%s", (dept or 0,)):
            errs.append("Select a valid department")
        if errs:
            for e in errs: flash(e, "error")
        else:
            old_prog, old_lvl, old_dept = st["programme"], st["level"], st["department_id"]
            changed = (prog != old_prog or int(lvl) != old_lvl or int(dept) != old_dept)
            if changed:
                with db.tx() as cur:
                    cur.execute(
                        "UPDATE students SET programme=%s, level=%s, department_id=%s WHERE id=%s",
                        (prog, int(lvl), int(dept), sid)
                    )
                    # Remove old enrollments that no longer match the new profile
                    cur.execute(
                        """DELETE e FROM enrollments e
                           JOIN modules m ON m.id = e.module_id
                           WHERE e.student_id=%s
                             AND (m.programme != %s OR m.level != %s OR m.department_id != %s)""",
                        (sid, prog, int(lvl), int(dept))
                    )
                    # Enroll in matching modules for new profile
                    n = _auto_enroll(cur, sid, prog, int(lvl), int(dept), y)
                    # Stale any existing predictions
                    services.invalidate_predictions(cur, sid, y, f"student profile updated: L{old_lvl}/{old_prog} -> L{lvl}/{prog}")
                    audit("STUDENT_UPDATED", "student", sid,
                          f"{st['student_code']}: programme/level/dept updated; {n} new enrollment(s)", cur=cur)
                flash(f"Student {st['student_code']} updated. {n} new module enrollment(s) added.", "success")
            else:
                flash("No changes made.", "warning")
            return redirect(url_for("registrar.students"))
    return render_template("registrar/edit_student.html", st=st, depts=depts, avail=avail,
                           programmes=APPROVED_PROGRAMMES, year=y)


@bp.route("/students/<int:sid>/enroll", methods=["POST"])
@role_required("REGISTRAR")
def enroll_student(sid):
    """Bulk-enroll an existing student into all matching modules for the current academic year."""
    y = current_app.config["ACADEMIC_YEAR"]
    st = db.q_one("SELECT id, student_code, programme, level, department_id FROM students WHERE id=%s", (sid,))
    if not st:
        flash("Student not found.", "error")
        return redirect(url_for("registrar.students"))
    with db.tx() as cur:
        n = _auto_enroll(cur, sid, st["programme"], st["level"], st["department_id"], y)
        if n:
            # Invalidate any existing predictions since registration changed
            services.invalidate_predictions(cur, sid, y, "bulk enrollment by registrar")
            audit("BULK_ENROLLED", "student", sid,
                  f"{st['student_code']} enrolled in {n} module(s) for {y} by registrar", cur=cur)
    if n:
        flash(f"{st['student_code']} enrolled in {n} module(s) for {y}.", "success")
    else:
        flash(f"{st['student_code']} is already enrolled in all available modules, or no modules exist for their programme/level yet.", "warning")
    return redirect(url_for("registrar.students"))


@bp.route("/roster")
@role_required("REGISTRAR", "ADMIN")
def roster():
    mods = db.q_all("SELECT m.id, m.code, m.title, m.level, m.programme, d.name dept FROM modules m JOIN departments d ON d.id=m.department_id WHERE m.academic_year=%s ORDER BY m.code", (current_app.config["ACADEMIC_YEAR"],))
    mid = request.args.get("module", type=int)
    sel, rows = None, []
    if mid:
        sel = db.q_one("SELECT m.*, u.full_name lecturer FROM modules m JOIN users u ON u.id=m.lecturer_id WHERE m.id=%s", (mid,))
        rows = db.q_all("""SELECT s.student_code, s.programme, e.registered_at, r.status, r.cat_mark, r.sa_mark, r.final_mark
                           FROM enrollments e JOIN students s ON s.id=e.student_id LEFT JOIN results r ON r.enrollment_id=e.id
                           WHERE e.module_id=%s ORDER BY s.student_code""", (mid,))
    return render_template("registrar/roster.html", mods=mods, sel=sel, rows=rows)
