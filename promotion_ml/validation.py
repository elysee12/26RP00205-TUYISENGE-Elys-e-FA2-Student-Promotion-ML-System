"""Strict validation shared by cleaning (cross-field rules), notebook samples and the web app.

Nothing here imputes or "repairs" a value. An invalid / incomplete record is reported with
meaningful reasons and the caller must show NOT_SCORED (notebook) or block (web app)."""
import math
from .schema import (RAW_FEATURES, NUMERIC_RAW, APPROVED_PROGRAMMES, VALID_LEVELS,
                     ANNUAL_TOLERANCE, TRAINING_REGISTERED_MODULES, TRAINING_REGISTERED_CREDITS)

COUNT_FIELDS = ["registered_modules", "passed_modules", "failed_modules",
                "core_modules_failed", "reassessment_modules", "previous_repeats"]


def _is_missing(v):
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and v.strip() == "")


def _to_float(v):
    if isinstance(v, bool):
        raise ValueError
    f = float(v)
    if math.isnan(f) or math.isinf(f):
        raise ValueError
    return f


def cross_field_issues(r: dict) -> list:
    """Business-rule contradictions among ALREADY NUMERIC values (missing values are skipped)."""
    g = lambda k: r.get(k)
    ok = lambda k: not _is_missing(g(k))
    out = []
    for k in COUNT_FIELDS:
        if ok(k) and (g(k) < 0 or float(g(k)) != int(g(k))):
            out.append(f"{k} must be a non-negative whole number (got {g(k)})")
    if ok("registered_modules") and g("registered_modules") <= 0:
        out.append("registered_modules must be greater than 0")
    if ok("registered_modules") and ok("passed_modules") and ok("failed_modules"):
        if g("passed_modules") + g("failed_modules") != g("registered_modules"):
            out.append("passed_modules + failed_modules does not equal registered_modules")
    if ok("failed_modules") and ok("core_modules_failed") and g("core_modules_failed") > g("failed_modules"):
        out.append("core_modules_failed exceeds failed_modules")
    if ok("registered_modules") and ok("reassessment_modules") and g("reassessment_modules") > g("registered_modules"):
        out.append("reassessment_modules exceeds registered_modules")
    if ok("registered_credits") and g("registered_credits") <= 0:
        out.append("registered_credits must be greater than 0 (missing/invalid credit count)")
    if ok("earned_credits") and g("earned_credits") < 0:
        out.append("earned_credits is negative")
    if ok("registered_credits") and ok("earned_credits") and g("earned_credits") > g("registered_credits"):
        out.append("earned_credits exceeds registered_credits")
    if all(ok(k) for k in ("registered_credits", "registered_modules", "passed_modules", "earned_credits")) \
            and g("registered_modules") > 0:
        per = g("registered_credits") / g("registered_modules")
        if abs(g("earned_credits") - g("passed_modules") * per) > 1e-6:
            out.append("earned_credits is inconsistent with passed_modules x credits per module")
    for k in ("semester_1_avg", "semester_2_avg", "attendance"):
        if ok(k) and not (0 <= g(k) <= 100):
            out.append(f"{k} outside 0-100 (got {g(k)})")
    return out


def validate_record(rec: dict):
    """Validate ONE student record for scoring. Returns (is_valid, reasons, cleaned_dict)."""
    reasons, cleaned = [], {}
    for k in RAW_FEATURES:
        v = rec.get(k)
        if _is_missing(v):
            reasons.append(f"Missing mandatory field: {k}")
            continue
        if k == "programme":
            p = str(v).strip()
            if p not in APPROVED_PROGRAMMES:
                reasons.append(f"programme '{p}' is not in the training dictionary "
                               f"(out-of-distribution) - model cannot score it")
            cleaned[k] = p
        else:
            try:
                cleaned[k] = _to_float(v)
            except (ValueError, TypeError):
                reasons.append(f"{k} is not a valid number (got {v!r})")
    if "level" in cleaned and int(cleaned["level"]) not in VALID_LEVELS:
        reasons.append(f"level must be one of {VALID_LEVELS}")
    if not reasons:
        reasons += cross_field_issues(cleaned)
    if not reasons and (cleaned["registered_modules"] != TRAINING_REGISTERED_MODULES
                        or cleaned["registered_credits"] != TRAINING_REGISTERED_CREDITS):
        reasons.append(f"curriculum structure outside training distribution: model was trained on full years of "
                       f"{TRAINING_REGISTERED_MODULES} modules / {TRAINING_REGISTERED_CREDITS} credits "
                       f"(got {cleaned['registered_modules']:.0f} modules / {cleaned['registered_credits']:.0f} credits) - "
                       f"complete the registration/verification of the full curriculum first")
    ann = rec.get("annual_avg")
    if not reasons and not _is_missing(ann):
        try:
            a = _to_float(ann)
            mean = (cleaned["semester_1_avg"] + cleaned["semester_2_avg"]) / 2
            if abs(a - mean) > ANNUAL_TOLERANCE:
                reasons.append(f"annual_avg {a} contradicts the semester averages (mean {mean:.1f})")
        except (ValueError, TypeError):
            reasons.append(f"annual_avg is not a valid number (got {ann!r})")
    return (len(reasons) == 0), reasons, cleaned
