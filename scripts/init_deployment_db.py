"""Create/migrate the DEPLOYMENT database (non-destructive) and optionally seed SYNTHETIC demo data.

    python scripts/init_deployment_db.py            # schema only (safe to re-run)
    python scripts/init_deployment_db.py --seed     # + synthetic demo users/modules/students (skips what already exists)
"""
import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pymysql
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash

load_dotenv(ROOT / ".env")
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "Demo#Pass2026!")
YEAR = os.getenv("ACADEMIC_YEAR", "2025/2026")


def conn(db=None, **o):
    return pymysql.connect(host=o.get("host", os.getenv("DB_HOST", "localhost")), port=int(o.get("port", os.getenv("DB_PORT", "3306"))),
                           user=o.get("user", os.environ["DB_USER"]), password=o.get("password", os.environ["DB_PASSWORD"]),
                           database=db, charset="utf8mb4", autocommit=True, cursorclass=pymysql.cursors.DictCursor)


def init_schema(db_name):
    if db_name == os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab"):
        raise SystemExit("Refusing: the deployment database must not be the training database.")
    sql = (ROOT / "sql" / "deployment_schema.sql").read_text(encoding="utf-8").replace("student_promotion_deployment", db_name)
    sql = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    c = conn()
    with c.cursor() as cur:
        for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
            cur.execute(stmt)
    c.close()


MODULES = [("ITLDB601", "Database Systems", 1), ("ITLNW602", "Computer Networks", 1), ("ITLWD603", "Web Development", 1),
           ("ITLSE605", "Software Engineering", 1), ("ITLML604", "Machine Learning", 0), ("ITLOS606", "Operating Systems", 0),
           ("ITLCS607", "Cyber Security", 0), ("ITLPM608", "Project Management", 0), ("ITLMA609", "Applied Mathematics", 0),
           ("ITLCM610", "Technical Communication", 0)]


def _split(final):
    cat = min(40.0, round(final * 0.4, 1)); return cat, round(final - cat, 1)


def seed_demo(db_name):
    c = conn(db_name); cur = c.cursor(); pw = generate_password_hash(DEMO_PASSWORD)
    def one(sql, a=()): cur.execute(sql, a); return cur.fetchone()
    def uid(username, full, role, dept=None):
        r = one("SELECT id FROM users WHERE username=%s", (username,))
        if r: return r["id"]
        cur.execute("INSERT INTO users (username, full_name, password_hash, role, department_id) VALUES (%s,%s,%s,%s,%s)", (username, full, pw, role, dept)); return cur.lastrowid
    for d in ("Information Technology", "Civil Engineering"):
        cur.execute("INSERT IGNORE INTO departments (name) VALUES (%s)", (d,))
    it = one("SELECT id FROM departments WHERE name='Information Technology'")["id"]; cv = one("SELECT id FROM departments WHERE name='Civil Engineering'")["id"]
    admin = uid("admin", "System Administrator", "ADMIN"); reg = uid("registrar", "Academic Registrar", "REGISTRAR")
    hod = uid("hod_it", "HoD Information Technology", "HOD", it); hod_cv = uid("hod_civil", "HoD Civil Engineering", "HOD", cv)
    lects = [uid("lect_it1", "Lecturer IT One", "LECTURER", it), uid("lect_it2", "Lecturer IT Two", "LECTURER", it), uid("lect_it3", "Lecturer IT Three", "LECTURER", it)]
    lect_cv = uid("lect_civil", "Lecturer Civil", "LECTURER", cv)
    cur.execute("INSERT IGNORE INTO curriculum_requirements (programme, level, academic_year, required_module_count, required_credits) VALUES ('Information Technology',6,%s,10,120)", (YEAR,))
    mids = {}
    for i, (code, title, core) in enumerate(MODULES):
        r = one("SELECT id FROM modules WHERE code=%s AND academic_year=%s", (code, YEAR))
        if not r:
            cur.execute("INSERT INTO modules (code,title,credits,level,academic_year,department_id,programme,is_core,lecturer_id,created_by) VALUES (%s,%s,12,6,%s,%s,'Information Technology',%s,%s,%s)",
                        (code, title, YEAR, it, core, lects[i % 3], hod)); r = {"id": cur.lastrowid}
        mids[code] = r["id"]
    if not one("SELECT id FROM modules WHERE code='CVLST601' AND academic_year=%s", (YEAR,)):
        cur.execute("INSERT INTO modules (code,title,credits,level,academic_year,department_id,programme,is_core,lecturer_id,created_by) VALUES ('CVLST601','Structural Analysis',12,6,%s,%s,'Civil Engineering',1,%s,%s)", (YEAR, cv, lect_cv, hod_cv))
    # student plan: code -> (modules enrolled, results state, fails, summary)
    plan = {
        "26RP00901": ("all", "FORWARDED", 0, (82, 85, 94, 0, 0)), "26RP00902": ("all", "FORWARDED", 5, (38, 35, 55, 5, 1)),
        "26RP00903": ("all", "FORWARDED", 2, (55, 52, 72, 2, 0)), "26RP00904": ("all", "SUBMITTED", 0, (70, 72, 88, 0, 0)),
        "26RP00905": ("all", "DRAFT", 1, (60, 61, 80, 1, 0)), "26RP00906": ("partial", "FORWARDED", 0, (75, 78, 90, 0, 0)),
        "26RP00907": ("all", "FORWARDED", 1, None), "26RP00908": ("none", None, 0, (65, 66, 85, 0, 0)),
        "26RP00909": ("all", "FORWARDED", 1, (62, 66, 84, 1, 0)), "26RP00910": ("all", "FORWARDED", 3, (45, 41, 66, 3, 1)),
    }
    for n, (code, (enr, state, fails, summ)) in enumerate(plan.items()):
        if one("SELECT id FROM students WHERE student_code=%s", (code,)): continue
        u = uid(code.lower(), f"Student {code}", "STUDENT")
        cur.execute("INSERT INTO students (student_code,user_id,department_id,programme,level,admission_date,created_by) VALUES (%s,%s,%s,'Information Technology',6,'2024-09-02',%s)", (code, u, it, reg)); sid = cur.lastrowid
        codes = [m[0] for m in MODULES] if enr == "all" else ([m[0] for m in MODULES][:6] if enr == "partial" else [])
        for j, mc in enumerate(codes):
            cur.execute("INSERT INTO enrollments (student_id,module_id) VALUES (%s,%s)", (sid, mids[mc])); eid = cur.lastrowid
            failing = j < fails
            final = (30 + (j * 3 + n) % 15) if failing else (58 + (j * 4 + n * 3) % 27)
            cat, sa = _split(float(final))
            if state == "DRAFT" and j >= 5: continue                 # some marks not even entered
            lec = one("SELECT lecturer_id FROM modules WHERE id=%s", (mids[mc],))["lecturer_id"]
            cur.execute("INSERT INTO results (enrollment_id,cat_mark,sa_mark,final_mark,status,entered_by,submitted_at,verified_by,forwarded_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (eid, cat, sa, round(cat + sa, 2), state, lec, None if state == "DRAFT" else "2026-06-20 10:00:00",
                         hod if state == "FORWARDED" else None, "2026-06-25 09:00:00" if state == "FORWARDED" else None))
        if summ is not None:
            cur.execute("INSERT INTO semester_summaries (student_id,academic_year,semester_1_avg,semester_2_avg,attendance,reassessment_modules,previous_repeats,updated_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)", (sid, YEAR, summ[0], summ[1], summ[2], summ[3], summ[4], reg))
        elif code == "26RP00907":                                   # semester summary row with MISSING attendance (blocks prediction)
            cur.execute("INSERT INTO semester_summaries (student_id,academic_year,semester_1_avg,semester_2_avg,attendance,reassessment_modules,previous_repeats,updated_by) VALUES (%s,%s,70,72,NULL,0,0,%s)", (sid, YEAR, reg))
    c.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--seed", action="store_true"); a = ap.parse_args()
    name = os.getenv("DEPLOY_DB_NAME", "student_promotion_deployment")
    init_schema(name); print("schema ready in", name)
    if a.seed:
        seed_demo(name); print(f"synthetic demo data loaded. Demo password for ALL demo users: {DEMO_PASSWORD}")
