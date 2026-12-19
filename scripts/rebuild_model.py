"""Rebuild the saved model artifact using installed scikit-learn version.

Reads the raw training tables from student_promotion_lo2_lab, applies the same
cleaning/feature extraction used by the notebook, then retrains and saves
artifacts/student_promotion_pipeline.joblib + _metadata.json.

Usage:
    python scripts/rebuild_model.py
"""
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
from sklearn.model_selection import StratifiedShuffleSplit

load_dotenv(ROOT / ".env")

from promotion_ml import training, cleaning
from promotion_ml.pipeline import build_pipeline
from promotion_ml.schema import RAW_FEATURES, LABELS, IMPUTABLE_RAW

ARTIFACTS = ROOT / "artifacts"
OUT_PATH = ARTIFACTS / "student_promotion_pipeline.joblib"


def load_and_clean_raw():
    """Load raw training tables, clean them, and produce a DataFrame with RAW_FEATURES + label + student_id."""
    import pymysql
    conn = pymysql.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )
    cur = conn.cursor()
    cur.execute("SELECT * FROM student_year_raw")
    rows = cur.fetchall()
    conn.close()

    records = []
    skipped = 0
    for row in rows:
        # --- mandatory fields ---
        sid, s_st = cleaning.normalise_student_id(row.get("student_id"))
        if s_st in ("missing", "malformed"):
            skipped += 1; continue

        yr, y_st = cleaning.normalise_year(row.get("academic_year"))
        if y_st in ("missing", "malformed", "reversed_or_invalid"):
            skipped += 1; continue

        prog, p_st = cleaning.normalise_programme(row.get("programme"))
        if prog is None:
            skipped += 1; continue

        lvl, l_st = cleaning.normalise_level(row.get("level"))
        if lvl is None:
            skipped += 1; continue

        label, lbl_st = cleaning.normalise_label(row.get("promotion_decision"))
        if label is None:
            skipped += 1; continue

        # --- numeric fields ---
        def num(key, lo=0, hi=None):
            v, status = cleaning.parse_number(row.get(key))
            if status in ("ok", "decimal_comma", "percent", "fraction"):
                if hi is not None and v > hi:
                    return np.nan
                if v < lo:
                    return np.nan
                return v
            return np.nan

        reg_mod = num("registered_modules", 1)
        pass_mod = num("passed_modules", 0)
        fail_mod = num("failed_modules", 0)
        reg_cred = num("registered_credits", 1)
        earn_cred = num("earned_credits", 0)
        core_fail = num("core_modules_failed", 0)
        reassess = num("reassessment_modules", 0)
        prev_rep = num("previous_repeats", 0)
        sem1 = num("semester_1_avg", 0, 100)
        sem2 = num("semester_2_avg", 0, 100)
        att = num("attendance", 0, 100)

        # Mandatory count fields must be present (not imputable)
        # Imputable: semester_1_avg, semester_2_avg, attendance
        # Also treat reassessment_modules and previous_repeats as imputable with 0 default
        if any(np.isnan(x) for x in [reg_mod, pass_mod, fail_mod, reg_cred, earn_cred, core_fail]):
            skipped += 1; continue

        # Cross-field: passed + failed == registered
        if abs(pass_mod + fail_mod - reg_mod) > 0.5:
            skipped += 1; continue

        # Convert mandatory int fields
        try:
            reg_mod = int(round(reg_mod))
            pass_mod = int(round(pass_mod))
            fail_mod = int(round(fail_mod))
            reg_cred = int(round(reg_cred))
            earn_cred = int(round(earn_cred))
            core_fail = int(round(core_fail))
        except Exception:
            skipped += 1; continue

        # reassessment_modules and previous_repeats: default to 0 if missing (imputable-safe for training)
        reassess_val = int(round(reassess)) if not np.isnan(reassess) else 0
        prev_rep_val = int(round(prev_rep)) if not np.isnan(prev_rep) else 0

        records.append({
            "student_id": sid,
            "programme": prog,
            "level": lvl,
            "semester_1_avg": sem1,          # may be NaN -> imputed in CV folds
            "semester_2_avg": sem2,          # may be NaN -> imputed in CV folds
            "registered_modules": reg_mod,
            "passed_modules": pass_mod,
            "failed_modules": fail_mod,
            "registered_credits": reg_cred,
            "earned_credits": earn_cred,
            "attendance": att,               # may be NaN -> imputed in CV folds
            "core_modules_failed": core_fail,
            "reassessment_modules": reassess_val,
            "previous_repeats": prev_rep_val,
            "label": label,
        })

    df = pd.DataFrame(records)
    # Drop exact duplicates (same student_id + same year)
    df = df.drop_duplicates(subset=["student_id"]).reset_index(drop=True)
    print(f"Cleaned: {len(df)} usable rows, {skipped} skipped")
    return df


def main():
    best = json.loads((ARTIFACTS / "best_params.json").read_text())
    print(f"Algorithm: {best['algorithm']}, params: {best['params']}")

    df = load_and_clean_raw()
    print("Label counts:", dict(df["label"].value_counts()))

    nan_counts = {c: int(df[c].isnull().sum()) for c in IMPUTABLE_RAW if c in df.columns}
    print(f"NaN in imputable cols: {nan_counts} (imputed inside pipeline CV folds)")

    # Student-grouped split
    try:
        train_df, test_df = training.holdout_split(df)
        print(f"Grouped split: {len(train_df)} train / {len(test_df)} test")
    except Exception as e:
        print(f"Grouped split failed ({e}); using stratified random split")
        sss = StratifiedShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
        tr, te = next(sss.split(df, df["label"]))
        train_df, test_df = df.iloc[tr].reset_index(drop=True), df.iloc[te].reset_index(drop=True)

    pipe = build_pipeline(training.make_estimator(best["algorithm"], best["params"]))
    pipe.fit(train_df[RAW_FEATURES], train_df["label"])

    pred = pipe.predict(test_df[RAW_FEATURES])
    y = test_df["label"]
    metrics = {
        "accuracy": float(accuracy_score(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)),
        "macro_f1": float(f1_score(y, pred, average="macro", labels=LABELS, zero_division=0)),
        "weighted_f1": float(f1_score(y, pred, average="weighted", labels=LABELS, zero_division=0)),
        "n_test": int(len(y)),
        "class_support": {lbl: int((y == lbl).sum()) for lbl in LABELS},
    }
    print("Hold-out:", {k: round(v, 4) if isinstance(v, float) else v for k, v in metrics.items()})

    # Load cv_summary from existing metadata if available
    meta_existing = {}
    old_meta_path = ARTIFACTS / "student_promotion_pipeline_metadata.json"
    if old_meta_path.exists():
        meta_existing = json.loads(old_meta_path.read_text())

    meta = {
        "model_version": "1.0.1",
        "algorithm": best["algorithm"],
        "best_params": best["params"],
        "evaluation_date": date.today().isoformat(),
        "test_metrics": metrics,
        "cv_summary": meta_existing.get("cv_summary", []),
        "selection_rule": meta_existing.get("selection_rule", "simplest model within 1 SE of best CV macro-F1"),
        "training_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "training_class_counts": {lbl: int((train_df["label"] == lbl).sum()) for lbl in LABELS},
        "training_feature_stats": training.feature_stats(train_df),
        "random_state": best.get("random_state", 42),
        "score_semantics": (
            "SVC has no predict_proba: scores = softmax(decision_function). NOT calibrated probabilities."
            if best["algorithm"] == "SVC_rbf"
            else "Scores are model outputs, NOT calibrated probabilities."
        ),
        "training_database": os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab"),
        "training_data_fingerprint": "rebuilt_from_raw_tables",
    }

    meta_path, meta = training.export_artifact(pipe, meta, OUT_PATH)
    print(f"\nSaved: {OUT_PATH}")
    print(f"Metadata: {meta_path}")
    print(f"SHA256: {meta['artifact_sha256']}")
    print("\nDone — restart the Flask app to load the rebuilt model.")


if __name__ == "__main__":
    main()
