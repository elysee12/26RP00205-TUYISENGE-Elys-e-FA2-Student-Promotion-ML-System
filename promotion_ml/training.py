"""Reusable training helpers shared by the notebook and scripts/export_model.py (reproducibility)."""
import json
import platform
from datetime import date

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.svm import SVC

from .pipeline import RANDOM_STATE
from .schema import RAW_FEATURES, ENGINEERED, LABELS, PASS_MARK, LOW_ATTENDANCE
from .service import sha256_of

ESTIMATORS = {
    "LogisticRegression": lambda **p: LogisticRegression(max_iter=3000, random_state=RANDOM_STATE, **p),
    "SVC_rbf": lambda **p: SVC(kernel="rbf", random_state=RANDOM_STATE, **p),
    "RandomForest": lambda **p: RandomForestClassifier(random_state=RANDOM_STATE, n_jobs=1, **p),
    "ExtraTrees": lambda **p: ExtraTreesClassifier(random_state=RANDOM_STATE, n_jobs=1, **p),
    "HistGradientBoosting": lambda **p: HistGradientBoostingClassifier(random_state=RANDOM_STATE, **p),
}
COMPLEXITY_ORDER = ["LogisticRegression", "SVC_rbf", "ExtraTrees", "RandomForest", "HistGradientBoosting"]


def make_estimator(name, params=None):
    return ESTIMATORS[name](**(params or {}))


def holdout_split(df, seed=RANDOM_STATE, n_splits=5):
    """Student-grouped, label-stratified hold-out (~20 %). All rows of one student stay together."""
    sgkf = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    tr, te = next(sgkf.split(df, df["label"], groups=df["student_id"]))
    assert set(df.iloc[tr].student_id).isdisjoint(df.iloc[te].student_id)
    return df.iloc[tr].reset_index(drop=True), df.iloc[te].reset_index(drop=True)


def export_artifact(pipe, metadata, model_path):
    """Persist pipeline with joblib + metadata JSON (incl. SHA-256 so the app can refuse tampered files)."""
    model_path = str(model_path)
    joblib.dump(pipe, model_path, compress=3)
    metadata = dict(metadata)
    metadata.update({
        "feature_schema": RAW_FEATURES, "engineered_features": ENGINEERED, "labels": LABELS,
        "sklearn_version": sklearn.__version__, "python_version": platform.python_version(),
        "export_date": date.today().isoformat(), "artifact_sha256": sha256_of(model_path),
        "working_thresholds": {"pass_mark": PASS_MARK, "low_attendance": LOW_ATTENDANCE},
        "disclaimer": "Advisory output trained on SYNTHETIC historical labels; scores are not calibrated "
                      "probabilities and are not institutional decisions.",
    })
    meta_path = model_path.rsplit(".", 1)[0] + "_metadata.json"
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2, default=str)
    return meta_path, metadata


def feature_stats(train_df):
    """Reference statistics stored in the model metadata for drift monitoring in production."""
    from .schema import NUMERIC_RAW
    num = {c: {"mean": float(train_df[c].mean()), "std": float(train_df[c].std(ddof=0))} for c in NUMERIC_RAW}
    share = train_df["label"].value_counts(normalize=True).round(4).to_dict()
    return {"numeric": num, "label_share": share, "n": int(len(train_df))}
