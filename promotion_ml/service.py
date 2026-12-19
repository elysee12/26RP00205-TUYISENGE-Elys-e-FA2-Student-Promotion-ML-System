"""Model loading + advisory scoring service (used by the notebook AND the Flask app).

Security: a .joblib file is a pickle - loading an untrusted one can execute code. We therefore
(1) only load from a trusted local path and (2) refuse to load unless the file's SHA-256 equals
the digest recorded in the metadata that was written at export time."""
import hashlib
import json
import logging
import os
from datetime import datetime

import numpy as np
import pandas as pd

from .pipeline import assert_finite
from .schema import RAW_FEATURES, ENGINEERED, LABELS
from .validation import validate_record

log = logging.getLogger("promotion_ml")

ACTIONS = {
    "PROMOTED": "Advisory: historical pattern resembles PROMOTED. Registrar must verify marks and regulations.",
    "REPEAT": "Advisory: historical pattern resembles REPEAT. Registrar must verify marks and regulations.",
    "REVIEW": "Advisory: historical pattern resembles REVIEW. Refer for manual academic review.",
}


class ModelError(RuntimeError):
    """Meaningful, user-displayable model problem (missing artifact, wrong schema, tampering)."""


def sha256_of(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


class ModelBundle:
    def __init__(self, pipeline, metadata, path):
        self.pipeline, self.metadata, self.path = pipeline, metadata, path

    @property
    def version(self):
        return self.metadata["model_version"]

    # ---------------------------------------------------------------- scores
    def _scores(self, X):
        clf = self.pipeline.named_steps["clf"]
        Z = self.pipeline[:-1].transform(X)
        assert_finite(Z)                                    # zero NaN/Inf guarantee
        if hasattr(clf, "predict_proba"):
            s = clf.predict_proba(Z)
        else:                                               # e.g. SVM: softmax of decision scores
            d = clf.decision_function(Z)
            e = np.exp(d - d.max(axis=1, keepdims=True))
            s = e / e.sum(axis=1, keepdims=True)
        return clf.classes_, s

    def score_records(self, records):
        """records: list of dicts. Returns one dict per record - SCORED or NOT_SCORED."""
        out = []
        valid_idx, valid_rows = [], []
        for i, rec in enumerate(records):
            ok, reasons, cleaned = validate_record(rec)
            base = {"input": dict(rec), "status": "NOT_SCORED" if not ok else "SCORED",
                    "reasons": reasons, "predicted_label": None, "scores": {}, "engineered": {},
                    "action": None}
            if not ok:
                base["action"] = "NOT_SCORED - correct the original source record, then re-run."
            else:
                valid_idx.append(i)
                valid_rows.append(cleaned)
            out.append(base)
        if valid_rows:
            X = pd.DataFrame(valid_rows)[RAW_FEATURES]
            classes, S = self._scores(X)
            eng = self.pipeline[:2].transform(X)            # impute + engineer
            for j, i in enumerate(valid_idx):
                sc = {c: float(S[j, k]) for k, c in enumerate(classes)}
                lab = max(sc, key=sc.get)
                out[i]["predicted_label"] = lab
                out[i]["scores"] = sc
                out[i]["engineered"] = {c: float(eng.iloc[j][c]) for c in ENGINEERED}
                out[i]["action"] = ACTIONS[lab]
        return out


def load_bundle(model_path, metadata_path=None):
    """Load + validate. Raises ModelError with a human-readable message on any problem."""
    metadata_path = metadata_path or os.path.splitext(model_path)[0] + "_metadata.json"
    if not os.path.isfile(model_path):
        raise ModelError(f"Model artifact not found: {model_path}. Run scripts/export_model.py first.")
    if not os.path.isfile(metadata_path):
        raise ModelError(f"Model metadata not found: {metadata_path}.")
    with open(metadata_path, encoding="utf-8") as f:
        meta = json.load(f)
    if sha256_of(model_path) != meta.get("artifact_sha256"):
        raise ModelError("Model file hash does not match its metadata - refusing to load "
                         "(possible tampering or untrusted file).")
    if meta.get("feature_schema") != RAW_FEATURES:
        raise ModelError("Feature schema mismatch between model metadata and application code.")
    import joblib
    pipe = joblib.load(model_path)
    bundle = ModelBundle(pipe, meta, model_path)
    # startup self-test: a known-valid record must score without NaN/Inf
    probe = {"programme": "Information Technology", "level": 6, "semester_1_avg": 60,
             "semester_2_avg": 62, "registered_modules": 10, "passed_modules": 9,
             "failed_modules": 1, "registered_credits": 120, "earned_credits": 108,
             "attendance": 80, "core_modules_failed": 0, "reassessment_modules": 1,
             "previous_repeats": 0}
    res = bundle.score_records([probe])[0]
    if res["status"] != "SCORED":
        raise ModelError(f"Model self-test failed: {res['reasons']}")
    log.info("Model %s loaded and self-test passed", bundle.version)
    return bundle
