# FA2 – Student Automatic Promotion: ML pipeline + five-role decision-support web platform
Rwanda Polytechnic · Huye College · MySQL 8+ · Python 3.10+ · VS Code

> The model **recommends**; it never decides. Lecturer → HoD verifies/forwards → Registrar/Admin run the model → **Registrar confirms** → **Administrator approves & publishes** → Student sees own marks + status. All demo data is **synthetic**.

## 1. Folder map
| Path | Content |
|---|---|
| `notebooks/student_promotion_LO2_pipeline.ipynb` | executed LO2 notebook (profiling, cleaning, quarantine, features, 5 models + baselines, tuning, hold-out report, save/reload, new students) |
| `promotion_ml/` | shared ML code (schema, cleaning helpers, feature engineering, validation, pipeline, model service) |
| `artifacts/` | `student_promotion_pipeline.joblib` + `_metadata.json`, `best_params.json`, `model_comparison.csv`, `imputation_flags.csv`, `analysis_ready_feature_matrix.csv`, `data_quality/` (issue register, quarantine) |
| `scripts/export_model.py` | reproducible model export (offline retraining) |
| `scripts/init_deployment_db.py` | creates/migrates the deployment schema (non-destructive) + optional synthetic seed |
| `sql/deployment_schema.sql` | deployment DB DDL · `docs/ER_diagram.md` ERD |
| `app/`, `run.py` | Flask backend, templates, CSS/JS for the five dashboards |
| `tests/run_acceptance_tests.py` | 80 end-to-end checks → `evidence/acceptance_test_report.md` |
| `docs/` | technical report, model-risk & limitations report, ER diagram |
| `.env.example`, `requirements.txt` | configuration template, dependencies (no JupyterLab) |

## 2. One-time setup
```bash
# 2.1  MySQL 8+ must be running on localhost. Import the SUPPLIED training dataset (do not regenerate it):
mysql -u root -p < student_promotion_LO2_mysql_localhost.sql          # creates student_promotion_lo2_lab

# 2.2  Python environment
python -m venv .venv
.venv\Scripts\activate            # Windows      |   source .venv/bin/activate   # macOS/Linux
pip install -r requirements.txt

# 2.3  Configuration (never commit .env)
copy .env.example .env            # cp .env.example .env   → edit DB_USER, DB_PASSWORD, FLASK_SECRET_KEY
python -c "import secrets;print(secrets.token_hex(32))"      # paste as FLASK_SECRET_KEY
```
The MySQL user needs `ALL` on both schemas (or `SELECT` on the raw tables and `CREATE/INSERT/DROP` on the derived tables in the training DB, plus `ALL` on `student_promotion_deployment`). For production create a **restricted** application account with only `SELECT/INSERT/UPDATE` on the deployment schema.

## 3. Run the notebook (VS Code)
1. Open the folder in VS Code, install the **Python** and **Jupyter** extensions.
2. `Ctrl+Shift+P → Python: Select Interpreter` → `.venv`. Open the `.ipynb` → *Select Kernel* → `.venv`.
3. **Run All** (≈ 1–2 min). It reads the training DB, writes the clean tables back to it (raw tables untouched – verified by fingerprint), trains, evaluates once on the hold-out, writes `artifacts/*.joblib`.

## 4. Create the deployment database and start the app
```bash
python scripts/init_deployment_db.py --seed      # separate schema student_promotion_deployment + synthetic demo data
python run.py                                    # http://127.0.0.1:5000
python tests/run_acceptance_tests.py             # optional: 80 checks on a throw-away "_test" schema
```
Demo accounts (all use the demo password `Demo#Pass2026!`, change via `DEMO_PASSWORD` in `.env`):

| Role | Username | Role | Username |
|---|---|---|---|
| Administrator | `admin` | Lecturer (IT) | `lect_it1`, `lect_it2`, `lect_it3` |
| Registrar | `registrar` | HoD (IT / Civil) | `hod_it`, `hod_civil` |
| Student | `26rp00901` … `26rp00910` | | |

Seeded student states: 901/902/903/909/910 ready (all 10 modules HoD-forwarded) · 904 marks SUBMITTED · 905 DRAFT · 906 partial registration · 907 attendance missing · 908 no registrations.

## 5. Role-by-role verification (demo script, §10 of the brief)
1. **HoD** `hod_it` → *Modules* → create a module, assign a lecturer.
2. **Registrar** → *Students* → register student `26RP00950`; fill the *semester summary* (real values).
3. **Student** `26rp00950` → *Register modules* (register all 10 compulsory modules; duplicates/ineligible are refused).
4. **Lecturer** `lect_it1` → open a module → enter CAT (0–40) / SA (0–60) → *Save as DRAFT* → *Submit*; marks are then read-only.
5. **HoD** → *Review marks* → tick *verified* → **Forward** (or Return with reason). Try forwarding a DRAFT or another department's module → refused / 403.
6. **Registrar** (or Admin) → *Predictions → Run*: single or batch; blocked students show reasons (no imputation).
7. **Registrar** → open the prediction → *Confirm* with verification evidence.
8. **Admin** → open it → *Approve & publish* with justification (try before confirmation → rejected).
9. **Student** → *My results*: holding message before step 8, own marks + official status afterwards.
10. **Unauthorised attempt:** log in as `lect_it1` and open `/admin/` or `/predictions` → **403**, logged in *Audit logs*.

## 6. Retraining procedure (never in production)
Update clean data in the training DB → re-run the notebook → review metrics/risk report → `python scripts/export_model.py` → deploy new `.joblib` + metadata → restart the app (start-up validation refuses a tampered/mismatched file). Never load a `.joblib` from an untrusted source.

## 7. Evidence you still need to capture yourself
The brief asks for **screenshots/video** of each role. This package contains the executed notebook and an automated, logged test report (`evidence/`), but screenshots must be recorded by you while following §5. Also push the notebook to **GitHub** (`.env` is git-ignored).
