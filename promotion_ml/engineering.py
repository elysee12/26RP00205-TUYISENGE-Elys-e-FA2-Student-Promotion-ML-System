"""Stateless, NaN-safe, zero-safe feature engineering transformer (pandas in -> pandas out)."""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

from .schema import LOW_ATTENDANCE


def _ratio(num: pd.Series, den: pd.Series) -> pd.Series:
    """num/den with NaN (never inf) where the denominator is missing or not positive."""
    num = pd.to_numeric(num, errors="coerce").astype(float)
    den = pd.to_numeric(den, errors="coerce").astype(float)
    out = num / den.where(den > 0)
    return out.replace([np.inf, -np.inf], np.nan)


class StudentFeatureEngineer(BaseEstimator, TransformerMixin):
    """Adds the engineered indicators. It learns nothing from data, so it cannot leak."""

    def fit(self, X, y=None):
        self.feature_names_in_ = np.array(list(X.columns), dtype=object)
        return self

    def transform(self, X):
        X = pd.DataFrame(X).copy()
        X["pass_rate"] = _ratio(X["passed_modules"], X["registered_modules"])
        X["failed_rate"] = _ratio(X["failed_modules"], X["registered_modules"])
        X["credit_completion_rate"] = _ratio(X["earned_credits"], X["registered_credits"])
        X["credit_deficit"] = X["registered_credits"] - X["earned_credits"]
        X["semester_mean"] = (X["semester_1_avg"] + X["semester_2_avg"]) / 2.0
        X["semester_change"] = X["semester_2_avg"] - X["semester_1_avg"]
        X["semester_decline_flag"] = (X["semester_change"] < 0).astype(float)
        X["semester_gap_abs"] = X["semester_change"].abs()
        X["low_attendance_flag"] = (X["attendance"] < LOW_ATTENDANCE).astype(float)
        X["core_failure_flag"] = (X["core_modules_failed"] > 0).astype(float)
        X["reassessment_rate"] = _ratio(X["reassessment_modules"], X["registered_modules"])
        X["previous_repeat_flag"] = (X["previous_repeats"] > 0).astype(float)
        return X

    def get_feature_names_out(self, input_features=None):
        from .schema import ENGINEERED
        return np.array(list(self.feature_names_in_) + ENGINEERED, dtype=object)
