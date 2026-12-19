from datetime import datetime

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from . import db, services
from .security import audit, role_required

bp = Blueprint("lecturer", __name__, url_prefix="/lecturer")


def _own_module(mid):
    """Ownership is enforced in the BACKEND: only the HoD-assigned lecturer may touch a module."""
    m = db.q_one("SELECT m.*, d.name dept FROM modules m JOIN departments d ON d.id=m.department_id WHERE m.id=%s", (mid,))
    if not m or m["lecturer_id"] != g.user["id"]:
        audit("ACCESS_DENIED", "module", mid, "lecturer attempted to open a module not assigned to them")
        abort(403)
    return m


@bp.route("/")
@role_required("LECTURER")
def dashboard():
    mods = db.q_all("""SELECT m.id, m.code, m.title, m.level, m.programme, m.academic_year,
                       COUNT(e.id) enrolled,
                       SUM(r.status='DRAFT') draft, SUM(r.status='SUBMITTED') submitted, SUM(r.status='RETURNED') returned, SUM(r.status='FORWARDED') forwarded
                       FROM modules m LEFT JOIN enrollments e ON e.module_id=m.id LEFT JOIN results r ON r.enrollment_id=e.id
                       WHERE m.lecturer_id=%s GROUP BY m.id ORDER BY m.code""", (g.user["id"],))
    return render_template("lecturer/dashboard.html", mods=mods)


def _roster(mid):
    return db.q_all("""SELECT e.id enr_id, s.id student_id, s.student_code, r.id result_id, r.cat_mark, r.sa_mark, r.final_mark,
                              COALESCE(r.status,'NOT ENTERED') status, r.return_reason
                       FROM enrollments e JOIN students s ON s.id=e.student_id LEFT JOIN results r ON r.enrollment_id=e.id
                       WHERE e.module_id=%s ORDER BY s.student_code""", (mid,))


@bp.route("/module/<int:mid>")
@role_required("LECTURER")
def module(mid):
    m = _own_module(mid)
    return render_template("lecturer/module.html", m=m, rows=_roster(mid))


@bp.route("/module/<int:mid>/marks", methods=["POST"])
@role_required("LECTURER")
def save_marks(mid):
    m = _own_module(mid)
    submit = request.form.get("action") == "submit"
    roster = _roster(mid)                                    # roster membership comes from the DB, never from the form
    plan, errors, skipped = [], [], []
    for r in roster:
        if r["status"] in ("SUBMITTED", "FORWARDED"):
            continue                                         # read-only until HoD returns it
        if f"cat_{r['enr_id']}" not in request.form and f"sa_{r['enr_id']}" not in request.form:
            continue                                         # row not part of this submission -> never overwritten
        cat, e1 = services.parse_mark(request.form.get(f"cat_{r['enr_id']}"), 40, f"{r['student_code']} CAT")
        sa, e2 = services.parse_mark(request.form.get(f"sa_{r['enr_id']}"), 60, f"{r['student_code']} SA")
        if e1 or e2:
            errors += [e for e in (e1, e2) if e]; continue
        if cat is None and sa is None and r["result_id"] is None:
            if submit: skipped.append(r["student_code"])
            continue
        if submit and (cat is None or sa is None):
            skipped.append(r["student_code"] + " (CAT and SA both required)"); 
        plan.append((r, cat, sa, submit and cat is not None and sa is not None))
    if errors:
        for e in errors: flash(e, "error")
        flash("Nothing was saved - correct the highlighted values.", "error")
        return redirect(url_for("lecturer.module", mid=mid))
    saved = submitted = 0
    with db.tx() as cur:
        for r, cat, sa, do_submit in plan:
            final = (cat + sa) if (cat is not None and sa is not None) else None
            new_status = "SUBMITTED" if do_submit else "DRAFT"
            if r["result_id"] is None:
                cur.execute("INSERT INTO results (enrollment_id, cat_mark, sa_mark, final_mark, status, entered_by, submitted_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            (r["enr_id"], cat, sa, final, new_status, g.user["id"], datetime.now() if do_submit else None))
                rid = cur.lastrowid
                cur.execute("INSERT INTO result_history (result_id, changed_by, new_cat, new_sa, new_status) VALUES (%s,%s,%s,%s,%s)", (rid, g.user["id"], cat, sa, new_status))
            else:
                cur.execute("UPDATE results SET cat_mark=%s, sa_mark=%s, final_mark=%s, status=%s, entered_by=%s, submitted_at=%s, version=version+1 WHERE id=%s",
                            (cat, sa, final, new_status, g.user["id"], datetime.now() if do_submit else None, r["result_id"]))
                cur.execute("INSERT INTO result_history (result_id, changed_by, old_cat, old_sa, old_status, new_cat, new_sa, new_status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                            (r["result_id"], g.user["id"], r["cat_mark"], r["sa_mark"], r["status"], cat, sa, new_status))
            saved += 1; submitted += do_submit
        audit("MARKS_SUBMITTED" if submit else "MARKS_SAVED_DRAFT", "module", mid, f"{m['code']}: {saved} row(s) saved, {submitted} submitted", cur=cur)
    flash(f"{saved} row(s) saved as DRAFT/submitted state updated; {submitted} submitted to the HoD.", "success")
    for s in skipped: flash(f"Not submitted: {s}", "warning")
    return redirect(url_for("lecturer.module", mid=mid))
