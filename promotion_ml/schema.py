"""Single source of truth for the feature schema used in training AND deployment."""

LABELS = ["PROMOTED", "REPEAT", "REVIEW"]          # synthetic historical labels (NOT regulations)

# Original (non-engineered) model inputs. Names, IDs, gender, fees, dates and the label are
# deliberately NOT in this list (privacy, fairness, leakage).
CATEGORICAL_RAW = ["programme"]
NUMERIC_RAW = [
    "level", "semester_1_avg", "semester_2_avg",
    "registered_modules", "passed_modules", "failed_modules",
    "registered_credits", "earned_credits", "attendance",
    "core_modules_failed", "reassessment_modules", "previous_repeats",
]
RAW_FEATURES = CATEGORICAL_RAW + NUMERIC_RAW

# Features that MAY be imputed in training (inside CV folds only). Everything else must be
# complete and consistent or the row is quarantined. NEVER imputed in live deployment.
IMPUTABLE_RAW = ["semester_1_avg", "semester_2_avg", "attendance"]

ENGINEERED = [
    "pass_rate", "failed_rate", "credit_completion_rate", "credit_deficit",
    "semester_mean", "semester_change", "semester_decline_flag", "semester_gap_abs",
    "low_attendance_flag", "core_failure_flag", "reassessment_rate", "previous_repeat_flag",
]
MODEL_NUMERIC = NUMERIC_RAW + ENGINEERED

APPROVED_PROGRAMMES = [
    "Civil Engineering", "Electrical Engineering", "Information Technology",
    "Mechanical Engineering", "Software Engineering",
]
VALID_LEVELS = [5, 6, 7]
# The model was trained ONLY on full-year records of 10 modules / 120 credits -> anything else is out-of-distribution.
TRAINING_REGISTERED_MODULES = 10
TRAINING_REGISTERED_CREDITS = 120

# Documented, NON-OFFICIAL working thresholds (used for feature flags and consistency checks).
PASS_MARK = 50.0
LOW_ATTENDANCE = 75.0
ANNUAL_TOLERANCE = 1.0

FEATURE_JUSTIFICATION = {
    "pass_rate": "passed/registered modules - normalises for workload; zero-safe",
    "failed_rate": "failed/registered modules - direct failure burden",
    "credit_completion_rate": "earned/registered credits - credit-based progress, the usual progression criterion",
    "credit_deficit": "registered - earned credits - absolute credits still owed",
    "semester_mean": "mean of the two semester averages (does not rely on the often corrupted annual_avg)",
    "semester_change": "semester 2 minus semester 1 - improving or declining trend (temporal feature)",
    "semester_decline_flag": "1 if semester 2 < semester 1 - simple temporal direction indicator",
    "semester_gap_abs": "|sem2 - sem1| - volatility of performance across the year (temporal)",
    "low_attendance_flag": "attendance below the working 75% threshold (non-official)",
    "core_failure_flag": "1 if any core module failed - core modules weigh more in progression",
    "reassessment_rate": "reassessment modules / registered modules",
    "previous_repeat_flag": "1 if the student has repeated before",
}
