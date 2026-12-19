import re

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from . import db, services
from .security import audit, role_required
from promotion_ml.schema import APPROVED_PROGRAMMES

bp = Blueprint("hod", __name__, url_prefix="/hod")


def _dept_module(mid):
    m = db.q_one("SELECT m.*, u.full_name lecturer FROM modules m JOIN users u ON u.id=m.lecturer_id WHERE m.id=%s", (mid,))
    if not m or m["department_id"] != g.user["department_id"]:
        audit("ACCESS_DENIED", "module", mid, "HoD attempted to access a module outside their department")
        abort(403)
    return m


@bp.route("/")
@role_required("HOD")
def dashboard():
    d = g.user["department_id"]
    s = {
        "modules": db.q_one("SELECT COUNT(*) n FROM modules WHERE department_id=%s", (d,))["n"],
        "pending": db.q_one("SELECT COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE m.department_id=%s AND r.status='SUBMITTED'", (d,))["n"],
        "forwarded": db.q_one("SELECT COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE m.department_id=%s AND r.status='FORWARDED'", (d,))["n"],
        "returned": db.q_one("SELECT COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE m.department_id=%s AND r.status='RETURNED'", (d,))["n"],
    }
    mods = db.q_all("""SELECT m.id, m.code, m.title, u.full_name lecturer, SUM(r.status='SUBMITTED') submitted, SUM(r.status='FORWARDED') forwarded, COUNT(e.id) enrolled
                       FROM modules m JOIN users u ON u.id=m.lecturer_id LEFT JOIN enrollments e ON e.module_id=m.id LEFT JOIN results r ON r.enrollment_id=e.id
                       WHERE m.department_id=%s GROUP BY m.id ORDER BY m.code""", (d,))
    return render_template("hod/dashboard.html", s=s, mods=mods)


@bp.route("/modules", methods=["GET", "POST"])
@role_required("HOD")
def modules():
    d = g.user["department_id"]
    lecturers = db.q_all("SELECT id, full_name FROM users WHERE role='LECTURER' AND department_id=%s AND is_active=1 ORDER BY full_name", (d,))
    if request.method == "POST":
        action = request.form.get("_action", "module")

        # ── Curriculum requirement upsert ──────────────────────
        if action == "curriculum":
            prog  = request.form.get("curr_programme", "").strip()
            lvl   = request.form.get("curr_level", "")
            yr    = request.form.get("curr_year", "").strip()
            cnt   = request.form.get("curr_module_count", "")
            creds = request.form.get("curr_credits", "")
            errs  = []
            if not prog:                                    errs.append("Programme is required")
            if lvl not in ("5", "6", "7"):                 errs.append("Level must be 5, 6 or 7")
            if not re.fullmatch(r"\d{4}/\d{4}", yr):       errs.append("Academic year format: YYYY/YYYY")
            if not cnt.isdigit() or not (1 <= int(cnt) <= 30): errs.append("Module count must be 1–30")
            if not creds.isdigit() or not (1 <= int(creds) <= 500): errs.append("Credits must be 1–500")
            if errs:
                for e in errs: flash(e, "error")
            else:
                with db.tx() as cur:
                    cur.execute("""INSERT INTO curriculum_requirements (programme, level, academic_year, required_module_count, required_credits)
                                   VALUES (%s,%s,%s,%s,%s)
                                   ON DUPLICATE KEY UPDATE required_module_count=VALUES(required_module_count), required_credits=VALUES(required_credits)""",
                                (prog, int(lvl), yr, int(cnt), int(creds)))
                    audit("CURRICULUM_SAVED", "curriculum_requirements", cur.lastrowid,
                          f"{prog} L{lvl} {yr}: {cnt} modules / {creds} credits", cur=cur)
                flash(f"Curriculum requirement saved for {prog} Level {lvl} ({yr}).", "success")
            return redirect(url_for("hod.modules"))

        # ── Module creation (original logic) ───────────────────
        f = request.form
        code, title, prog = f.get("code", "").strip().upper(), f.get("title", "").strip(), f.get("programme", "").strip()
        errs = []
        if not re.fullmatch(r"[A-Z]{3}[A-Z]{2}\d{3}", code): errs.append("Module code format: 3 letters + 2 letters + 3 digits, e.g. ITLDB701")
        if not (3 <= len(title) <= 120): errs.append("Title must be 3-120 characters")
        if not f.get("credits", "").isdigit() or not (1 <= int(f["credits"]) <= 30): errs.append("Credits must be a whole number 1-30")
        if f.get("level") not in ("5", "6", "7"): errs.append("Level must be 5, 6 or 7")
        if not re.fullmatch(r"\d{4}/\d{4}", f.get("academic_year", "")): errs.append("Academic year format YYYY/YYYY")
        elif int(f["academic_year"][5:]) != int(f["academic_year"][:4]) + 1: errs.append("Academic year must be consecutive years")
        if not prog: errs.append("Programme is required")
        lec = db.q_one("SELECT id FROM users WHERE id=%s AND role='LECTURER' AND department_id=%s AND is_active=1", (f.get("lecturer_id", 0), d))
        if not lec: errs.append("Assign an active lecturer of YOUR department")
        if not errs and db.q_one("SELECT id FROM modules WHERE code=%s AND academic_year=%s", (code, f["academic_year"])): errs.append("This module code already exists for that year")
        if errs:
            for e in errs: flash(e, "error")
        else:
            with db.tx() as cur:
                cur.execute("INSERT INTO modules (code, title, credits, level, academic_year, department_id, programme, is_core, lecturer_id, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (code, title, int(f["credits"]), int(f["level"]), f["academic_year"], d, prog, 1 if f.get("is_core") else 0, lec["id"], g.user["id"]))
                audit("MODULE_CREATED", "module", cur.lastrowid, f"{code} assigned to lecturer {lec['id']}", cur=cur)
            flash(f"Module {code} created and assigned.", "success")
            return redirect(url_for("hod.modules"))

    mods = db.q_all("SELECT m.*, u.full_name lecturer FROM modules m JOIN users u ON u.id=m.lecturer_id WHERE m.department_id=%s ORDER BY m.academic_year DESC, m.code", (d,))
    curricula = db.q_all("SELECT * FROM curriculum_requirements ORDER BY programme, level, academic_year")
    return render_template("hod/modules.html", mods=mods, lecturers=lecturers, programmes=APPROVED_PROGRAMMES, curricula=curricula)


@bp.route("/modules/<int:mid>/assign", methods=["POST"])
@role_required("HOD")
def assign(mid):
    m = _dept_module(mid)
    lec = db.q_one("SELECT id FROM users WHERE id=%s AND role='LECTURER' AND department_id=%s AND is_active=1", (request.form.get("lecturer_id", 0), g.user["department_id"]))
    if not lec:
        flash("Choose an active lecturer from your department.", "error")
    else:
        with db.tx() as cur:
            cur.execute("UPDATE modules SET lecturer_id=%s WHERE id=%s", (lec["id"], mid))
            audit("MODULE_REASSIGNED", "module", mid, f"{m['code']} -> lecturer {lec['id']}", cur=cur)
        flash("Lecturer assignment updated.", "success")
    return redirect(url_for("hod.modules"))


@bp.route("/review/<int:mid>")
@role_required("HOD")
def review(mid):
    m = _dept_module(mid)
    rows = db.q_all("""SELECT r.id result_id, s.student_code, r.cat_mark, r.sa_mark, r.final_mark, r.status, r.return_reason, r.submitted_at, r.forwarded_at
                       FROM enrollments e JOIN students s ON s.id=e.student_id JOIN results r ON r.enrollment_id=e.id
                       WHERE e.module_id=%s ORDER BY s.student_code""", (mid,))
    return render_template("hod/review.html", m=m, rows=rows)


@bp.route("/review/<int:mid>/decide", methods=["POST"])
@role_required("HOD")
def decide(mid):
    m = _dept_module(mid)
    action = request.form.get("action")
    ids = [int(x) for x in request.form.getlist("result_id") if x.isdigit()]
    note = request.form.get("note", "").strip()
    if not ids:
        flash("Select at least one result.", "error"); return redirect(url_for("hod.review", mid=mid))
    # only results that really belong to THIS module (and therefore this department) are considered
    rows = db.q_all("""SELECT r.id, r.status, r.cat_mark, r.sa_mark, r.final_mark, e.student_id, s.student_code
                       FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN students s ON s.id=e.student_id
                       WHERE e.module_id=%s AND r.id IN ({})""".format(",".join(["%s"] * len(ids))), [mid] + ids)
    if len(rows) != len(ids):
        audit("ACCESS_DENIED", "module", mid, "HoD posted result ids that do not belong to the module"); abort(403)
    year = m["academic_year"]
    if action == "forward":
        if not request.form.get("verified"):
            flash("Tick the box confirming you verified the marks against the official mark sheets.", "error"); return redirect(url_for("hod.review", mid=mid))
        bad = [r["student_code"] + f" ({r['status']})" for r in rows if r["status"] != "SUBMITTED"]
        if bad:
            flash("Only SUBMITTED marks can be forwarded. Not allowed for: " + ", ".join(bad), "error"); audit("FORWARD_REJECTED", "module", mid, "non-submitted marks selected: " + ", ".join(bad)[:300]); return redirect(url_for("hod.review", mid=mid))
        bad = [r["student_code"] for r in rows if r["cat_mark"] is None or r["sa_mark"] is None or r["final_mark"] is None]
        if bad:
            flash("Incomplete marks cannot be forwarded: " + ", ".join(bad), "error"); return redirect(url_for("hod.review", mid=mid))
        with db.tx() as cur:
            for r in rows:
                cur.execute("UPDATE results SET status='FORWARDED', verified_by=%s, forwarded_at=NOW(), return_reason=NULL, version=version+1 WHERE id=%s", (g.user["id"], r["id"]))
                cur.execute("INSERT INTO result_history (result_id, changed_by, old_status, new_status, reason, old_cat, old_sa, new_cat, new_sa) VALUES (%s,%s,'SUBMITTED','FORWARDED',%s,%s,%s,%s,%s)",
                            (r["id"], g.user["id"], note[:255] or "verified against official mark sheet", r["cat_mark"], r["sa_mark"], r["cat_mark"], r["sa_mark"]))
            audit("MARKS_FORWARDED", "module", mid, f"{m['code']}: {len(rows)} result(s) forwarded to Registrar AND Administrator by {g.user['username']}", cur=cur)
        flash(f"{len(rows)} result(s) forwarded to the Registrar and the Administrator.", "success")
    elif action == "return":
        if len(note) < 5:
            flash("A reason (min. 5 characters) is mandatory when returning marks.", "error"); return redirect(url_for("hod.review", mid=mid))
        bad = [r["student_code"] + f" ({r['status']})" for r in rows if r["status"] not in ("SUBMITTED", "FORWARDED")]
        if bad:
            flash("Only SUBMITTED or FORWARDED marks can be returned. Not allowed for: " + ", ".join(bad), "error"); return redirect(url_for("hod.review", mid=mid))
        with db.tx() as cur:
            stale = 0
            for r in rows:
                cur.execute("UPDATE results SET status='RETURNED', return_reason=%s, verified_by=NULL, forwarded_at=NULL, version=version+1 WHERE id=%s", (note[:255], r["id"]))
                cur.execute("INSERT INTO result_history (result_id, changed_by, old_status, new_status, reason, old_cat, old_sa, new_cat, new_sa) VALUES (%s,%s,%s,'RETURNED',%s,%s,%s,%s,%s)",
                            (r["id"], g.user["id"], r["status"], note[:255], r["cat_mark"], r["sa_mark"], r["cat_mark"], r["sa_mark"]))
                stale += services.invalidate_predictions(cur, r["student_id"], year, f"marks for {m['code']} returned by HoD")
            audit("MARKS_RETURNED", "module", mid, f"{m['code']}: {len(rows)} returned; reason: {note[:200]}; {stale} prediction(s) invalidated", cur=cur)
        flash(f"{len(rows)} result(s) returned to the lecturer for correction." + (f" {stale} earlier prediction(s) marked STALE." if stale else ""), "success")
    else:
        flash("Unknown action.", "error")
    return redirect(url_for("hod.review", mid=mid))
