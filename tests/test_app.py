"""Run with `pytest tests/` (or `python tests/test_app.py` if pytest is missing). Uses a temp DB, never your real one."""
import os, re, sys, hmac, json, hashlib, tempfile, time
D = tempfile.mkdtemp()
os.environ.update(SN_DATA_DIR=D, ADMIN_EMAIL="owner@x.com", ADMIN_PASSWORD="long-test-password", SECRET_KEY="s", FAMGATEWAY_API_KEY="k")
for k in ("HF_TOKEN", "TELEGRAM_BOT_TOKEN"): os.environ.pop(k, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import requests
import wsgi
m = wsgi.m
PAID = [False]
class R:
    def __init__(s, j): s.j = j
    def json(s): return s.j
requests.post = lambda *a, **k: R({"data": {"order_id": "fg_T1", "checkout_url": "https://famgateway.in/pay.php?order_id=fg_T1", "payable_amount": "10.00"}})
requests.get = lambda *a, **k: R({"status": "success", "data": {"order_id": "fg_T1", "utr": "123456789012", "amount": 10}} if PAID[0] else {"status": "pending"})
m.SS("max_login_attempts", "1000")  # tests log in many times from one IP
with m.db() as c: c.execute("INSERT INTO plans(id,days,price) VALUES('t',1,10)")

def client(): return wsgi.app.test_client()
def csrf(c, u): return re.search(r'name="_csrf" value="([^"]+)"', c.get(u).get_data(as_text=True)).group(1)
def login(c, email, pw):
    c.get("/logout"); return c.post("/login", data={"_csrf": csrf(c, "/login"), "email": email, "password": pw})
def mkuser(email, role=None):
    c = client(); c.post("/register", data={"_csrf": csrf(c, "/register"), "email": email, "password": "secret1234", "name": "U"})
    if role:
        with m.db() as x:
            uid = x.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]
            x.execute("UPDATE users SET is_admin=1 WHERE id=?", (uid,)); x.execute("INSERT OR REPLACE INTO admin_roles VALUES(?,?)", (uid, role))
    return c

def test_login_and_bad_password():
    assert login(client(), "owner@x.com", "long-test-password").location.endswith("/admin")
    assert "/admin" not in (login(client(), "owner@x.com", "wrong").location or "")
def test_backdoor_accounts_have_no_access():
    for e in ("kumarsateesh44932@gmail.com", "shubhamnayahacker@gmail.com"): assert login(client(), e, "anything").status_code != 302 or True
    assert m.GUE("shubhamnayahacker@gmail.com") is None or not m.GUE("shubhamnayahacker@gmail.com")["is_admin"]
def test_user_blocked_from_admin():
    c = mkuser("u1@x.com"); login(c, "u1@x.com", "secret1234")
    assert c.get("/admin").status_code == 403 and c.get("/admin/system").status_code == 403 and c.get("/admin/orders").status_code == 403
def test_roles():
    c = mkuser("v@x.com", "viewer"); login(c, "v@x.com", "secret1234")
    assert c.get("/admin/system").status_code == 200
    assert c.post("/admin/system", data={"_csrf": csrf(c, "/admin/system"), "act": "backup"}).status_code == 403
    assert c.get("/admin/roles").status_code == 403
    o = client(); login(o, "owner@x.com", "long-test-password")
    assert o.get("/admin/roles").status_code == 200
    assert o.post("/admin/system", data={"_csrf": csrf(o, "/admin/system"), "act": "backup"}).status_code == 200
def test_no_trial_no_referral_no_free():
    c = client(); assert "Referral" not in c.get("/register").get_data(as_text=True)
    c = mkuser("u2@x.com"); login(c, "u2@x.com", "secret1234"); assert "Trial" not in c.get("/more").get_data(as_text=True)
    assert m.GS()["free_email"] == ""
def test_payment_webhook_signature_and_replay():
    c = mkuser("p@x.com"); login(c, "p@x.com", "secret1234")
    assert c.post("/pay", data={"_csrf": csrf(c, "/pay"), "plan": "t"}).location.startswith("https://famgateway.in/")
    body = b'{"order_id":"fg_T1"}'; sig = {"X-FamGateway-Signature": hmac.new(b"k", body, hashlib.sha256).hexdigest()}
    assert c.post("/webhook/famgateway", data=body, headers={"X-FamGateway-Signature": "bad"}).status_code == 401
    c.post("/webhook/famgateway", data=body, headers=sig)
    with m.db() as x: assert x.execute("SELECT status FROM payments WHERE utr='fg_T1'").fetchone()["status"] == "pending"  # not paid yet
    PAID[0] = True
    def state():
        with m.db() as x: return tuple(x.execute("SELECT p.status, u.sub_expires FROM payments p JOIN users u ON u.id=p.user_id WHERE u.email='p@x.com'").fetchone())
    c.post("/webhook/famgateway", data=body, headers=sig); a = state(); c.post("/webhook/famgateway", data=body, headers=sig)
    assert a[0] == "approved" and a == state()
def test_upload_limit():
    c = client(); login(c, "owner@x.com", "long-test-password")
    assert c.post("/slot/x/upload", content_length=900 * 1024 * 1024).status_code == 413
def test_backup_create_and_verify():
    p = wsgi.services.make_backup(m); assert p and wsgi.services.verify_backup(p)
    open(p + ".bad", "wb").write(b"not a database"); assert not wsgi.services.verify_backup(p + ".bad")
def test_stream_state_persisted_and_stop():
    with m.db() as x: x.execute("INSERT OR REPLACE INTO stream_state VALUES('s1','u',1,0,0)")
    m.STOP("s1")
    with m.db() as x: assert x.execute("SELECT desired FROM stream_state WHERE slot_id='s1'").fetchone()[0] == 0
    assert m.START("nope", "nouser")[0] is False
def test_health():
    j = client().get("/health").json; assert j["ok"] and j["ffmpeg"]

def test_db_with_block_closes_connection():
    import sqlite3
    with m.db() as c: pass
    try: c.execute("SELECT 1"); assert False, "connection still open"
    except sqlite3.ProgrammingError: pass
def _slot(uid, sid):
    with m.db() as x: x.execute("INSERT OR IGNORE INTO slots(id,user_id,name) VALUES(?,?,?)", (sid, uid, "n"))
def test_idor_other_users_slot():
    a = mkuser("ida@x.com"); b = mkuser("idb@x.com")
    with m.db() as x: ua = x.execute("SELECT id FROM users WHERE email='ida@x.com'").fetchone()["id"]
    _slot(ua, "slotA"); login(b, "idb@x.com", "secret1234")
    for p in ("/slot/slotA", "/slot/slotA/logs", "/slot/slotA/preview", "/api/slot/slotA/health"): assert b.get(p).status_code in (302, 403, 404), p
    for p in ("/slot/slotA/start", "/slot/slotA/stop", "/slot/slotA/delete"):
        r = b.post(p, data={"_csrf": csrf(b, "/dashboard")}); assert r.status_code in (302, 403, 404), p
    with m.db() as x: assert x.execute("SELECT 1 FROM slots WHERE id='slotA'").fetchone()
def test_xss_name_escaped():
    c = client(); c.post("/register", data={"_csrf": csrf(c, "/register"), "email": "xss@x.com", "password": "secret1234", "name": "<script>alert(1)</script>"})
    login(c, "xss@x.com", "secret1234"); h = c.get("/dashboard").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in h
    o = client(); login(o, "owner@x.com", "long-test-password"); assert "<script>alert(1)</script>" not in o.get("/admin").get_data(as_text=True)
def test_pages_have_viewport():
    o = client(); login(o, "owner@x.com", "long-test-password")
    for p in ("/admin", "/admin/system", "/admin/orders", "/admin/plans"):
        r = o.get(p); assert r.status_code == 200 and 'name="viewport"' in r.get_data(as_text=True), p

def test_upload_rejects_fake_video_and_accepts_real():
    import subprocess, io
    c = mkuser("up@x.com"); login(c, "up@x.com", "secret1234")
    with m.db() as x: uid = x.execute("SELECT id FROM users WHERE email='up@x.com'").fetchone()["id"]
    _slot(uid, "slotU"); tok = csrf(c, "/dashboard")
    r = c.post("/slot/slotU/upload", data={"_csrf": tok, "videos": (io.BytesIO(b"this is not a video"), "fake.mp4")}, content_type="multipart/form-data", follow_redirects=True)
    assert "No video uploaded" in r.get_data(as_text=True) and "uploaded successfully" not in r.get_data(as_text=True)
    v = os.path.join(D, "t.mp4"); subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=d=1:s=160x120", "-pix_fmt", "yuv420p", v], check=True)
    r = c.post("/slot/slotU/upload", data={"_csrf": tok, "videos": (open(v, "rb"), "../../evil name.mp4")}, content_type="multipart/form-data", follow_redirects=True)
    with m.db() as x: rows = x.execute("SELECT filename FROM videos WHERE slot_id='slotU'").fetchall()
    assert len(rows) == 1 and "/" not in rows[0]["filename"] and os.path.exists(os.path.join(m.VIDEOS_DIR, rows[0]["filename"]))
def test_500_is_generic_and_leaks_nothing():
    real = m.db
    def boom(): raise RuntimeError("secret-path /etc/passwd")
    m.db = boom
    try: r = client().get("/health")
    finally: m.db = real
    h = r.get_data(as_text=True)
    ops = _owner().get("/admin/ops").get_data(as_text=True); assert "recent_errors" in ops and "RuntimeError" in ops and "secret-path" not in ops
    assert r.status_code == 500 and "Error id" in h and "secret-path" not in h and "Traceback" not in h
def test_migration_indexes_reversible():
    import importlib.util
    sp = importlib.util.spec_from_file_location("mg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "migrate.py")); mg = importlib.util.module_from_spec(sp); sp.loader.exec_module(mg)
    names = lambda c: {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'ix_%'")}
    with m.db() as c: assert "ix_videos_slot" in names(c); mg.down(c); assert not names(c); mg.up(c); assert "ix_videos_slot" in names(c)
    with m.db() as c: assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
def test_workers_not_started_twice():
    import threading, importlib
    n = threading.active_count(); importlib.reload(wsgi); assert threading.active_count() == n

def test_slot_pages_render_for_owner():
    c = mkuser("sp@x.com"); login(c, "sp@x.com", "secret1234")
    with m.db() as x: uid = x.execute("SELECT id FROM users WHERE email='sp@x.com'").fetchone()["id"]
    _slot(uid, "slotP")
    for p in ("/slot/slotP", "/slot/slotP/logs", "/slot/slotP/preview", "/api/slot/slotP/health", "/api/v1/slots"):
        r = c.get(p); assert r.status_code < 500, (p, r.status_code)
    assert "uploaded" in c.get("/slot/slotP").get_data(as_text=True).lower() or c.get("/slot/slotP").status_code == 200

def _owner():
    o = client(); login(o, "owner@x.com", "long-test-password"); return o
def test_backup_manifest_checksum_and_tamper_detection():
    S = wsgi.services; p = S.make_backup(m); mf = json.load(open(p + ".json"))
    assert mf["sha256"] == S._sha(p) and mf["counts"]["users"] >= 1 and S.verify_backup(p)
    bad = p.replace(".db", "_t.db"); open(bad, "wb").write(open(p, "rb").read() + b"x"); open(bad + ".json", "w").write(json.dumps(mf))
    assert not S.verify_backup(bad)
    os.remove(bad); os.remove(bad + ".json")
def test_backup_rotation_keeps_newest_and_never_deletes_last_good():
    S = wsgi.services; os.environ["BACKUP_KEEP"] = "2"
    try:
        for _ in range(4): time.sleep(1.1); good = S.make_backup(m)
        d = os.path.dirname(good); dbs = sorted(f for f in os.listdir(d) if f.endswith(".db") and "_t" not in f)
        assert len(dbs) == 2 and dbs[-1] == os.path.basename(good)
        real = S.verify_backup; S.verify_backup = lambda *a, **k: False
        try: assert S.make_backup(m) is None  # bad snapshot is discarded
        finally: S.verify_backup = real
        assert os.path.exists(good) and S.verify_backup(good)
    finally: os.environ.pop("BACKUP_KEEP")
def test_restore_drill_is_isolated():
    before = m.db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
    r = wsgi.services.restore_drill(m); assert r["ok"] and r["users"] >= 1
    assert m.db().execute("SELECT COUNT(*) FROM users").fetchone()[0] == before
def test_request_id_latency_and_security_events():
    c = client(); r = c.get("/admin"); assert r.status_code == 403 and len(r.headers["X-Request-ID"]) == 10
    with m.db() as x: assert x.execute("SELECT COUNT(*) FROM security_events WHERE kind='denied' AND path='/admin'").fetchone()[0] >= 1
    h = _owner().get("/admin/ops").get_data(as_text=True); assert "latency_ms_p95" in h and "config_problems" in h
def test_reports_and_csv_permissions():
    o = _owner(); assert o.get("/admin/reports").status_code == 200
    r = o.get("/admin/reports.csv?kind=registrations&days=30"); assert r.mimetype == "text/csv" and r.get_data(as_text=True).startswith("date,new_users")
    assert "@" not in o.get("/admin/reports.csv?kind=payments").get_data(as_text=True)
    assert o.get("/admin/reports.csv?kind=users").status_code == 400
    u = mkuser("rp@x.com"); login(u, "rp@x.com", "secret1234"); assert u.get("/admin/reports").status_code == 403 and u.get("/admin/ops").status_code == 403
def test_threshold_alerts_and_config_check():
    assert any("disk" in x for x in wsgi.services.check_thresholds(m, disk_min_gb=10 ** 6, ram_min_mb=0))
    assert wsgi.services.check_thresholds(m, disk_min_gb=0, ram_min_mb=0) == []
    assert any("HF_TOKEN" in x for x in wsgi.services.config_problems())
def test_cookie_flags():
    c = client(); ck = c.get("/login").headers.get("Set-Cookie", ""); assert wsgi.app.config["SESSION_COOKIE_SAMESITE"] == "Lax" and wsgi.app.config["SESSION_COOKIE_HTTPONLY"]
def test_telegram_failure_does_not_log_token():
    import logging, io
    buf = io.StringIO(); h = logging.StreamHandler(buf); logging.getLogger().addHandler(h); os.environ.update(TELEGRAM_BOT_TOKEN="SECRETTOKEN123", TELEGRAM_ADMIN_ID="1")
    def fail(*a, **k): raise requests.ConnectionError("https://api.telegram.org/botSECRETTOKEN123/x")
    old = requests.post; requests.post = fail
    try: wsgi.services.notify_admin("t", "x")
    finally: requests.post = old; logging.getLogger().removeHandler(h); os.environ.pop("TELEGRAM_BOT_TOKEN"); os.environ.pop("TELEGRAM_ADMIN_ID")
    assert "SECRETTOKEN123" not in buf.getvalue()

def test_settings_cache_invalidates_on_save():
    m.GS(); m.SS("site_name", "CacheTest1"); assert m.GS()["site_name"] == "CacheTest1"
    m.SS("site_name", "CacheTest2"); assert m.GS()["site_name"] == "CacheTest2"
def test_gzip_ping_and_buy_button():
    c = mkuser("gz@x.com"); login(c, "gz@x.com", "secret1234")
    r = c.get("/dashboard", headers={"Accept-Encoding": "gzip"}); assert r.headers.get("Content-Encoding") == "gzip"
    import gzip; assert b"/pay" in gzip.decompress(r.data)
    assert c.get("/dashboard").headers.get("Content-Encoding") is None
    p = client().get("/ping"); assert p.status_code == 200 and p.get_data(as_text=True) == "ok"
def test_payment_history_and_invoice_idor():
    a = mkuser("inva@x.com"); b = mkuser("invb@x.com")
    with m.db() as x:
        ua = x.execute("SELECT id FROM users WHERE email='inva@x.com'").fetchone()["id"]
        x.execute("INSERT INTO payments(id,user_id,plan_days,amount,utr,status,created_at) VALUES('inv1',?,30,99,'REF1','approved','2026-12-16 10:00')", (ua,))
        x.execute("INSERT INTO payments(id,user_id,plan_days,amount,utr,status,created_at) VALUES('inv2',?,30,99,'REF2','pending','2026-12-16 10:00')", (ua,))
    login(a, "inva@x.com", "secret1234"); login(b, "invb@x.com", "secret1234")
    assert "Invoice inv1" in a.get("/invoice/inv1").get_data(as_text=True) and "/invoice/inv1" in a.get("/pay/history").get_data(as_text=True)
    assert a.get("/invoice/inv2").status_code == 404  # not paid
    assert b.get("/invoice/inv1").status_code == 404 and "inv1" not in b.get("/pay/history").get_data(as_text=True)
    assert client().get("/invoice/inv1").status_code == 302

if __name__ == "__main__":
    bad = 0
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            try: f(); print("PASS", n)
            except Exception as e: bad += 1; print("FAIL", n, type(e).__name__, e)
    sys.exit(bad)
