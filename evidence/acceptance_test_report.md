# Acceptance test report
Run: 2026-12-16 08:13  ·  schema under test: `student_promotion_deployment_test` (throw-away copy)  ·  **80/80 checks passed**

| Result | Check |
|---|---|
| PASS | T1 two distinct MySQL schemas exist (training + deployment) |
| PASS | T1 training DB has no users/students/predictions tables (never the application DB) |
| PASS | T1 deployment DB holds none of the raw/dirty training tables |
| PASS | T1 app refuses to start if deployment DB == training DB |
| PASS | T-SEC unauthenticated access redirects to login |
| PASS | T-SEC wrong password rejected (no session) |
| PASS | T-SEC all passwords stored as salted hashes (scrypt/pbkdf2), never plaintext |
| PASS | T-SEC session cookie is HttpOnly + SameSite |
| PASS | T-SEC security headers present (CSP, nosniff, frame deny) |
| PASS | T-SEC POST without CSRF token is rejected (400) |
| PASS | T-SEC account lock-out after 5 failed logins (even with correct password) |
| PASS | T-ROLE every role reaches its own pages (200) and gets 403 on all other roles' pages |
| PASS | T-ROLE lecturer/student cannot open prediction or audit pages (403) |
| PASS | T-ROLE HoD cannot access Registrar/Admin prediction screens (403) |
| PASS | T-ROLE access denials are written to the audit log |
| PASS | T-LECT lecturer module-creation endpoint is rejected (403) |
| PASS | T-HOD HoD creates a module and assigns a lecturer |
| PASS | T-HOD negative/invalid credits rejected |
| PASS | T-REG Registrar creates a student record (+ login) |
| PASS | T-REG duplicate student identifier rejected |
| PASS | T-STUD duplicate module registration rejected |
| PASS | T-STUD ineligible student/module combination rejected |
| PASS | T-STUD student sees only eligible modules (no civil module) |
| PASS | T-BLOCK 26RP00904: prediction blocked with meaningful reason ('SUBMITTED') |
| PASS | T-BLOCK 26RP00905: prediction blocked with meaningful reason ('DRAFT') |
| PASS | T-BLOCK 26RP00906: prediction blocked with meaningful reason ('Registration is incomplete') |
| PASS | T-BLOCK 26RP00907: prediction blocked with meaningful reason ('Missing attendance') |
| PASS | T-BLOCK 26RP00908: prediction blocked with meaningful reason ('no module registrations') |
| PASS | T-BLOCK 26RP00950: prediction blocked with meaningful reason ('not registered for ALL compulsory') |
| PASS | T-BLOCK no prediction row was created for any blocked student |
| PASS | T-BATCH batch run: per-student success/failure with reasons |
| PASS | T-BATCH predictions stored with snapshot, hash, model version, timestamp, scores |
| PASS | T-ML strong student -> PROMOTED, 5-fail student -> REPEAT (sanity of live model) |
| PASS | T-GOV Admin approval REJECTED before Registrar confirmation |
| PASS | T-GOV Registrar cannot approve/publish (403) |
| PASS | T-GOV Registrar confirmation requires verification evidence |
| PASS | T-PRIV student sees only a private holding message before approval (no marks, no status) |
| PASS | T-GOV Registrar confirms (user + timestamp recorded) |
| PASS | T-PRIV student still sees nothing after Registrar confirmation (until Admin publishes) |
| PASS | T-GOV Administrator approves & publishes only the confirmed prediction |
| PASS | T-PRIV student sees own marks + published status after publication |
| PASS | T-PRIV another student cannot see 26RP00901's marks/status (only own data) |
| PASS | T-STALE HoD returns a forwarded mark -> existing recommendation marked STALE |
| PASS | T-STALE stale prediction cannot be confirmed |
| PASS | T-STALE returned mark reopens for lecturer correction (RETURNED + reason) |
| PASS | T-STALE prediction blocked again until marks are re-submitted and re-forwarded |
| PASS | T-STALE published decision is withdrawn (STALE, unpublished) when its marks are returned |
| PASS | T-PRIV student no longer sees withdrawn result |
| PASS | T-LECT lecturer opens only a module assigned to them |
| PASS | T-LECT roster shows only students registered in the module |
| PASS | T-LECT CAT > 40 rejected server-side, nothing saved |
| PASS | T-LECT SA > 60 rejected server-side |
| PASS | T-LECT non-numeric mark rejected |
| PASS | T-LECT valid marks saved as DRAFT; final = CAT + SA computed by backend |
| PASS | T-BLOCK Registrar prediction rejected while a mark is DRAFT |
| PASS | T-LECT submit: DRAFT -> SUBMITTED |
| PASS | T-LECT submitted marks are read-only (edit ignored) |
| PASS | T-HOD HoD cannot forward marks outside their department (403) |
| PASS | T-HOD return without a reason is refused |
| PASS | T-HOD HoD cannot forward DRAFT marks |
| PASS | T-HOD forwarding requires the 'verified against mark sheet' confirmation |
| PASS | T-HOD forwarding recorded (who + when) and visible to Registrar and Administrator |
| PASS | T-VIS Registrar and Administrator forwarded-marks screens show verified CAT/SA/final |
| PASS | T-VIS lecturer/student cannot open forwarded-marks screen (403) |
| PASS | T-ADMIN weak password rejected on user creation |
| PASS | T-ADMIN Administrator creates a user |
| PASS | T-ADMIN deactivated user cannot log in |
| PASS | T-ADMIN Administrator views audit logs with filters |
| PASS | T-ADMIN model status page shows version, hash and drift section |
| PASS | T-DB CHECK constraint rejects CAT 41 / final != CAT+SA |
| PASS | T-DB unique student-module pair enforced |
| PASS | T-DB non-negative / positive credits enforced |
| PASS | T-DB duplicate student code / foreign keys enforced |
| PASS | T-DB mark changes are logged in result_history |
| PASS | T-MLOPS missing model artifact: app starts, prediction blocked with meaningful message |
| PASS | T-MLOPS admin sees the model error on the Model page |
| PASS | T-MLOPS tampered/untrusted model file refused (hash mismatch) |
| PASS | T-MLOPS wrong feature schema detected at start-up validation |
| PASS | T-ML pipeline loaded in the web app yields finite (no NaN/Inf) model inputs |
| PASS | T-AUDIT every state transition is in the audit log |

## Audit-log excerpt (state transitions with responsible user)

| time | user | role | action | detail |
|---|---|---|---|---|
| 2026-12-16 08:13:22 | admin | ADMIN | ACCESS_DENIED | role ADMIN attempted GET /registrar/ |
| 2026-12-16 08:13:23 | admin | ADMIN | ACCESS_DENIED | role ADMIN attempted GET /lecturer/ |
| 2026-12-16 08:13:23 | admin | ADMIN | ACCESS_DENIED | role ADMIN attempted GET /hod/ |
| 2026-12-16 08:13:23 | admin | ADMIN | ACCESS_DENIED | role ADMIN attempted GET /student/ |
| 2026-12-16 08:13:23 | registrar | REGISTRAR | ACCESS_DENIED | role REGISTRAR attempted GET /admin/ |
| 2026-12-16 08:13:23 | registrar | REGISTRAR | ACCESS_DENIED | role REGISTRAR attempted GET /lecturer/ |
| 2026-12-16 08:13:23 | registrar | REGISTRAR | ACCESS_DENIED | role REGISTRAR attempted GET /hod/ |
| 2026-12-16 08:13:23 | registrar | REGISTRAR | ACCESS_DENIED | role REGISTRAR attempted GET /student/ |
| 2026-12-16 08:13:23 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted GET /admin/ |
| 2026-12-16 08:13:23 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted GET /registrar/ |
| 2026-12-16 08:13:23 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted GET /hod/ |
| 2026-12-16 08:13:23 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted GET /student/ |
| 2026-12-16 08:13:23 | hod_it | HOD | ACCESS_DENIED | role HOD attempted GET /admin/ |
| 2026-12-16 08:13:23 | hod_it | HOD | ACCESS_DENIED | role HOD attempted GET /registrar/ |
| 2026-12-16 08:13:23 | hod_it | HOD | ACCESS_DENIED | role HOD attempted GET /lecturer/ |
| 2026-12-16 08:13:23 | hod_it | HOD | ACCESS_DENIED | role HOD attempted GET /student/ |
| 2026-12-16 08:13:23 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /admin/ |
| 2026-12-16 08:13:23 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /registrar/ |
| 2026-12-16 08:13:23 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /lecturer/ |
| 2026-12-16 08:13:23 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /hod/ |
| 2026-12-16 08:13:24 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted GET /predictions |
| 2026-12-16 08:13:24 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /admin/audit |
| 2026-12-16 08:13:24 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /predictions/1 |
| 2026-12-16 08:13:24 | hod_it | HOD | ACCESS_DENIED | role HOD attempted GET /predictions |
| 2026-12-16 08:13:24 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted POST /hod/modules |
| 2026-12-16 08:13:24 | hod_it | HOD | MODULE_CREATED | ITLXX611 assigned to lecturer 5 |
| 2026-12-16 08:13:24 | registrar | REGISTRAR | STUDENT_CREATED | 26RP00950 Information Technology L6 |
| 2026-12-16 08:13:26 | registrar | REGISTRAR | PREDICTION_BLOCKED | Module ITLCM610: marks are SUBMITTED - only HoD-FORWARDED marks may be used; Module ITLCS607: marks are SUBMIT |
| 2026-12-16 08:13:26 | registrar | REGISTRAR | PREDICTION_BLOCKED | Module ITLCM610: no marks recorded; Module ITLCS607: no marks recorded; Module ITLDB601: marks are DRAFT - onl |
| 2026-12-16 08:13:26 | registrar | REGISTRAR | PREDICTION_BLOCKED | Registration is incomplete: 6 module(s)/72 credits registered, the approved curriculum requires 10 modules/120 |
| 2026-12-16 08:13:26 | registrar | REGISTRAR | PREDICTION_BLOCKED | Missing attendance in the semester summary - the Registrar must correct the source record (the system never es |
| 2026-12-16 08:13:26 | registrar | REGISTRAR | PREDICTION_BLOCKED | Student has no module registrations for 2025/2026; Student has not registered for ALL compulsory modules of th |
| 2026-12-16 08:13:26 | registrar | REGISTRAR | PREDICTION_BLOCKED | No validated semester summary for 2025/2026: semester_1_avg, semester_2_avg, attendance, reassessment_modules  |
| 2026-12-16 08:13:27 | registrar | REGISTRAR | PREDICTION_RUN | student 1 -> PROMOTED (model 1.0.0) |
| 2026-12-16 08:13:27 | registrar | REGISTRAR | PREDICTION_RUN | student 2 -> REPEAT (model 1.0.0) |
| 2026-12-16 08:13:27 | registrar | REGISTRAR | PREDICTION_RUN | student 3 -> REVIEW (model 1.0.0) |
| 2026-12-16 08:13:27 | registrar | REGISTRAR | PREDICTION_BLOCKED | Module ITLCM610: marks are SUBMITTED - only HoD-FORWARDED marks may be used; Module ITLCS607: marks are SUBMIT |
| 2026-12-16 08:13:27 | admin | ADMIN | APPROVE_REJECTED | approval refused: status PREDICTED, not Registrar-confirmed |
| 2026-12-16 08:13:27 | registrar | REGISTRAR | ACCESS_DENIED | role REGISTRAR attempted POST /predictions/1/approve |
| 2026-12-16 08:13:27 | registrar | REGISTRAR | PREDICTION_CONFIRMED | confirmed by registrar |
| 2026-12-16 08:13:27 | admin | ADMIN | DECISION_PUBLISHED | 26RP00901 official decision PROMOTED (model said PROMOTED) |
| 2026-12-16 08:13:28 | hod_it | HOD | PREDICTIONS_STALE | 1 prediction(s) invalidated: marks for ITLDB601 returned by HoD |
| 2026-12-16 08:13:28 | hod_it | HOD | MARKS_RETURNED | ITLDB601: 1 returned; reason: Mark mismatch with sheet; 1 prediction(s) invalidated |
| 2026-12-16 08:13:28 | registrar | REGISTRAR | PREDICTION_BLOCKED | Module ITLDB601: marks are RETURNED - only HoD-FORWARDED marks may be used |
| 2026-12-16 08:13:28 | hod_it | HOD | PREDICTIONS_STALE | 1 prediction(s) invalidated: marks for ITLCM610 returned by HoD |
| 2026-12-16 08:13:28 | hod_it | HOD | MARKS_RETURNED | ITLCM610: 1 returned; reason: Re-marking requested after appeal; 1 prediction(s) invalidated |
| 2026-12-16 08:13:28 | lect_it2 | LECTURER | ACCESS_DENIED | lecturer attempted to open a module not assigned to them |
| 2026-12-16 08:13:29 | registrar | REGISTRAR | PREDICTION_BLOCKED | No validated semester summary for 2025/2026: semester_1_avg, semester_2_avg, attendance, reassessment_modules  |
| 2026-12-16 08:13:29 | lect_it1 | LECTURER | MARKS_SUBMITTED | ITLDB601: 1 row(s) saved, 1 submitted |
| 2026-12-16 08:13:29 | hod_civil | HOD | ACCESS_DENIED | HoD attempted to access a module outside their department |
| 2026-12-16 08:13:30 | hod_it | HOD | MARKS_FORWARDED | ITLDB601: 1 result(s) forwarded to Registrar AND Administrator by hod_it |
| 2026-12-16 08:13:30 | lect_it1 | LECTURER | ACCESS_DENIED | role LECTURER attempted GET /marks/forwarded |
| 2026-12-16 08:13:30 | 26rp00901 | STUDENT | ACCESS_DENIED | role STUDENT attempted GET /marks/forwarded |
| 2026-12-16 08:13:31 | registrar | REGISTRAR | PREDICTION_BLOCKED | model unavailable: Model artifact not found: /nonexistent/model.joblib. Run scripts/export_model.py first. |
| 2026-12-16 08:13:31 | registrar | REGISTRAR | PREDICTION_BLOCKED | model unavailable: Model file hash does not match its metadata - refusing to load (possible tampering or untru |