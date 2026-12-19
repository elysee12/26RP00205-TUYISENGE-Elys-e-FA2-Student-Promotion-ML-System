"""Builds the full  impute -> engineer -> scale/encode -> classifier  pipeline.

Because the imputer lives INSIDE the pipeline, cross-validation fits it on each training fold
only (no train/test leakage)."""
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .engineering import StudentFeatureEngineer
from .schema import (CATEGORICAL_RAW, NUMERIC_RAW, IMPUTABLE_RAW, MODEL_NUMERIC, RAW_FEATURES,
                     APPROVED_PROGRAMMES)

RANDOM_STATE = 42


def build_pipeline(estimator) -> Pipeline:
    keep = [c for c in RAW_FEATURES if c not in IMPUTABLE_RAW]
    impute = ColumnTransformer(
        [("imp", SimpleImputer(strategy="median"), IMPUTABLE_RAW)],
        remainder="passthrough", verbose_feature_names_out=False,
    ).set_output(transform="pandas")
    prep = ColumnTransformer(
        [("num", StandardScaler(), MODEL_NUMERIC),
         ("cat", OneHotEncoder(handle_unknown="ignore", categories=[APPROVED_PROGRAMMES],
                               sparse_output=False), CATEGORICAL_RAW)],
        verbose_feature_names_out=False,
    ).set_output(transform="pandas")
    return Pipeline([
        ("impute", impute),
        ("engineer", StudentFeatureEngineer()),
        ("prep", prep),
        ("clf", estimator),
    ])


def preprocess_only(pipe, X):
    """Apply every step except the classifier (used to assert zero NaN/Inf model inputs)."""
    return pipe[:-1].transform(X)


def assert_finite(df):
    arr = np.asarray(df, dtype=float)
    assert np.isfinite(arr).all(), "NaN/Inf found in model input matrix"
    return True
