# Entity-relationship diagram – `student_promotion_deployment`

(Renders natively on GitHub / VS Code Markdown preview with a Mermaid extension.)

```mermaid
erDiagram
    departments ||--o{ users : "employs (lecturer/HoD)"
    departments ||--o{ students : "hosts"
    departments ||--o{ modules : "owns"
    users ||--o| students : "student login"
    users ||--o{ modules : "lecturer_id (HoD-assigned)"
    students ||--o{ enrollments : "registers"
    modules ||--o{ enrollments : "roster"
    enrollments ||--o| results : "one result per registered pair"
    results ||--o{ result_history : "every change logged"
    students ||--o{ semester_summaries : "validated by Registrar"
    students ||--o{ predictions : "advisory outputs"
    predictions ||--o{ reviews : "Registrar / Admin actions"
    users ||--o{ audit_logs : "actor"
    curriculum_requirements }o--o{ modules : "programme+level+year (compulsory set)"

    users { int id PK  varchar username UK  varchar password_hash  enum role  int department_id FK  tinyint is_active  int failed_logins  datetime locked_until }
    students { int id PK  varchar student_code UK  int user_id FK_UK  int department_id FK  varchar programme  tinyint level  date admission_date }
    modules { int id PK  varchar code  char academic_year  smallint credits  tinyint level  varchar programme  tinyint is_core  int department_id FK  int lecturer_id FK }
    enrollments { int id PK  int student_id FK  int module_id FK  "UNIQUE(student_id,module_id)" x }
    results { int id PK  int enrollment_id FK_UK  decimal cat_mark  decimal sa_mark  decimal final_mark  enum status  varchar return_reason  int verified_by FK  datetime forwarded_at  int version }
    semester_summaries { int id PK  int student_id FK  char academic_year  decimal semester_1_avg  decimal semester_2_avg  decimal attendance  tinyint reassessment_modules  tinyint previous_repeats }
    predictions { int id PK  int student_id FK  varchar model_version  char model_sha256  json input_snapshot  char input_hash  json scores  enum predicted_label  enum status  int confirmed_by FK  int approved_by FK  enum official_decision  tinyint published }
    reviews { int id PK  int prediction_id FK  int reviewer_id FK  enum action  varchar note }
    audit_logs { bigint id PK  int user_id FK  varchar action  varchar entity  varchar detail  timestamp created_at }
```

**Key integrity rules enforced in MySQL (not only in Python):** `CHECK (cat_mark BETWEEN 0 AND 40)`, `CHECK (sa_mark BETWEEN 0 AND 60)`, `final_mark = cat_mark + sa_mark`, `credits > 0`, unique `student_code`, unique `(student_id, module_id)`, unique `(code, academic_year)`, `published = 1` only if status `PUBLISHED` **and** both `confirmed_by` and `approved_by` are set.

Training database (`student_promotion_lo2_lab`) is a **separate schema**: raw tables (untouched) + `clean_student_year`, `clean_module_result`, `quarantine_records`, `issue_register`, `model_features_clean`, `imputation_flags_export`.
