"""Business rules: mark validation, prediction eligibility, prediction governance, staleness, drift."""
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation

from flask import current_app

from . import db
from .security import audit
from promotion_ml.schema import RAW_FEATURES, ENGINEERED, LABELS, APPROVED_PROGRAMMES


# =============================================================== marks
def parse_mark(raw, maximum, name):
    """Strict: blank -> (None, None); otherwise a number within [0, maximum]. No silent coercion."""
    if raw is None or str(raw).strip() == "":
        return None, None
    s = str(raw).strip()
    if not re.fullmatch(r"\d{1,3}(\.\d{1,2})?", s):
        return None, f"{name} must be a number (e.g. 27.5), got '{s}'"
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None, f"{name} is not a valid number"
    if d < 0 or d > maximum:
        return None, f"{name} must be between 0 and {maximum} (got {d})"
    return d, None


def invalidate_predictions(cur, student_id, year, reason):
    """Any change to marks / registrations / summaries makes earlier recommendations STALE (and unpublishes)."""
    cur.execute("SELECT id FROM predictions WHERE student_id=%s AND academic_year=%s AND status IN "
                "('PREDICTED','CONFIRMED','RETURNED','APPROVED','PUBLISHED')", (student_id, year))
    ids = [r["id"] for r in cur.fetchall()]
    if ids:
        cur.execute("UPDATE predictions SET status='STALE', published=0, stale_reason=%s WHERE student_id=%s AND academic_year=%s "
                    "AND status IN ('PREDICTED','CONFIRMED','RETURNED','APPROVED','PUBLISHED')", (reason[:255], student_id, year))
        audit("PREDICTIONS_STALE", "student", student_id, f"{len(ids)} prediction(s) invalidated: {reason}", cur=cur)
    return len(ids)


# =============================================================== eligibility / input assembly
def assemble_inputs(student_id, year=None):
    """Build the model input from VERIFIED deployment data. Returns (inputs|None, marks_snapshot, errors).
    Never fabricates or imputes a value: anything missing/unverified is reported as an error."""
    year = year or current_app.config["ACADEMIC_YEAR"]
    pass_mark = current_app.config["PASS_MARK"]
    errors = []
    st = db.q_one("SELECT s.id, s.student_code, s.programme, s.level, s.department_id FROM students s WHERE s.id=%s", (student_id,))
    if not st:
        return None, [], ["Student not found"]
    summ = db.q_one("SELECT * FROM semester_summaries WHERE student_id=%s AND academic_year=%s", (student_id, year))
    need = ["semester_1_avg", "semester_2_avg", "attendance", "reassessment_modules", "previous_repeats"]
    if not summ:
        errors.append(f"No validated semester summary for {year}: semester_1_avg, semester_2_avg, attendance, "
                      f"reassessment_modules and previous_repeats are all missing - the Registrar must enter the real values")
    else:
        for k in need:
            if summ[k] is None:
                errors.append(f"Missing {k} in the semester summary - the Registrar must correct the source record (the system never estimates it)")
    rows = db.q_all("""SELECT e.id enr_id, m.id module_id, m.code, m.title, m.credits, m.is_core, m.programme, m.level,
                              r.id result_id, r.cat_mark, r.sa_mark, r.final_mark, r.status, r.version
                       FROM enrollments e JOIN modules m ON m.id=e.module_id LEFT JOIN results r ON r.enrollment_id=e.id
                       WHERE e.student_id=%s AND m.academic_year=%s ORDER BY m.code""", (student_id, year))
    if not rows:
        errors.append(f"Student has no module registrations for {year}")
    curr = db.q_one("SELECT * FROM curriculum_requirements WHERE programme=%s AND level=%s AND academic_year=%s",
                    (st["programme"], st["level"], year))
    if not curr:
        errors.append("No approved curriculum is defined for this programme/level/year")
    else:
        core = db.q_all("SELECT id, code FROM modules WHERE programme=%s AND level=%s AND academic_year=%s AND is_core=1",
                        (st["programme"], st["level"], year))
        enrolled = {r["module_id"] for r in rows}
        missing_core = [c["code"] for c in core if c["id"] not in enrolled]
        if missing_core:
            errors.append("Student has not registered for ALL compulsory modules of the approved curriculum; missing: " + ", ".join(missing_core))
        if len(rows) != curr["required_module_count"] or sum(r["credits"] for r in rows) != curr["required_credits"]:
            errors.append(f"Registration is incomplete: {len(rows)} module(s)/{sum(r['credits'] for r in rows)} credits registered, "
                          f"the approved curriculum requires {curr['required_module_count']} modules/{curr['required_credits']} credits")
    snapshot, passed, failed, core_failed, earned = [], 0, 0, 0, 0
    for r in rows:
        tag = f"Module {r['code']}"
        if r["programme"] != st["programme"] or r["level"] != st["level"]:
            errors.append(f"{tag}: module does not belong to the student's programme/level")
        if r["result_id"] is None:
            errors.append(f"{tag}: no marks recorded"); continue
        if r["status"] != "FORWARDED":
            errors.append(f"{tag}: marks are {r['status']} - only HoD-FORWARDED marks may be used"); continue
        cat, sa, fin = r["cat_mark"], r["sa_mark"], r["final_mark"]
        if cat is None or sa is None or fin is None:
            errors.append(f"{tag}: CAT/SA/final mark incomplete"); continue
        if not (0 <= cat <= 40) or not (0 <= sa <= 60) or abs(fin - (cat + sa)) > Decimal("0.005"):
            errors.append(f"{tag}: invalid or inconsistent marks (CAT {cat}, SA {sa}, final {fin}) - verify and correct the source record"); continue
        ok = float(fin) >= pass_mark
        passed += ok; failed += (not ok); core_failed += (r["is_core"] and not ok); earned += r["credits"] if ok else 0
        snapshot.append({"code": r["code"], "credits": r["credits"], "core": int(r["is_core"]), "cat": float(cat), "sa": float(sa),
                         "final": float(fin), "result_id": r["result_id"], "version": r["version"]})
    if errors:
        return None, snapshot, errors
    inputs = {"programme": st["programme"], "level": int(st["level"]),
              "semester_1_avg": float(summ["semester_1_avg"]), "semester_2_avg": float(summ["semester_2_avg"]),
              "registered_modules": len(rows), "passed_modules": passed, "failed_modules": failed,
              "registered_credits": int(sum(r["credits"] for r in rows)), "earned_credits": int(earned),
              "attendance": float(summ["attendance"]), "core_modules_failed": int(core_failed),
              "reassessment_modules": int(summ["reassessment_modules"]), "previous_repeats": int(summ["previous_repeats"])}
    return inputs, snapshot, []


def snapshot_hash(inputs, marks):
    blob = json.dumps({"inputs": inputs, "marks": sorted(marks, key=lambda m: m["code"])}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def get_model():
    """Returns (bundle|None, error|None)."""
    ext = current_app.extensions
    return ext.get("model_bundle"), ext.get("model_error")


# =============================================================== running predictions
def run_prediction(student_id, user, year=None):
    """Single-student prediction. Returns dict(ok, prediction_id|None, reasons[])."""
    year = year or current_app.config["ACADEMIC_YEAR"]
    bundle, merr = get_model()
    if bundle is None:
        audit("PREDICTION_BLOCKED", "student", student_id, f"model unavailable: {merr}")
        return {"ok": False, "prediction_id": None, "reasons": [f"The ML model is unavailable: {merr}"]}
    inputs, marks, errors = assemble_inputs(student_id, year)
    if errors:
        audit("PREDICTION_BLOCKED", "student", student_id, "; ".join(errors)[:480])
        return {"ok": False, "prediction_id": None, "reasons": errors}
    res = bundle.score_records([inputs])[0]
    if res["status"] != "SCORED":
        audit("PREDICTION_BLOCKED", "student", student_id, "; ".join(res["reasons"])[:480])
        return {"ok": False, "prediction_id": None, "reasons": res["reasons"]}
    h = snapshot_hash(inputs, marks)
    with db.tx() as cur:
        cur.execute("UPDATE predictions SET status='STALE', stale_reason='superseded by a newer prediction run' "
                    "WHERE student_id=%s AND academic_year=%s AND status IN ('PREDICTED','CONFIRMED','RETURNED','APPROVED')", (student_id, year))
        cur.execute("""INSERT INTO predictions (student_id, academic_year, model_version, model_sha256, input_snapshot, input_hash,
                       engineered_snapshot, predicted_label, scores, run_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (student_id, year, bundle.version, bundle.metadata["artifact_sha256"],
                     json.dumps({"inputs": inputs, "marks": marks}), h, json.dumps(res["engineered"]),
                     res["predicted_label"], json.dumps(res["scores"]), user["id"]))
        pid = cur.lastrowid
        audit("PREDICTION_RUN", "prediction", pid, f"student {student_id} -> {res['predicted_label']} (model {bundle.version})", cur=cur)
    return {"ok": True, "prediction_id": pid, "reasons": [], "label": res["predicted_label"]}


def run_batch(student_ids, user, year=None):
    out = []
    for sid in student_ids:
        s = db.q_one("SELECT student_code FROM students WHERE id=%s", (sid,))
        r = run_prediction(sid, user, year)
        out.append({"student_id": sid, "student_code": s["student_code"] if s else str(sid), **r})
    return out


def prediction_is_fresh(pred):
    """Re-assemble the live inputs and compare hashes; anything different => the recommendation is stale."""
    inputs, marks, errors = assemble_inputs(pred["student_id"], pred["academic_year"])
    if errors:
        return False, "live data no longer complete/verified: " + errors[0]
    if snapshot_hash(inputs, marks) != pred["input_hash"]:
        return False, "underlying marks, registrations or summary changed since the prediction was run"
    return True, None


# =============================================================== drift monitoring (advisory)
def drift_report():
    bundle, _ = get_model()
    if bundle is None or "training_feature_stats" not in bundle.metadata:
        return None
    ref = bundle.metadata["training_feature_stats"]
    preds = db.q_all("SELECT input_snapshot, predicted_label FROM predictions WHERE status <> 'STALE' OR stale_reason IS NOT NULL")
    if len(preds) < 5:
        return {"n": len(preds), "note": "Fewer than 5 live predictions - drift statistics are not meaningful yet.", "rows": [], "labels": {}}
    import numpy as np
    live = {}
    for p in preds:
        snap = json.loads(p["input_snapshot"]) if isinstance(p["input_snapshot"], str) else p["input_snapshot"]
        for k, v in snap["inputs"].items():
            if k != "programme":
                live.setdefault(k, []).append(float(v))
    rows = []
    for k, vals in live.items():
        r = ref["numeric"].get(k)
        if not r or r["std"] == 0:
            continue
        z = (np.mean(vals) - r["mean"]) / r["std"]
        rows.append({"feature": k, "train_mean": round(r["mean"], 2), "live_mean": round(float(np.mean(vals)), 2),
                     "shift_in_train_sd": round(float(z), 2), "flag": "DRIFT?" if abs(z) > 1 else "ok"})
    labels = {}
    for p in preds:
        labels[p["predicted_label"]] = labels.get(p["predicted_label"], 0) + 1
    return {"n": len(preds), "rows": rows, "labels": labels, "train_priors": ref.get("label_share", {}), "note": None}
