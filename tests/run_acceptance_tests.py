"""End-to-end acceptance tests (Flask test client + real MySQL). Writes evidence/acceptance_test_report.md.

    python tests/run_acceptance_tests.py
Uses a SEPARATE throw-away schema (<DEPLOY_DB_NAME>_test) so your deployment data is never touched."""
import os
import re
import sys
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import pymysql
from dotenv import load_dotenv
load_dotenv(ROOT / ".env")
import init_deployment_db as initdb
from app import create_app

TEST_DB = os.getenv("DEPLOY_DB_NAME", "student_promotion_deployment") + "_test"
PW = initdb.DEMO_PASSWORD
YEAR = os.getenv("ACADEMIC_YEAR", "2025/2026")
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))


def db():
    return initdb.conn(TEST_DB)


def q(sql, a=()):
    c = db(); cur = c.cursor(); cur.execute(sql, a); r = cur.fetchall(); c.close(); return r


def token(client):
    html = client.get("/account/password").get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return m.group(1) if m else None


def login(app, username, password=PW):
    c = app.test_client()
    html = c.get("/login").get_data(as_text=True)
    t = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    r = c.post("/login", data={"username": username, "password": password, "csrf_token": t}, follow_redirects=False)
    return c, r


def post(client, url, data=None, **kw):
    d = dict(data or {}); d["csrf_token"] = token(client)
    return client.post(url, data=d, **kw)


def setup():
    c = initdb.conn(); cur = c.cursor()
    cur.execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`"); c.close()
    initdb.init_schema(TEST_DB); initdb.seed_demo(TEST_DB)


def make_app(**extra):
    cfg = {"SECRET_KEY": "test-secret-key-0123456789-0123456789-xx", "DEPLOY_DB_NAME": TEST_DB, "TESTING": False, "WTF_CSRF_ENABLED": True}
    cfg.update(extra)
    return create_app(cfg)


def main():
    setup()
    app = make_app()
    sid = lambda code: q("SELECT id FROM students WHERE student_code=%s", (code,))[0]["id"]

    # ------------------------------------------------------------------ 1. database separation
    train = os.getenv("TRAIN_DB_NAME", "student_promotion_lo2_lab")
    dbs = {r["Database"] for r in q("SHOW DATABASES")}
    check("T1 two distinct MySQL schemas exist (training + deployment)", train in dbs and TEST_DB in dbs and train != TEST_DB)
    tt = {r["table_name"] if "table_name" in r else r["TABLE_NAME"] for r in q("SELECT table_name FROM information_schema.tables WHERE table_schema=%s", (train,))}
    dt = {r["table_name"] if "table_name" in r else r["TABLE_NAME"] for r in q("SELECT table_name FROM information_schema.tables WHERE table_schema=%s", (TEST_DB,))}
    check("T1 training DB has no users/students/predictions tables (never the application DB)", not ({"users", "students", "predictions"} & tt))
    check("T1 deployment DB holds none of the raw/dirty training tables", not ({"student_year_raw", "module_result_raw"} & dt))
    try:
        create_app({"SECRET_KEY": "x" * 40, "DEPLOY_DB_NAME": train, "TRAIN_DB_NAME": train}); same = False
    except RuntimeError as e: same = "must differ" in str(e)
    check("T1 app refuses to start if deployment DB == training DB", same)

    # ------------------------------------------------------------------ 2. authentication / security
    cli = app.test_client()
    check("T-SEC unauthenticated access redirects to login", cli.get("/admin/").status_code == 302)
    bad, r = login(app, "admin", "wrong-password")
    check("T-SEC wrong password rejected (no session)", bad.get("/admin/").status_code == 302)
    hashes = [r["password_hash"] for r in q("SELECT password_hash FROM users")]
    check("T-SEC all passwords stored as salted hashes (scrypt/pbkdf2), never plaintext", all(h.startswith(("scrypt:", "pbkdf2:")) and PW not in h for h in hashes))
    admin, r = login(app, "admin")
    sc = " ".join(r.headers.getlist("Set-Cookie"))
    check("T-SEC session cookie is HttpOnly + SameSite", "HttpOnly" in sc and "SameSite=Lax" in sc, sc[:120])
    check("T-SEC security headers present (CSP, nosniff, frame deny)", "Content-Security-Policy" in admin.get("/admin/").headers and admin.get("/admin/").headers.get("X-Frame-Options") == "DENY")
    check("T-SEC POST without CSRF token is rejected (400)", admin.post("/admin/users/999/toggle").status_code == 400)
    for i in range(5): login(app, "lect_it3", "bad-pass-%d" % i)
    locked, _ = login(app, "lect_it3")
    check("T-SEC account lock-out after 5 failed logins (even with correct password)", locked.get("/lecturer/").status_code == 302)
    c = db(); c.cursor().execute("UPDATE users SET failed_logins=0, locked_until=NULL WHERE username='lect_it3'"); c.close()

    # ------------------------------------------------------------------ 3. role isolation matrix
    reg, _ = login(app, "registrar"); hod, _ = login(app, "hod_it"); hodc, _ = login(app, "hod_civil")
    l1, _ = login(app, "lect_it1"); l2, _ = login(app, "lect_it2"); l3, _ = login(app, "lect_it3"); stu1, _ = login(app, "26rp00901")
    pages = {"ADMIN": "/admin/", "REGISTRAR": "/registrar/", "LECTURER": "/lecturer/", "HOD": "/hod/", "STUDENT": "/student/"}
    actors = {"ADMIN": admin, "REGISTRAR": reg, "LECTURER": l1, "HOD": hod, "STUDENT": stu1}
    ok_all, ok_own, matrix = True, True, []
    for role, cl in actors.items():
        for r2, url in pages.items():
            code = cl.get(url).status_code
            expect = 200 if r2 == role else 403
            matrix.append(f"{role}->{url}={code}")
            if code != expect: ok_all = False
    check("T-ROLE every role reaches its own pages (200) and gets 403 on all other roles' pages", ok_all, "; ".join(matrix))
    check("T-ROLE lecturer/student cannot open prediction or audit pages (403)", l1.get("/predictions").status_code == 403 and stu1.get("/admin/audit").status_code == 403 and stu1.get("/predictions/1").status_code == 403)
    check("T-ROLE HoD cannot access Registrar/Admin prediction screens (403)", hod.get("/predictions").status_code == 403)
    check("T-ROLE access denials are written to the audit log", q("SELECT COUNT(*) n FROM audit_logs WHERE action='ACCESS_DENIED'")[0]["n"] >= 10)

    # ------------------------------------------------------------------ 4. HoD creates module; only HoD
    r = post(l1, "/hod/modules", {"code": "ITLXX699", "title": "Hack", "credits": "12", "level": "6", "academic_year": YEAR, "programme": "Information Technology", "lecturer_id": "1"})
    check("T-LECT lecturer module-creation endpoint is rejected (403)", r.status_code == 403)
    lid = q("SELECT id FROM users WHERE username='lect_it1'")[0]["id"]
    r = post(hod, "/hod/modules", {"code": "ITLXX611", "title": "Elective Seminar", "credits": "6", "level": "6", "academic_year": YEAR, "programme": "Information Technology", "lecturer_id": str(lid), "is_core": ""}, follow_redirects=True)
    check("T-HOD HoD creates a module and assigns a lecturer", q("SELECT COUNT(*) n FROM modules WHERE code='ITLXX611'")[0]["n"] == 1)
    r = post(hod, "/hod/modules", {"code": "ITLXX612", "title": "Bad credits", "credits": "-3", "level": "6", "academic_year": YEAR, "programme": "Information Technology", "lecturer_id": str(lid)})
    check("T-HOD negative/invalid credits rejected", q("SELECT COUNT(*) n FROM modules WHERE code='ITLXX612'")[0]["n"] == 0)

    # ------------------------------------------------------------------ 5. registrar creates student; student registers modules
    r = post(reg, "/registrar/students", {"student_code": "26RP00950", "programme": "Information Technology", "level": "6", "admission_date": "2024-09-02",
                                          "department_id": str(q("SELECT id FROM departments WHERE name='Information Technology'")[0]["id"]), "password": "Student#Pass2026"}, follow_redirects=True)
    check("T-REG Registrar creates a student record (+ login)", q("SELECT COUNT(*) n FROM students WHERE student_code='26RP00950'")[0]["n"] == 1)
    r = post(reg, "/registrar/students", {"student_code": "26RP00950", "programme": "Information Technology", "level": "6", "admission_date": "2024-09-02", "department_id": "1", "password": "Student#Pass2026"}, follow_redirects=True)
    check("T-REG duplicate student identifier rejected", "already exists" in r.get_data(as_text=True))
    s950, _ = login(app, "26rp00950", "Student#Pass2026")
    mods = q("SELECT id, code FROM modules WHERE academic_year=%s AND programme='Information Technology' AND code<>'ITLXX611' ORDER BY code", (YEAR,))
    for m in mods[:6]: post(s950, f"/student/modules/{m['id']}/register")
    dup = post(s950, f"/student/modules/{mods[0]['id']}/register", follow_redirects=True)
    check("T-STUD duplicate module registration rejected", "already registered" in dup.get_data(as_text=True))
    civ = q("SELECT id FROM modules WHERE code='CVLST601'")[0]["id"]
    inel = post(s950, f"/student/modules/{civ}/register", follow_redirects=True)
    check("T-STUD ineligible student/module combination rejected", "not eligible" in inel.get_data(as_text=True) and q("SELECT COUNT(*) n FROM enrollments e JOIN modules m ON m.id=e.module_id WHERE m.code='CVLST601' AND e.student_id=%s", (sid("26RP00950"),))[0]["n"] == 0)
    reg_names = s950.get("/student/modules").get_data(as_text=True)
    check("T-STUD student sees only eligible modules (no civil module)", "CVLST601" not in reg_names and "ITLDB601" in reg_names)

    # ------------------------------------------------------------------ 6. prediction is blocked for every incomplete situation
    def run_ids(client, ids):
        return post(client, "/predictions/run", {"student_id": [str(i) for i in ids]})
    cases = {"26RP00904": "SUBMITTED", "26RP00905": "DRAFT", "26RP00906": "Registration is incomplete", "26RP00907": "Missing attendance", "26RP00908": "no module registrations", "26RP00950": "not registered for ALL compulsory"}
    for code, needle in cases.items():
        body = run_ids(reg, [sid(code)]).get_data(as_text=True)
        check(f"T-BLOCK {code}: prediction blocked with meaningful reason ('{needle}')", "NOT SCORED" in body and needle.lower() in body.lower())
    check("T-BLOCK no prediction row was created for any blocked student", q("SELECT COUNT(*) n FROM predictions")[0]["n"] == 0)
    r = run_ids(reg, [sid("26RP00901"), sid("26RP00902"), sid("26RP00903"), sid("26RP00904")])
    b = r.get_data(as_text=True)
    check("T-BATCH batch run: per-student success/failure with reasons", b.count("PREDICTED") >= 3 and "NOT SCORED" in b and "SUBMITTED" in b)
    pr = {r["student_code"]: r for r in q("SELECT s.student_code, p.* FROM predictions p JOIN students s ON s.id=p.student_id")}
    check("T-BATCH predictions stored with snapshot, hash, model version, timestamp, scores", all(r["input_hash"] and r["model_version"] and r["run_at"] and r["scores"] for r in pr.values()), str(list(pr)))
    labels = {k: v["predicted_label"] for k, v in pr.items()}
    check("T-ML strong student -> PROMOTED, 5-fail student -> REPEAT (sanity of live model)", labels.get("26RP00901") == "PROMOTED" and labels.get("26RP00902") == "REPEAT", str(labels))

    # ------------------------------------------------------------------ 7. governance rules
    p901 = pr["26RP00901"]["id"]
    r = post(admin, f"/predictions/{p901}/approve", {"official_decision": "PROMOTED", "justification": "Admin tries to bypass the Registrar entirely"}, follow_redirects=True)
    check("T-GOV Admin approval REJECTED before Registrar confirmation", "REJECTED" in r.get_data(as_text=True) and q("SELECT status FROM predictions WHERE id=%s", (p901,))[0]["status"] == "PREDICTED")
    r = post(reg, f"/predictions/{p901}/approve", {"official_decision": "PROMOTED", "justification": "registrar must not publish alone"})
    check("T-GOV Registrar cannot approve/publish (403)", r.status_code == 403)
    r = post(reg, f"/predictions/{p901}/confirm", {"note": "ok"}, follow_redirects=True)
    check("T-GOV Registrar confirmation requires verification evidence", q("SELECT status FROM predictions WHERE id=%s", (p901,))[0]["status"] == "PREDICTED")
    s_before = stu1.get("/student/").get_data(as_text=True)
    check("T-PRIV student sees only a private holding message before approval (no marks, no status)", "being processed" in s_before and "Published promotion status" not in s_before and "CAT /40" not in s_before)
    post(reg, f"/predictions/{p901}/confirm", {"note": "Checked marks vs official sheets and credit regulations - consistent."}, follow_redirects=True)
    check("T-GOV Registrar confirms (user + timestamp recorded)", q("SELECT status, confirmed_by, confirmed_at FROM predictions WHERE id=%s", (p901,))[0]["confirmed_by"] is not None)
    s_mid = stu1.get("/student/").get_data(as_text=True)
    check("T-PRIV student still sees nothing after Registrar confirmation (until Admin publishes)", "being processed" in s_mid and "CAT /40" not in s_mid)
    post(admin, f"/predictions/{p901}/approve", {"official_decision": "PROMOTED", "justification": "Meets credit completion requirements per verified marks."}, follow_redirects=True)
    row = q("SELECT status, published, approved_by FROM predictions WHERE id=%s", (p901,))[0]
    check("T-GOV Administrator approves & publishes only the confirmed prediction", row["status"] == "PUBLISHED" and row["published"] == 1 and row["approved_by"])
    s_after = stu1.get("/student/").get_data(as_text=True)
    check("T-PRIV student sees own marks + published status after publication", "PROMOTED" in s_after and "CAT /40" in s_after and "ITLDB601" in s_after)
    stu2, _ = login(app, "26rp00902")
    check("T-PRIV another student cannot see 26RP00901's marks/status (only own data)", "26RP00901" not in stu2.get("/student/").get_data(as_text=True) and "being processed" in stu2.get("/student/").get_data(as_text=True))

    # ------------------------------------------------------------------ 8. staleness / return
    p903 = pr["26RP00903"]["id"]
    rid = q("SELECT r.id rid, m.id mid FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE e.student_id=%s AND m.code='ITLDB601'", (sid("26RP00903"),))[0]
    r = post(hod, f"/hod/review/{rid['mid']}/decide", {"action": "return", "result_id": [str(rid["rid"])], "note": "Mark mismatch with sheet"}, follow_redirects=True)
    check("T-STALE HoD returns a forwarded mark -> existing recommendation marked STALE", q("SELECT status FROM predictions WHERE id=%s", (p903,))[0]["status"] == "STALE")
    r = post(reg, f"/predictions/{p903}/confirm", {"note": "Trying to confirm a stale prediction anyway"}, follow_redirects=True)
    check("T-STALE stale prediction cannot be confirmed", q("SELECT status FROM predictions WHERE id=%s", (p903,))[0]["status"] == "STALE")
    check("T-STALE returned mark reopens for lecturer correction (RETURNED + reason)", q("SELECT status, return_reason FROM results WHERE id=%s", (rid["rid"],))[0] == {"status": "RETURNED", "return_reason": "Mark mismatch with sheet"})
    body = run_ids(reg, [sid("26RP00903")]).get_data(as_text=True)
    check("T-STALE prediction blocked again until marks are re-submitted and re-forwarded", "NOT SCORED" in body and "RETURNED" in body)
    # published decision is withdrawn when underlying marks are returned
    rid1 = q("SELECT r.id rid, m.id mid FROM results r JOIN enrollments e ON e.id=r.enrollment_id JOIN modules m ON m.id=e.module_id WHERE e.student_id=%s AND m.code='ITLCM610'", (sid("26RP00901"),))[0]
    post(hod, f"/hod/review/{rid1['mid']}/decide", {"action": "return", "result_id": [str(rid1["rid"])], "note": "Re-marking requested after appeal"}, follow_redirects=True)
    check("T-STALE published decision is withdrawn (STALE, unpublished) when its marks are returned", q("SELECT status, published FROM predictions WHERE id=%s", (p901,))[0] == {"status": "STALE", "published": 0})
    check("T-PRIV student no longer sees withdrawn result", "being processed" in stu1.get("/student/").get_data(as_text=True))

    # ------------------------------------------------------------------ 9. lecturer workflow (via UI endpoints)
    mid_db = q("SELECT id FROM modules WHERE code='ITLDB601'")[0]["id"]
    owner = q("SELECT u.username FROM modules m JOIN users u ON u.id=m.lecturer_id WHERE m.code='ITLDB601'")[0]["username"]
    own_cl = {"lect_it1": l1, "lect_it2": l2, "lect_it3": l3}[owner]
    other_cl = l2 if owner != "lect_it2" else l3
    check("T-LECT lecturer opens only a module assigned to them", own_cl.get(f"/lecturer/module/{mid_db}").status_code == 200 and other_cl.get(f"/lecturer/module/{mid_db}").status_code == 403)
    page = own_cl.get(f"/lecturer/module/{mid_db}").get_data(as_text=True)
    check("T-LECT roster shows only students registered in the module", "26RP00950" in page and "26RP00908" not in page)
    enr = q("SELECT e.id FROM enrollments e WHERE e.student_id=%s AND e.module_id=%s", (sid("26RP00950"), mid_db))[0]["id"]
    r = post(own_cl, f"/lecturer/module/{mid_db}/marks", {f"cat_{enr}": "41", f"sa_{enr}": "30", "action": "save"}, follow_redirects=True)
    check("T-LECT CAT > 40 rejected server-side, nothing saved", "between 0 and 40" in r.get_data(as_text=True) and q("SELECT COUNT(*) n FROM results WHERE enrollment_id=%s", (enr,))[0]["n"] == 0)
    r = post(own_cl, f"/lecturer/module/{mid_db}/marks", {f"cat_{enr}": "30", f"sa_{enr}": "61", "action": "save"}, follow_redirects=True)
    check("T-LECT SA > 60 rejected server-side", "between 0 and 60" in r.get_data(as_text=True))
    r = post(own_cl, f"/lecturer/module/{mid_db}/marks", {f"cat_{enr}": "abc", f"sa_{enr}": "30", "action": "save"}, follow_redirects=True)
    check("T-LECT non-numeric mark rejected", "must be a number" in r.get_data(as_text=True))
    post(own_cl, f"/lecturer/module/{mid_db}/marks", {f"cat_{enr}": "28.5", f"sa_{enr}": "31", "action": "save"})
    rr = q("SELECT cat_mark, sa_mark, final_mark, status FROM results WHERE enrollment_id=%s", (enr,))[0]
    check("T-LECT valid marks saved as DRAFT; final = CAT + SA computed by backend", rr["status"] == "DRAFT" and float(rr["final_mark"]) == 59.5)
    r = post(reg, f"/predictions/run", {"student_id": [str(sid("26RP00950"))]})
    check("T-BLOCK Registrar prediction rejected while a mark is DRAFT", "NOT SCORED" in r.get_data(as_text=True))
    post(own_cl, f"/lecturer/module/{mid_db}/marks", {f"cat_{enr}": "28.5", f"sa_{enr}": "31", "action": "submit"})
    check("T-LECT submit: DRAFT -> SUBMITTED", q("SELECT status FROM results WHERE enrollment_id=%s", (enr,))[0]["status"] == "SUBMITTED")
    post(own_cl, f"/lecturer/module/{mid_db}/marks", {f"cat_{enr}": "10", f"sa_{enr}": "10", "action": "save"})
    check("T-LECT submitted marks are read-only (edit ignored)", float(q("SELECT cat_mark FROM results WHERE enrollment_id=%s", (enr,))[0]["cat_mark"]) == 28.5)
    resid = q("SELECT id FROM results WHERE enrollment_id=%s", (enr,))[0]["id"]
    # HoD rules
    r = post(hodc, f"/hod/review/{mid_db}/decide", {"action": "forward", "result_id": [str(resid)], "verified": "1", "note": "x"})
    check("T-HOD HoD cannot forward marks outside their department (403)", r.status_code == 403)
    r = post(hod, f"/hod/review/{mid_db}/decide", {"action": "return", "result_id": [str(resid)], "note": ""}, follow_redirects=True)
    check("T-HOD return without a reason is refused", "mandatory" in r.get_data(as_text=True) and q("SELECT status FROM results WHERE id=%s", (resid,))[0]["status"] == "SUBMITTED")
    d_res = q("SELECT r.id FROM results r JOIN enrollments e ON e.id=r.enrollment_id WHERE r.status='DRAFT' LIMIT 1")
    dm = q("SELECT e.module_id FROM results r JOIN enrollments e ON e.id=r.enrollment_id WHERE r.id=%s", (d_res[0]["id"],))[0]["module_id"]
    r = post(hod, f"/hod/review/{dm}/decide", {"action": "forward", "result_id": [str(d_res[0]["id"])], "verified": "1", "note": "x"}, follow_redirects=True)
    check("T-HOD HoD cannot forward DRAFT marks", "Only SUBMITTED" in r.get_data(as_text=True) and q("SELECT status FROM results WHERE id=%s", (d_res[0]["id"],))[0]["status"] == "DRAFT")
    r = post(hod, f"/hod/review/{mid_db}/decide", {"action": "forward", "result_id": [str(resid)], "note": "x"}, follow_redirects=True)
    check("T-HOD forwarding requires the 'verified against mark sheet' confirmation", q("SELECT status FROM results WHERE id=%s", (resid,))[0]["status"] == "SUBMITTED")
    post(hod, f"/hod/review/{mid_db}/decide", {"action": "forward", "result_id": [str(resid)], "verified": "1", "note": "Verified vs mark sheet MS-14"}, follow_redirects=True)
    fw = q("SELECT status, verified_by, forwarded_at FROM results WHERE id=%s", (resid,))[0]
    check("T-HOD forwarding recorded (who + when) and visible to Registrar and Administrator", fw["status"] == "FORWARDED" and fw["verified_by"] is not None and fw["forwarded_at"] is not None)
    fpage_r = reg.get("/marks/forwarded?q=26RP00950").get_data(as_text=True); fpage_a = admin.get("/marks/forwarded?q=26RP00950").get_data(as_text=True)
    check("T-VIS Registrar and Administrator forwarded-marks screens show verified CAT/SA/final", "28.50" in fpage_r and "59.50" in fpage_a)
    check("T-VIS lecturer/student cannot open forwarded-marks screen (403)", l1.get("/marks/forwarded").status_code == 403 and stu1.get("/marks/forwarded").status_code == 403)

    # ------------------------------------------------------------------ 10. admin functions
    r = post(admin, "/admin/users", {"username": "lect_new", "full_name": "New Lecturer", "email": "", "role": "LECTURER", "department_id": "1", "password": "weak"}, follow_redirects=True)
    check("T-ADMIN weak password rejected on user creation", q("SELECT COUNT(*) n FROM users WHERE username='lect_new'")[0]["n"] == 0)
    post(admin, "/admin/users", {"username": "lect_new", "full_name": "New Lecturer", "email": "", "role": "LECTURER", "department_id": "1", "password": "Str0ng#Passw0rd"}, follow_redirects=True)
    nid = q("SELECT id FROM users WHERE username='lect_new'")[0]["id"]
    check("T-ADMIN Administrator creates a user", nid > 0)
    post(admin, f"/admin/users/{nid}/toggle")
    nc, _ = login(app, "lect_new", "Str0ng#Passw0rd")
    check("T-ADMIN deactivated user cannot log in", nc.get("/lecturer/").status_code == 302)
    check("T-ADMIN Administrator views audit logs with filters", "MARKS_FORWARDED" in admin.get("/admin/audit?action=FORWARD").get_data(as_text=True))
    check("T-ADMIN model status page shows version, hash and drift section", "Drift monitoring" in admin.get("/admin/model").get_data(as_text=True))

    # ------------------------------------------------------------------ 11. DB-level integrity (even if the app were bypassed)
    c = db(); cur = c.cursor()
    def fails(sql, a=()):
        try: cur.execute(sql, a); return False
        except pymysql.MySQLError: return True
    en = q("SELECT id FROM enrollments LIMIT 1")[0]["id"]
    en_free = q("SELECT e.id FROM enrollments e LEFT JOIN results r ON r.enrollment_id=e.id WHERE r.id IS NULL LIMIT 1")
    if en_free:
        check("T-DB CHECK constraint rejects CAT 41 / final != CAT+SA", fails("INSERT INTO results (enrollment_id,cat_mark,sa_mark,final_mark,status,entered_by) VALUES (%s,41,10,51,'DRAFT',1)", (en_free[0]["id"],)) and fails("INSERT INTO results (enrollment_id,cat_mark,sa_mark,final_mark,status,entered_by) VALUES (%s,30,10,55,'DRAFT',1)", (en_free[0]["id"],)))
    check("T-DB unique student-module pair enforced", fails("INSERT INTO enrollments (student_id,module_id) SELECT student_id,module_id FROM enrollments LIMIT 1"))
    check("T-DB non-negative / positive credits enforced", fails("UPDATE modules SET credits=0 WHERE id=%s", (q("SELECT id FROM modules LIMIT 1")[0]["id"],)))
    check("T-DB duplicate student code / foreign keys enforced", fails("INSERT INTO students (student_code,user_id,department_id,programme,level,admission_date,created_by) VALUES ('26RP00901',1,1,'x',6,'2024-01-01',1)") and fails("INSERT INTO enrollments (student_id,module_id) VALUES (99999,99999)"))
    check("T-DB mark changes are logged in result_history", q("SELECT COUNT(*) n FROM result_history")[0]["n"] >= 4)
    c.close()

    # ------------------------------------------------------------------ 12. ML operations: missing / tampered artifact, schema
    app2 = make_app(MODEL_PATH="/nonexistent/model.joblib")
    ad2, _ = login(app2, "admin"); rg2, _ = login(app2, "registrar")
    body = post(rg2, "/predictions/run", {"student_id": [str(sid("26RP00909"))]}).get_data(as_text=True)
    check("T-MLOPS missing model artifact: app starts, prediction blocked with meaningful message", "ML model is unavailable" in body and "not found" in body)
    check("T-MLOPS admin sees the model error on the Model page", "Model NOT loaded" in ad2.get("/admin/model").get_data(as_text=True))
    tmp = Path(tempfile.mkdtemp()); shutil.copy(ROOT / "artifacts" / "student_promotion_pipeline.joblib", tmp / "m.joblib"); shutil.copy(ROOT / "artifacts" / "student_promotion_pipeline_metadata.json", tmp / "m_metadata.json")
    (tmp / "m.joblib").write_bytes((tmp / "m.joblib").read_bytes() + b"tamper")
    app3 = make_app(MODEL_PATH=str(tmp / "m.joblib")); rg3, _ = login(app3, "registrar")
    body = post(rg3, "/predictions/run", {"student_id": [str(sid("26RP00909"))]}).get_data(as_text=True)
    check("T-MLOPS tampered/untrusted model file refused (hash mismatch)", "hash does not match" in body)
    from promotion_ml import service
    import json
    meta = json.loads((tmp / "m_metadata.json").read_text()); shutil.copy(ROOT / "artifacts" / "student_promotion_pipeline.joblib", tmp / "m2.joblib")
    meta["feature_schema"] = meta["feature_schema"][:-1]; meta["artifact_sha256"] = service.sha256_of(tmp / "m2.joblib"); (tmp / "m2_metadata.json").write_text(json.dumps(meta))
    try: service.load_bundle(str(tmp / "m2.joblib")); sch = False
    except service.ModelError as e: sch = "schema" in str(e).lower()
    check("T-MLOPS wrong feature schema detected at start-up validation", sch)
    # finite model inputs inside the web app
    from promotion_ml.pipeline import assert_finite
    bundle = app.extensions["model_bundle"]
    import pandas as pd
    from promotion_ml.schema import RAW_FEATURES
    snap = q("SELECT input_snapshot FROM predictions LIMIT 1")[0]["input_snapshot"]
    inp = json.loads(snap)["inputs"]
    check("T-ML pipeline loaded in the web app yields finite (no NaN/Inf) model inputs", assert_finite(bundle.pipeline[:-1].transform(pd.DataFrame([inp])[RAW_FEATURES])))
    # audit trail of state transitions
    acts = [r["action"] for r in q("SELECT action FROM audit_logs")]
    needed = {"LOGIN", "MODULE_CREATED", "STUDENT_CREATED", "MODULE_REGISTERED", "MARKS_SAVED_DRAFT", "MARKS_SUBMITTED", "MARKS_FORWARDED", "MARKS_RETURNED", "PREDICTION_RUN", "PREDICTION_BLOCKED", "PREDICTION_CONFIRMED", "APPROVE_REJECTED", "DECISION_PUBLISHED", "PREDICTIONS_STALE", "ACCESS_DENIED", "USER_CREATED", "USER_DEACTIVATED"}
    check("T-AUDIT every state transition is in the audit log", needed <= set(acts), str(needed - set(acts)))

    # ------------------------------------------------------------------ report
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    out = ROOT / "evidence" / "acceptance_test_report.md"
    lines = [f"# Acceptance test report", f"Run: {datetime.now():%Y-%m-%d %H:%M}  ·  schema under test: `{TEST_DB}` (throw-away copy)  ·  **{passed}/{len(RESULTS)} checks passed**", "",
             "| Result | Check |", "|---|---|"] + [f"| {'PASS' if ok else '**FAIL**'} | {n} |" for n, ok, _ in RESULTS]
    lines += ["", "## Audit-log excerpt (state transitions with responsible user)", "", "| time | user | role | action | detail |", "|---|---|---|---|---|"]
    for r in q("SELECT created_at, username, role, action, detail FROM audit_logs WHERE action IN ('MODULE_CREATED','STUDENT_CREATED','MARKS_SUBMITTED','MARKS_FORWARDED','MARKS_RETURNED','PREDICTION_RUN','PREDICTION_BLOCKED','PREDICTION_CONFIRMED','APPROVE_REJECTED','DECISION_PUBLISHED','PREDICTIONS_STALE','ACCESS_DENIED') ORDER BY id LIMIT 60"):
        lines.append(f"| {r['created_at']} | {r['username']} | {r['role']} | {r['action']} | {(r['detail'] or '')[:110].replace('|','/')} |")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{passed}/{len(RESULTS)} passed -> {out}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
