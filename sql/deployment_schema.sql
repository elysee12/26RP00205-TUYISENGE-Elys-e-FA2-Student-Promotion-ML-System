-- =====================================================================================
-- student_promotion_deployment  (operational DB used ONLY by the web application)
-- MySQL 8+ / MariaDB 10.5+.  100 % synthetic demo data is loaded by scripts/init_deployment_db.py
-- NON-DESTRUCTIVE: uses CREATE ... IF NOT EXISTS and never drops data. Safe to re-run (migration).
-- This database must NEVER contain the deliberately corrupted training rows.
-- =====================================================================================
CREATE DATABASE IF NOT EXISTS `student_promotion_deployment` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `student_promotion_deployment`;

CREATE TABLE IF NOT EXISTS departments (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(80) NOT NULL UNIQUE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- users (5 roles)
CREATE TABLE IF NOT EXISTS users (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(50) NOT NULL UNIQUE,
  full_name VARCHAR(100) NOT NULL,
  email VARCHAR(120) NULL,
  password_hash VARCHAR(255) NOT NULL,                       -- werkzeug scrypt/pbkdf2 hash, never plaintext
  role ENUM('ADMIN','REGISTRAR','LECTURER','HOD','STUDENT') NOT NULL,
  department_id INT UNSIGNED NULL,
  is_active TINYINT(1) NOT NULL DEFAULT 1,
  failed_logins INT NOT NULL DEFAULT 0,
  locked_until DATETIME NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_users_dept FOREIGN KEY (department_id) REFERENCES departments(id),
  CONSTRAINT chk_dept_required CHECK (role NOT IN ('LECTURER','HOD') OR department_id IS NOT NULL)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- students (no names/gender/fees needed by the model)
CREATE TABLE IF NOT EXISTS students (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  student_code VARCHAR(12) NOT NULL UNIQUE,                  -- e.g. 26RP00901  (unique identifier)
  user_id INT UNSIGNED NOT NULL UNIQUE,
  department_id INT UNSIGNED NOT NULL,
  programme VARCHAR(70) NOT NULL,
  level TINYINT UNSIGNED NOT NULL,
  admission_date DATE NOT NULL,
  created_by INT UNSIGNED NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_students_user FOREIGN KEY (user_id) REFERENCES users(id),
  CONSTRAINT fk_students_dept FOREIGN KEY (department_id) REFERENCES departments(id),
  CONSTRAINT fk_students_creator FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT chk_students_level CHECK (level IN (5,6,7)),
  CONSTRAINT chk_students_code CHECK (student_code REGEXP '^[0-9]{2}RP[0-9]{5}$')
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- modules (created by HoD ONLY; owned by assigned lecturer)
CREATE TABLE IF NOT EXISTS modules (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code VARCHAR(12) NOT NULL,
  title VARCHAR(120) NOT NULL,
  credits SMALLINT UNSIGNED NOT NULL,
  level TINYINT UNSIGNED NOT NULL,
  academic_year CHAR(9) NOT NULL,
  department_id INT UNSIGNED NOT NULL,
  programme VARCHAR(70) NOT NULL,
  is_core TINYINT(1) NOT NULL DEFAULT 0,                     -- compulsory/core module of the approved curriculum
  lecturer_id INT UNSIGNED NOT NULL,                         -- HoD-assigned lecturer (module ownership)
  created_by INT UNSIGNED NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_module_code_year (code, academic_year),
  CONSTRAINT fk_modules_dept FOREIGN KEY (department_id) REFERENCES departments(id),
  CONSTRAINT fk_modules_lect FOREIGN KEY (lecturer_id) REFERENCES users(id),
  CONSTRAINT fk_modules_creator FOREIGN KEY (created_by) REFERENCES users(id),
  CONSTRAINT chk_modules_credits CHECK (credits > 0),
  CONSTRAINT chk_modules_level CHECK (level IN (5,6,7)),
  CONSTRAINT chk_modules_year CHECK (academic_year REGEXP '^[0-9]{4}/[0-9]{4}$')
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- enrollments (unique student-module pair)
CREATE TABLE IF NOT EXISTS enrollments (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  student_id INT UNSIGNED NOT NULL,
  module_id INT UNSIGNED NOT NULL,
  registered_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_student_module (student_id, module_id),
  CONSTRAINT fk_enr_student FOREIGN KEY (student_id) REFERENCES students(id),
  CONSTRAINT fk_enr_module FOREIGN KEY (module_id) REFERENCES modules(id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- results (reference the registered student-module pair)
CREATE TABLE IF NOT EXISTS results (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  enrollment_id INT UNSIGNED NOT NULL UNIQUE,
  cat_mark DECIMAL(5,2) NULL,
  sa_mark DECIMAL(5,2) NULL,                                 -- Summative Assessment / exam
  final_mark DECIMAL(5,2) NULL,                              -- ALWAYS = cat + sa (computed by the backend)
  status ENUM('DRAFT','SUBMITTED','RETURNED','FORWARDED') NOT NULL DEFAULT 'DRAFT',
  return_reason VARCHAR(255) NULL,
  entered_by INT UNSIGNED NOT NULL,
  submitted_at DATETIME NULL,
  verified_by INT UNSIGNED NULL,
  forwarded_at DATETIME NULL,
  version INT NOT NULL DEFAULT 1,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_res_enr FOREIGN KEY (enrollment_id) REFERENCES enrollments(id),
  CONSTRAINT fk_res_enterer FOREIGN KEY (entered_by) REFERENCES users(id),
  CONSTRAINT fk_res_verifier FOREIGN KEY (verified_by) REFERENCES users(id),
  CONSTRAINT chk_cat CHECK (cat_mark IS NULL OR (cat_mark >= 0 AND cat_mark <= 40)),
  CONSTRAINT chk_sa CHECK (sa_mark IS NULL OR (sa_mark >= 0 AND sa_mark <= 60)),
  CONSTRAINT chk_final CHECK (final_mark IS NULL OR (final_mark >= 0 AND final_mark <= 100)),
  CONSTRAINT chk_final_sum CHECK (final_mark IS NULL OR (cat_mark IS NOT NULL AND sa_mark IS NOT NULL AND ABS(final_mark - (cat_mark + sa_mark)) < 0.005))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS result_history (                  -- every mark change is logged
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  result_id INT UNSIGNED NOT NULL,
  changed_by INT UNSIGNED NOT NULL,
  old_cat DECIMAL(5,2) NULL, old_sa DECIMAL(5,2) NULL, old_status VARCHAR(12) NULL,
  new_cat DECIMAL(5,2) NULL, new_sa DECIMAL(5,2) NULL, new_status VARCHAR(12) NULL,
  reason VARCHAR(255) NULL,
  changed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_hist_res FOREIGN KEY (result_id) REFERENCES results(id),
  CONSTRAINT fk_hist_user FOREIGN KEY (changed_by) REFERENCES users(id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- registrar-maintained validated semester summaries
-- Real values only. NEVER imputed by the application. Required before a prediction can run.
CREATE TABLE IF NOT EXISTS semester_summaries (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  student_id INT UNSIGNED NOT NULL,
  academic_year CHAR(9) NOT NULL,
  semester_1_avg DECIMAL(5,2) NULL,
  semester_2_avg DECIMAL(5,2) NULL,
  attendance DECIMAL(5,2) NULL,
  reassessment_modules TINYINT UNSIGNED NULL,
  previous_repeats TINYINT UNSIGNED NULL,
  updated_by INT UNSIGNED NOT NULL,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_summary (student_id, academic_year),
  CONSTRAINT fk_sum_student FOREIGN KEY (student_id) REFERENCES students(id),
  CONSTRAINT fk_sum_user FOREIGN KEY (updated_by) REFERENCES users(id),
  CONSTRAINT chk_s1 CHECK (semester_1_avg IS NULL OR (semester_1_avg BETWEEN 0 AND 100)),
  CONSTRAINT chk_s2 CHECK (semester_2_avg IS NULL OR (semester_2_avg BETWEEN 0 AND 100)),
  CONSTRAINT chk_att CHECK (attendance IS NULL OR (attendance BETWEEN 0 AND 100))
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- curriculum (which modules are compulsory per programme/level/year)
CREATE TABLE IF NOT EXISTS curriculum_requirements (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  programme VARCHAR(70) NOT NULL,
  level TINYINT UNSIGNED NOT NULL,
  academic_year CHAR(9) NOT NULL,
  required_module_count TINYINT UNSIGNED NOT NULL,
  required_credits SMALLINT UNSIGNED NOT NULL,
  UNIQUE KEY uq_curr (programme, level, academic_year)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------- predictions & governance
CREATE TABLE IF NOT EXISTS predictions (
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  student_id INT UNSIGNED NOT NULL,
  academic_year CHAR(9) NOT NULL,
  model_version VARCHAR(30) NOT NULL,
  model_sha256 CHAR(64) NOT NULL,
  input_snapshot JSON NOT NULL,                              -- exact inputs the model saw
  input_hash CHAR(64) NOT NULL,                              -- sha256 of the snapshot (staleness detection)
  engineered_snapshot JSON NOT NULL,
  predicted_label ENUM('PROMOTED','REPEAT','REVIEW') NOT NULL,
  scores JSON NOT NULL,                                      -- per-class model scores (NOT calibrated probabilities)
  run_by INT UNSIGNED NOT NULL,
  run_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  status ENUM('PREDICTED','CONFIRMED','RETURNED','APPROVED','PUBLISHED','STALE') NOT NULL DEFAULT 'PREDICTED',
  confirmed_by INT UNSIGNED NULL, confirmed_at DATETIME NULL, registrar_note VARCHAR(500) NULL,
  approved_by INT UNSIGNED NULL, approved_at DATETIME NULL,
  official_decision ENUM('PROMOTED','REPEAT','REVIEW') NULL,
  decision_justification VARCHAR(1000) NULL,
  published TINYINT(1) NOT NULL DEFAULT 0,
  stale_reason VARCHAR(255) NULL,
  KEY idx_pred_student (student_id, academic_year),
  CONSTRAINT fk_pred_student FOREIGN KEY (student_id) REFERENCES students(id),
  CONSTRAINT fk_pred_runner FOREIGN KEY (run_by) REFERENCES users(id),
  CONSTRAINT fk_pred_conf FOREIGN KEY (confirmed_by) REFERENCES users(id),
  CONSTRAINT fk_pred_appr FOREIGN KEY (approved_by) REFERENCES users(id),
  CONSTRAINT chk_pub CHECK (published = 0 OR (status = 'PUBLISHED' AND official_decision IS NOT NULL AND confirmed_by IS NOT NULL AND approved_by IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS reviews (                         -- every review action on a prediction
  id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  prediction_id INT UNSIGNED NOT NULL,
  reviewer_id INT UNSIGNED NOT NULL,
  reviewer_role ENUM('REGISTRAR','ADMIN') NOT NULL,
  action ENUM('CONFIRM','RETURN','APPROVE_PUBLISH','RETURN_TO_REGISTRAR') NOT NULL,
  note VARCHAR(1000) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_rev_pred FOREIGN KEY (prediction_id) REFERENCES predictions(id),
  CONSTRAINT fk_rev_user FOREIGN KEY (reviewer_id) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS audit_logs (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id INT UNSIGNED NULL,
  username VARCHAR(50) NULL,
  role VARCHAR(12) NULL,
  action VARCHAR(60) NOT NULL,
  entity VARCHAR(40) NULL,
  entity_id VARCHAR(40) NULL,
  detail VARCHAR(500) NULL,
  ip_address VARCHAR(45) NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY idx_audit_time (created_at),
  CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB;
