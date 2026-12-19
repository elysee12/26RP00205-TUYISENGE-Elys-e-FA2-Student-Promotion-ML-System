"""Forwarded-marks screens and the prediction governance workflow (run -> Registrar confirms -> Admin approves)."""
import json

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from . import db, services
from .security import audit, role_required
from promotion_ml.schema import LABELS, ENGINEERED

bp = Blueprint("workflow", __name__)


def _as_json(v):
    return json.loads(v) if isinstance(v, str) else v


@bp.route("/marks/forwarded")
@role_required("ADMIN", "REGISTRAR")
def forwarded():
    mod = request.args.get("module", type=int); q = request.args.get("q", "").strip()
    where, args = ["r.status='FORWARDED'", "m.academic_year=%s"], [current_app.config["ACADEMIC_YEAR"]]
    if mod: where.append("m.id=%s"); args.append(mod)
    if q: where.append("s.student_code LIKE %s"); args.append(f"%{q}%")
    w = " AND ".join(where)
    page_no = int(request.args.get("page", 1) or 1); size = current_app.config["PAGE_SIZE"]
    total = db.q_one(f"SELECT COUNT(*) n FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id JOIN students s ON s.id=e.student_id WHERE {w}", args)["n"]
    pages = max(1, -(-total // size)); page_no = min(max(page_no, 1), pages)
    rows = db.q_all(f"""SELECT s.student_code, m.code, m.title, r.cat_mark, r.sa_mark, r.final_mark, r.forwarded_at, u.full_name verified_by
                        FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id JOIN students s ON s.id=e.student_id
                        LEFT JOIN users u ON u.id=r.verified_by WHERE {w} ORDER BY s.student_code, m.code LIMIT %s OFFSET %s""", args + [size, (page_no - 1) * size])
    mods = db.q_all("SELECT id, code, title FROM modules WHERE academic_year=%s ORDER BY code", (current_app.config["ACADEMIC_YEAR"],))
    return render_template("workflow/forwarded.html", page={"rows": rows, "page": page_no, "pages": pages, "total": total}, mods=mods, mod=mod, q=q)


@bp.route("/predictions")
@role_required("ADMIN", "REGISTRAR")
def predictions():
    st = request.args.get("status", "")
    where, args = "1=1", []
    if st in ("PREDICTED", "CONFIRMED", "RETURNED", "PUBLISHED", "STALE"): where, args = "p.status=%s", [st]
    page_no = int(request.args.get("page", 1) or 1); size = current_app.config["PAGE_SIZE"]
    total = db.q_one(f"SELECT COUNT(*) n FROM predictions p WHERE {where}", args)["n"]
    pages = max(1, -(-total // size)); page_no = min(max(page_no, 1), pages)
    rows = db.q_all(f"""SELECT p.id, s.student_code, p.academic_year, p.predicted_label, p.status, p.run_at, p.model_version, p.official_decision, ur.username run_by
                        FROM predictions p JOIN students s ON s.id=p.student_id JOIN users ur ON ur.id=p.run_by WHERE {where} ORDER BY p.id DESC LIMIT %s OFFSET %s""", args + [size, (page_no - 1) * size])
    return render_template("workflow/predictions.html", page={"rows": rows, "page": page_no, "pages": pages, "total": total}, st=st)


@bp.route("/predictions/run", methods=["GET", "POST"])
@role_required("ADMIN", "REGISTRAR")
def run():
    y = current_app.config["ACADEMIC_YEAR"]
    if request.method == "POST":
        ids = [int(x) for x in request.form.getlist("student_id") if x.isdigit()]
        if not ids:
            flash("Select at least one student.", "error"); return redirect(url_for("workflow.run"))
        results = services.run_batch(ids, g.user, y)
        ok = sum(r["ok"] for r in results)
        flash(f"{ok} prediction(s) created, {len(results) - ok} blocked.", "success" if ok else "warning")
        return render_template("workflow/run_result.html", results=results)

    # Filters from query string
    f_prog   = request.args.get("programme", "").strip()
    f_dept   = request.args.get("department", type=int)
    f_code   = request.args.get("q", "").strip()
    f_ready  = request.args.get("ready", "ready")   # "ready" | "blocked" | "all"

    # Build student list with eligibility check
    where_parts = ["1=1"]
    args = []
    if f_prog:
        where_parts.append("s.programme=%s"); args.append(f_prog)
    if f_dept:
        where_parts.append("s.department_id=%s"); args.append(f_dept)
    if f_code:
        where_parts.append("s.student_code LIKE %s"); args.append(f"%{f_code}%")
    w = " AND ".join(where_parts)

    all_studs = db.q_all(
        f"SELECT s.id, s.student_code, s.programme, s.level, d.name dept "
        f"FROM students s JOIN departments d ON d.id=s.department_id "
        f"WHERE {w} ORDER BY s.student_code",
        args
    )

    studs = []
    for s in all_studs:
        _, _, errs = services.assemble_inputs(s["id"], y)
        s["ready"]  = not errs
        s["issues"] = errs
        p = db.q_one(
            "SELECT status FROM predictions WHERE student_id=%s AND academic_year=%s ORDER BY id DESC LIMIT 1",
            (s["id"], y)
        )
        s["last"] = p["status"] if p else "—"

    # Apply readiness filter AFTER assessment (can't do in SQL)
    if f_ready == "ready":
        studs = [s for s in all_studs if s["ready"]]
    elif f_ready == "blocked":
        studs = [s for s in all_studs if not s["ready"]]
    else:
        studs = all_studs

    # Dropdown data for filters
    programmes = db.q_all(
        "SELECT DISTINCT programme FROM students ORDER BY programme"
    )
    depts = db.q_all("SELECT id, name FROM departments ORDER BY name")
    counts = {
        "total":   len(all_studs),
        "ready":   sum(1 for s in all_studs if s["ready"]),
        "blocked": sum(1 for s in all_studs if not s["ready"]),
    }

    return render_template(
        "workflow/run.html",
        studs=studs, counts=counts,
        programmes=programmes, depts=depts,
        f_prog=f_prog, f_dept=f_dept, f_code=f_code, f_ready=f_ready
    )


def _load(pid):
    p = db.q_one("SELECT p.*, s.student_code, s.programme, s.level, ur.full_name run_by_name, uc.full_name confirmed_by_name, ua.full_name approved_by_name "
                 "FROM predictions p JOIN students s ON s.id=p.student_id JOIN users ur ON ur.id=p.run_by "
                 "LEFT JOIN users uc ON uc.id=p.confirmed_by LEFT JOIN users ua ON ua.id=p.approved_by WHERE p.id=%s", (pid,))
    if not p: abort(404)
    for k in ("input_snapshot", "scores", "engineered_snapshot"): p[k] = _as_json(p[k])
    return p


@bp.route("/predictions/<int:pid>")
@role_required("ADMIN", "REGISTRAR")
def detail(pid):
    p = _load(pid)
    reviews = db.q_all("SELECT r.*, u.full_name FROM reviews r JOIN users u ON u.id=r.reviewer_id WHERE r.prediction_id=%s ORDER BY r.id", (pid,))
    return render_template("workflow/detail.html", p=p, reviews=reviews, labels=LABELS, engineered=ENGINEERED)


def _fresh_or_flag(p):
    """Confirm/approve only against CURRENT verified data; otherwise mark STALE and refuse."""
    ok, why = services.prediction_is_fresh(p)
    if not ok:
        with db.tx() as cur:
            cur.execute("UPDATE predictions SET status='STALE', published=0, stale_reason=%s WHERE id=%s", (why[:255], p["id"]))
            audit("PREDICTION_STALE", "prediction", p["id"], why, cur=cur)
        flash(f"This prediction is STALE ({why}). Re-run the prediction and review again.", "error")
    return ok


@bp.route("/predictions/<int:pid>/confirm", methods=["POST"])
@role_required("REGISTRAR")
def confirm(pid):
    p = _load(pid); note = request.form.get("note", "").strip()
    if p["status"] != "PREDICTED":
        flash(f"Only a PREDICTED (fresh) recommendation can be confirmed; current status: {p['status']}.", "error")
    elif len(note) < 10:
        flash("Verification evidence is required (min. 10 characters): what did you check against the official regulations/mark sheets?", "error")
    elif _fresh_or_flag(p):
        with db.tx() as cur:
            cur.execute("UPDATE predictions SET status='CONFIRMED', confirmed_by=%s, confirmed_at=NOW(), registrar_note=%s WHERE id=%s AND status='PREDICTED'", (g.user["id"], note[:500], pid))
            cur.execute("INSERT INTO reviews (prediction_id, reviewer_id, reviewer_role, action, note) VALUES (%s,%s,'REGISTRAR','CONFIRM',%s)", (pid, g.user["id"], note[:1000]))
            audit("PREDICTION_CONFIRMED", "prediction", pid, f"confirmed by {g.user['username']}", cur=cur)
        flash("Prediction confirmed. It now awaits Administrator approval.", "success")
    return redirect(url_for("workflow.detail", pid=pid))


@bp.route("/predictions/<int:pid>/return", methods=["POST"])
@role_required("REGISTRAR", "ADMIN")
def return_prediction(pid):
    p = _load(pid); note = request.form.get("note", "").strip(); role = g.user["role"]
    allowed = ("PREDICTED",) if role == "REGISTRAR" else ("CONFIRMED",)
    if p["status"] not in allowed:
        flash(f"A {role.title()} can only return predictions in status {allowed[0]} (current: {p['status']}).", "error")
    elif len(note) < 5:
        flash("A reason is mandatory when returning a prediction.", "error")
    else:
        with db.tx() as cur:
            cur.execute("UPDATE predictions SET status='RETURNED', stale_reason=%s WHERE id=%s", (f"returned by {role}: {note[:200]}", pid))
            cur.execute("INSERT INTO reviews (prediction_id, reviewer_id, reviewer_role, action, note) VALUES (%s,%s,%s,%s,%s)",
                        (pid, g.user["id"], role, "RETURN" if role == "REGISTRAR" else "RETURN_TO_REGISTRAR", note[:1000]))
            audit("PREDICTION_RETURNED", "prediction", pid, f"by {role}: {note[:200]}", cur=cur)
        flash("Prediction returned. It must be re-run and re-reviewed.", "success")
    return redirect(url_for("workflow.detail", pid=pid))


@bp.route("/predictions/<int:pid>/approve", methods=["POST"])
@role_required("ADMIN")
def approve(pid):
    p = _load(pid); decision = request.form.get("official_decision", ""); just = request.form.get("justification", "").strip()
    if p["status"] != "CONFIRMED" or p["confirmed_by"] is None:
        audit("APPROVE_REJECTED", "prediction", pid, f"approval refused: status {p['status']}, not Registrar-confirmed")
        flash("Approval REJECTED: only Registrar-confirmed predictions can be approved - the Administrator cannot bypass the Registrar.", "error")
    elif decision not in LABELS:
        flash("Choose the official outcome (PROMOTED, REPEAT or REVIEW).", "error")
    elif len(just) < 20:
        flash("A regulation/decision justification of at least 20 characters is required.", "error")
    elif _fresh_or_flag(p):
        with db.tx() as cur:
            cur.execute("UPDATE predictions SET status='STALE', published=0, stale_reason='superseded by a newly published decision' WHERE student_id=%s AND academic_year=%s AND status='PUBLISHED' AND id<>%s", (p["student_id"], p["academic_year"], pid))
            cur.execute("UPDATE predictions SET status='PUBLISHED', published=1, official_decision=%s, decision_justification=%s, approved_by=%s, approved_at=NOW() WHERE id=%s AND status='CONFIRMED'",
                        (decision, just[:1000], g.user["id"], pid))
            cur.execute("INSERT INTO reviews (prediction_id, reviewer_id, reviewer_role, action, note) VALUES (%s,%s,'ADMIN','APPROVE_PUBLISH',%s)", (pid, g.user["id"], f"{decision}: {just}"[:1000]))
            audit("DECISION_PUBLISHED", "prediction", pid, f"{p['student_code']} official decision {decision} (model said {p['predicted_label']})", cur=cur)
        flash(f"Decision {decision} approved and published to the student.", "success")
    return redirect(url_for("workflow.detail", pid=pid))
