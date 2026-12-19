"""Reproducible model export (retraining procedure - run OFFLINE, never inside the web application).

Reads the CLEAN table `model_features_clean` from the TRAINING database, re-creates the exact
student-grouped hold-out split, fits the pipeline with the best hyper-parameters found by the notebook
(artifacts/best_params.json), evaluates once on the hold-out set and writes
artifacts/student_promotion_pipeline.joblib + *_metadata.json (SHA-256 included)."""
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pandas as pd
from dotenv import load_dotenv
from sklearn.metrics import accuracy_score, balanced_accuracy_score, f1_score
from sqlalchemy import create_engine

from promotion_ml import training
from promotion_ml.pipeline import build_pipeline
from promotion_ml.schema import RAW_FEATURES, LABELS

load_dotenv(ROOT / ".env")


def main():
    eng = create_engine(f"mysql+pymysql://{os.environ['DB_USER']}:{os.environ['DB_PASSWORD']}@{os.getenv('DB_HOST','localhost')}:"
                        f"{os.getenv('DB_PORT','3306')}/{os.getenv('TRAIN_DB_NAME','student_promotion_lo2_lab')}?charset=utf8mb4")
    df = pd.read_sql("SELECT * FROM model_features_clean", eng)
    cfg = json.loads((ROOT / "artifacts" / "best_params.json").read_text())
    train_df, test_df = training.holdout_split(df)
    pipe = build_pipeline(training.make_estimator(cfg["algorithm"], cfg["params"]))
    pipe.fit(train_df[RAW_FEATURES], train_df["label"])
    pred = pipe.predict(test_df[RAW_FEATURES])
    y = test_df["label"]
    metrics = {"accuracy": accuracy_score(y, pred), "balanced_accuracy": balanced_accuracy_score(y, pred),
               "macro_f1": f1_score(y, pred, average="macro", labels=LABELS), "n_test": int(len(y)),
               "class_support": y.value_counts().reindex(LABELS).fillna(0).astype(int).to_dict()}
    meta = {"model_version": os.getenv("MODEL_VERSION", "1.0.0"), "algorithm": cfg["algorithm"], "best_params": cfg["params"],
            "evaluation_date": date.today().isoformat(), "test_metrics": metrics, "training_rows": int(len(train_df)),
            "training_feature_stats": training.feature_stats(train_df), "random_state": cfg.get("random_state"),
            "score_semantics": "SVC has no predict_proba: scores = softmax(decision_function). NOT calibrated probabilities."
            if cfg["algorithm"] == "SVC_rbf" else "Scores are model outputs, NOT calibrated probabilities."}
    out = ROOT / "artifacts" / "student_promotion_pipeline.joblib"
    meta_path, meta = training.export_artifact(pipe, meta, out)
    print("exported", out, "| metadata", meta_path)
    print("hold-out metrics:", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in metrics.items()})


if __name__ == "__main__":
    main()
