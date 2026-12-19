# Technical report – Student Promotion Decision-Support (FA2)

## 1. Architecture
Two **independent MySQL schemas**: `student_promotion_lo2_lab` (training: untouched raw tables + derived clean/quality tables) and `student_promotion_deployment` (operational: users, students, modules, enrollments, results, semester_summaries, predictions, reviews, audit_logs). The web application connects **only** to the deployment schema; it has no code path to the training schema, and start-up refuses `DEPLOY_DB_NAME == TRAIN_DB_NAME`.
Layers: Flask blueprints per role (`app/views_*.py`) → business rules (`app/services.py`) → PyMySQL with parameterised SQL (`app/db.py`) → MySQL constraints. ML is a separate package (`promotion_ml`) shared by notebook, export script and app, so feature engineering and validation exist exactly once. The model is loaded once at start-up (SHA-256 + schema + self-test); if invalid the app still runs but blocks predictions with a clear message.

## 2. Data-quality decisions (training data, 364 student-year rows / 1,083 module rows)
Raw tables are VARCHAR dumps; they were fingerprinted before and after cleaning and are byte-identical. Every action is in `issue_register` (94 logged actions) and `quarantine_records` (63 rows; CSV copies in `artifacts/data_quality/`).
* **Repaired deterministically**: whitespace/case/aliases/typos in programme, level words/prefixes, year formats, decimal commas, `%`, `30/40`, label variants (`Promote`, `PASS` → PROMOTED, documented mapping).
* **Repaired only with second-source evidence**: leading-zero id (confirmed in module table), reversed academic year (module rows carry the swapped year), module credits/names (module catalogue constant in >99 % of rows), `final = CAT + exam` where inconsistent (14 cases).
* **Never guessed**: `12O`, words such as “seventy”, impossible values (>100, negative) become *missing*.
* **Imputable (training folds only, flagged)**: semester averages and attendance, at most one per row. Everything else (module counts, credits) → quarantine.
* **Excluded from supervised learning**: missing/unknown labels, conflicting duplicate keys, labels contradicting evidence (2 rows), decisions dated before the academic year (temporal contradiction), contradictory totals, orphan module rows (44).
* Result: 364 → **345 analysis-ready rows** (4 exact duplicates dropped, 15 quarantined). Class counts PROMOTED 290 / REVIEW 33 / REPEAT 22.

## 3. Transformation and features
One scikit-learn `Pipeline`: median imputer (3 imputable columns) → `StudentFeatureEngineer` (stateless) → `StandardScaler` + `OneHotEncoder` (fixed programme dictionary) → classifier. Because the imputer is inside the pipeline, CV re-fits it per training fold. Per-record imputation flags and the value used are exported (`imputation_flags.csv`); the finite-matrix assertion (0 NaN, 0 Inf) is executed on the fitted and the reloaded pipeline.
Engineered features (each justified in the notebook and `promotion_ml/schema.py`): pass rate, failed rate, credit-completion rate, credit deficit, semester mean, semester change (temporal), decline flag, |semester gap| (volatility), low-attendance flag, core-failure flag, reassessment rate, previous-repeat flag. Excluded: names, ids, gender, age, fees, dates, `annual_avg`, `source_system`, post-decision timestamp, label.

## 4. Model selection and evaluation
Split: label-stratified, **student-grouped** hold-out (276 train / 69 test) + `StratifiedGroupKFold(5)` inside train. A temporal split is infeasible (≈96 % of rows are in the latest year).
Baselines: majority class (macro-F1 ≈ 0.30; accuracy ≈ 0.84) and stratified random. Five tuned classifiers (grid/random search, macro-F1): Random Forest 0.933 ± 0.058, Extra Trees 0.933 ± 0.058, **SVM-RBF 0.917 ± 0.059**, HistGradientBoosting 0.895 ± 0.065, Logistic Regression 0.813 ± 0.115. Train-minus-validation gaps (0.03–0.10), a validation curve (RF depth) and a learning curve are in the notebook. Selection rule: simplest model within one SE of the best → **SVM (C=10, γ=0.01)**; the hold-out played no role in selection.
Hold-out (evaluated once): accuracy 1.00, balanced accuracy 1.00, macro-F1 1.00 on 58 PROMOTED / 5 REPEAT / 6 REVIEW. **This must not be over-read**: with 5–6 minority rows the exact 95 % lower bound on minority recall is ≈ 0.5–0.6, and a one-feature rule (`failed_modules`) already reaches CV macro-F1 ≈ 0.93, i.e. the synthetic label is nearly a deterministic function of failures.

## 5. Deployment, governance and security
* **Workflow & states**: results `DRAFT → SUBMITTED → FORWARDED` (or `RETURNED`); predictions `PREDICTED → CONFIRMED → PUBLISHED` (or `RETURNED` / `STALE`). Admin approval is refused unless the Registrar has confirmed; both the Registrar and Admin can run single/batch predictions; students see nothing before publication.
* **No silent imputation live**: assemble-inputs requires a complete semester summary, full curriculum registration (all compulsory modules, required module/credit counts) and only HoD-forwarded, range-valid, `final = CAT + SA` marks; otherwise a per-student reason is returned and no prediction is stored.
* **Staleness**: each prediction stores the input snapshot and SHA-256; any change to marks, returns, registrations or the summary marks earlier predictions STALE (and withdraws a published decision); confirm/approve re-verify the hash.
* **Security**: scrypt password hashes, password policy, login lock-out, session fixation protection, 30-min idle timeout, HttpOnly/SameSite cookies, CSRF on every POST, backend RBAC (403 + audit), module ownership and department checks in the backend, parameterised SQL, CSP/nosniff/frame-deny headers, secrets only in `.env`, DB CHECK/UNIQUE/FK constraints, `result_history` and `audit_logs`.
* **ML operations**: SHA-256-checked loading (never load untrusted pickles), feature-schema check, start-up self-test, logging to `logs/app.log`, drift page (live vs training means, label mix), offline retraining only.

## 6. Verification
`tests/run_acceptance_tests.py` runs 80 end-to-end checks (role matrix, workflow, blocking cases, stale logic, DB constraints, missing/tampered model) on a throw-away schema; report in `evidence/acceptance_test_report.md`.

## 7. Limitations
See `model_risk_report.md`. Not done: screenshots/video (must be recorded by the student), HTTPS/reverse-proxy configuration, e-mail password reset, fine-grained programme/curriculum administration screens (curriculum rows are seeded by script).
