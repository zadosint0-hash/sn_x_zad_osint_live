"""SN MAFIA X H4X services: payments, themes, AI help, HF backup, roles, stream supervisor, Telegram, admin pages."""
import os, re, time, hmac, hashlib, uuid, html, shutil, sqlite3, logging, threading, datetime, requests
"""FamGateway adapter (https://famgateway.in/docs.php). Activation only after server-side verify."""
import os, time, uuid, hmac, hashlib, threading, html, logging, requests
BASE = "https://famgateway.in"
log = logging.getLogger("fam")

def register_fam(m):
    app = m.app
    key = os.environ.get("FAMGATEWAY_API_KEY", "")
    with m.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS fam_orders(order_id TEXT PRIMARY KEY, payment_id TEXT, expected REAL, url TEXT, created REAL, notified INTEGER DEFAULT 0)")

    def telegram(text):
        try: notify_admin("Payment", text)
        except Exception: log.warning("Telegram alert failed")

    def settle(order_id):
        """Idempotent: asks FamGateway, activates at most once. True only if this call activated."""
        with m.db() as c:
            o = c.execute("SELECT f.*, p.user_id, p.plan_days, p.status FROM fam_orders f JOIN payments p ON p.id=f.payment_id WHERE order_id=?", (order_id,)).fetchone()
        if not o or o["status"] != "pending": return False
        try:
            j = requests.get(f"{BASE}/api/verify-order.php", params={"order_id": order_id}, headers={"X-Api-Key": key}, timeout=15).json()
            d = j.get("data") or {}
            paid = (j.get("status") == "success" and d.get("status", "success") == "success" and d.get("order_id") == order_id
                    and d.get("utr") and float(d["amount"]) + 0.001 >= o["expected"])
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            log.warning("verify failed for %s", order_id); return False
        if not paid: return False
        try:
            with m.db() as c:
                if c.execute("UPDATE payments SET status='approved', utr=? WHERE id=? AND status='pending'", (str(d["utr"]), o["payment_id"])).rowcount != 1:
                    return False
                c.execute("UPDATE users SET sub_expires=MAX(COALESCE(sub_expires,0), ?) + ? WHERE id=?", (time.time(), o["plan_days"] * 86400, o["user_id"]))
        except m.sqlite3.IntegrityError:
            telegram(f"Duplicate UTR on order {order_id}. Review manually."); return False
        m.NT(o["user_id"], "Payment Approved", "Your subscription is active.")
        telegram(f"Paid: order {order_id}, Rs {o['expected']}")
        return True

    @app.route("/pay", methods=["GET", "POST"])
    def fam_pay():
        uid = m.session.get("uid")
        if not uid or not m.RU(uid): return m.redirect("/login")
        if m.request.method == "POST":
            if not m.VCSRF(): m.abort(403)
            if not key: m.abort(503, "Payment gateway not configured")
            with m.db() as c:
                plan = c.execute("SELECT * FROM plans WHERE id=?", (m.request.form.get("plan"),)).fetchone()
                open_ = c.execute("SELECT f.url FROM fam_orders f JOIN payments p ON p.id=f.payment_id WHERE p.user_id=? AND p.status='pending' AND f.created>?", (uid, time.time() - 290)).fetchone()
            if open_: return m.redirect(open_["url"])
            if not plan: m.abort(400)
            price, cp, disc = float(plan["price"]), None, 0
            code = m.request.form.get("coupon", "").strip().upper()
            if code:
                ok, msg, cp, disc = m.VC(code, uid, price)
                if not ok: m.flash(msg, "error"); return m.redirect("/pay")
                price = max(1.0, price - disc)
            body = {"amount": price, "customer_name": uid}
            public = os.environ.get("PUBLIC_URL", "").rstrip("/")
            if public: body.update(webhook_url=public + "/webhook/famgateway", redirect_url=public + "/pay")
            try:
                d = requests.post(f"{BASE}/api/create-order", json=body, headers={"X-Api-Key": key}, timeout=15).json()["data"]
                oid, url, amt = d["order_id"], d["checkout_url"], float(d["payable_amount"])
                if not url.startswith(BASE + "/"): raise ValueError("bad checkout url")
            except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
                m.flash("Could not create payment order. Try again.", "error"); return m.redirect("/pay")
            pid = uuid.uuid4().hex[:12]
            with m.db() as c:
                c.execute("INSERT INTO payments(id,user_id,plan_days,amount,utr,status,created_at,original_amount) VALUES(?,?,?,?,?,'pending',?,?)",
                          (pid, uid, plan["days"], amt, oid, time.strftime("%Y-%m-%d %H:%M"), plan["price"]))
                c.execute("INSERT INTO fam_orders(order_id,payment_id,expected,url,created) VALUES(?,?,?,?,?)", (oid, pid, amt, url, time.time()))
            if cp: m.CC(cp["id"], uid, pid)
            return m.redirect(url)
        with m.db() as c: plans = c.execute("SELECT * FROM plans ORDER BY sort_order, days").fetchall()
        token = m.CSRF()
        notice = "" if key else "<div class='card'>Auto payment is not set up yet. Admin: set FAMGATEWAY_API_KEY in Render.</div>"
        cards = "".join(f'<form method="POST" class="card"><input type="hidden" name="_csrf" value="{token}"><h3>{int(p["days"])} days</h3><p>₹{p["price"]:.0f} {html.escape(p["tag"] or "")}</p><input name="coupon" placeholder="Coupon (optional)"><button class="btn btn-primary" name="plan" value="{html.escape(p["id"])}">Pay with UPI</button></form>' for p in plans)
        return m.render("Pay", notice + f'<div class="grid grid-2">{cards}</div><a href="/pay/history">My payments</a> | <a href="/more">Themes, AI help</a>')

    @app.route("/webhook/famgateway", methods=["POST"])
    def fam_webhook():
        sig = m.request.headers.get("X-FamGateway-Signature", "")
        raw = m.request.get_data()
        if not key or not hmac.compare_digest(hmac.new(key.encode(), raw, hashlib.sha256).hexdigest().encode(), sig.encode()):
            m.abort(401)
        data = m.request.get_json(force=True, silent=True) or {}
        settle(str(data.get("order_id", "")))  # body is only a hint; verify API decides
        return {"status": "ok"}

    def poller():
        while True:
            try:
                with m.db() as c:
                    rows = c.execute("SELECT f.* FROM fam_orders f JOIN payments p ON p.id=f.payment_id WHERE p.status='pending' AND f.notified=0").fetchall()
                for r in rows:
                    if not settle(r["order_id"]) and time.time() - r["created"] > 300:
                        telegram(f"Unconfirmed after 5 min: order {r['order_id']}, Rs {r['expected']}. Check your bank/FamApp, then approve or reject in the admin panel.")
                        with m.db() as c: c.execute("UPDATE fam_orders SET notified=1 WHERE order_id=?", (r["order_id"],))
            except Exception: log.exception("poller")
            time.sleep(20)
    threading.Thread(target=poller, daemon=True).start()


"""Themes, upload limit, Gemini help, Hugging Face backup, health."""
import os, time, html, shutil, sqlite3, threading, logging
log = logging.getLogger("extras")
REPO = os.environ.get("HF_REPO", "zadosint98/SN_MAFIA_X_H4X_VIDEOS")
# name: (background, surface, text, muted, accent, accent2)
THEMES = {n: v.split() for n, v in {
 "red-black":"#0b0000 #1c0707 #fff #c99 #ff2b2b #8b0000", "white-red":"#fff5f5 #ffffff #1a0505 #855 #d61f1f #ff6b6b",
 "dark":"#0d1117 #161b22 #fff #8b949e #58a6ff #a371f7", "light":"#f5f7fa #ffffff #111 #667 #2563eb #7c3aed",
 "neon":"#05080f #0f1726 #fff #8b9bb4 #00e5ff #7c3aed", "matrix":"#000 #07140a #d7ffd7 #6a9 #00ff66 #008f39",
 "gold":"#0e0b03 #1c1707 #fff6d5 #bba #ffc400 #b8860b", "purple":"#0d0618 #1b0f2e #fff #b9a #a855f7 #ec4899",
 "ocean":"#03121f #082238 #e6f6ff #8ab #0ea5e9 #14b8a6", "sunset":"#1a0a08 #2b120e #fff #c9a #ff7a18 #ff3d77",
 "forest":"#07120b #102016 #efe #8a9 #22c55e #84cc16", "pink":"#fff0f6 #ffffff #3b0a24 #956 #ec4899 #8b5cf6",
 "steel":"#111418 #1d232b #eee #99a #94a3b8 #64748b", "coffee":"#140f0c #241b15 #f6ede4 #a98 #d97706 #92400e",
 "ice":"#eef9ff #ffffff #062033 #578 #0284c7 #06b6d4"}.items()}

_THEME_CACHE = {}

def register_extras(m):
    app = m.app
    with m.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS user_theme(user_id TEXT PRIMARY KEY, theme TEXT)")

    def user():
        uid = m.session.get("uid")
        return m.RU(uid) if uid else None

    @app.after_request
    def theme_css(r):
        uid = m.session.get("uid")
        if not uid or r.mimetype != "text/html" or r.direct_passthrough: return r
        row = _THEME_CACHE.get(uid)
        if row is None:
            with m.db() as c: row = c.execute("SELECT theme FROM user_theme WHERE user_id=?", (uid,)).fetchone() or {"theme": ""}
            _THEME_CACHE[uid] = row = {"theme": row["theme"]}
        if row and row["theme"] in THEMES:
            bg, sf, tx, mu, a, a2 = THEMES[row["theme"]]
            css = f"<style>:root,body{{--bg:{bg}!important;--surface:{sf}!important;--surface-2:{sf}!important;--text:{tx}!important;--text-3:{mu}!important;--accent:{a}!important;--accent-2:{a2}!important;--glow:{a}!important}}</style>"
            r.set_data(r.get_data(as_text=True).replace("</body>", css + "</body>", 1))
        return r

    @app.before_request
    def limits():
        p = m.request.path
        if m.request.method == "POST" and p.startswith("/slot/") and p.endswith("/upload"):
            mb = int(os.environ.get("MAX_UPLOAD_MB", "700"))
            if (m.request.content_length or 0) > mb * 1024 * 1024 + 65536:
                m.abort(413, f"Ek baar me max {mb} MB")

    @app.route("/more", methods=["GET", "POST"])
    def more():
        u = user()
        if not u: return m.redirect("/login")
        answer = ""
        if m.request.method == "POST":
            if not m.VCSRF(): m.abort(403)
            act = m.request.form.get("act")
            if act == "theme" and m.request.form.get("theme") in THEMES:
                with m.db() as c: c.execute("INSERT OR REPLACE INTO user_theme VALUES(?,?)", (u["id"], m.request.form["theme"]))
                _THEME_CACHE.pop(u["id"], None)
                return m.redirect("/more")
            if act == "ask": answer = ask(u["id"], m.request.form.get("q", "")[:800])
        t = m.CSRF(); hid = f'<input type="hidden" name="_csrf" value="{t}">'
        opts = "".join(f"<option>{n}</option>" for n in THEMES)
        return m.render("More", f'''<form method="POST" class="card">{hid}<h3>Theme</h3><select name="theme">{opts}</select> <button class="btn btn-primary" name="act" value="theme">Save</button></form>

<form method="POST" class="card">{hid}<h3>AI Support</h3><textarea name="q" required maxlength="800"></textarea><button class="btn btn-primary" name="act" value="ask">Poocho</button><p style="white-space:pre-wrap">{html.escape(answer)}</p></form>''')

    def ask(uid, q):
        if not m.check_rate_limit(f"ai:{uid}", 10, 3600): return "Limit khatam, 1 ghante baad try karo."
        try: r = generate_text("You are support for a YouTube live-streaming panel (pages /dashboard, /new-slot, /pay, /support). Never invent account data. Reply in Hinglish, briefly.\nUser: " + q)
        except Exception: r = {}
        return r["text"] if r.get("success") else "AI abhi available nahi. /support use karo."

    @app.route("/health")
    def health():
        try:
            with m.db() as c: c.execute("SELECT 1")
        except sqlite3.Error: return {"ok": False}, 503
        return {"ok": True, "ffmpeg": bool(shutil.which("ffmpeg")), "disk_free_gb": round(shutil.disk_usage(m.DATA_DIR).free / 1e9, 1)}

    if os.environ.get("HF_TOKEN"): threading.Thread(target=hf_sync, args=(m,), daemon=True).start()

def put(api, path, dest):
    for i in range(3):
        try:
            api.upload_file(path_or_fileobj=path, path_in_repo=dest, repo_id=REPO, repo_type="dataset")
            if api.file_exists(REPO, dest, repo_type="dataset"): return True
        except Exception as e: log.warning("HF upload %s try %d: %s", dest, i + 1, type(e).__name__)
        time.sleep(2 ** (i + 1))
    return False

def hf_api():
    from huggingface_hub import HfApi
    api = HfApi(token=os.environ["HF_TOKEN"])
    api.create_repo(REPO, repo_type="dataset", private=True, exist_ok=True)
    if not api.repo_info(REPO, repo_type="dataset").private: raise RuntimeError("HF repo is public; make it private")
    return api

def restore(data_dir):
    """Before startup: fetch DB and videos if the disk was wiped. Fails loudly, so a blank DB never overwrites the backup."""
    db = os.path.join(data_dir, "sn_stream.db")
    if not os.environ.get("HF_TOKEN") or os.path.exists(db): return
    from huggingface_hub import hf_hub_download
    files = hf_api().list_repo_files(REPO, repo_type="dataset")
    for f in [x for x in files if x.startswith("videos/")] + (["sn_stream.db"] if "sn_stream.db" in files else []):
        hf_hub_download(REPO, f, repo_type="dataset", token=os.environ["HF_TOKEN"], local_dir=data_dir)

def hf_sync(m):
    last_db = 0; api_cache = []
    while True:
        try:
            api = api_cache[0] if api_cache and time.time() - api_cache[1] < 600 else hf_api(); api_cache[:] = [api, time.time()]
            remote = set(api.list_repo_files(REPO, repo_type="dataset"))
            with m.db() as c: names = {r["filename"] for r in c.execute("SELECT filename FROM videos")}
            for n in names:
                p = os.path.join(m.VIDEOS_DIR, n)
                # skip files still being written
                if f"videos/{n}" not in remote and os.path.exists(p):
                    put(api, p, f"videos/{n}")
                    last_db = 0  # back up DB right after video changes
            for f in remote:
                if f.startswith("videos/") and f[7:] not in names: api.delete_file(f, REPO, repo_type="dataset"); last_db = 0
            if time.time() - last_db > 300:
                snap = os.path.join(m.DATA_DIR, "backup.db")
                src, dst = m.db(), sqlite3.connect(snap)
                src.backup(dst); dst.execute("PRAGMA journal_mode=DELETE"); dst.close(); src.close()
                put(api, snap, "sn_stream.db") if sqlite3.connect(snap).execute("PRAGMA integrity_check").fetchone()[0] == "ok" else log.error("DB snapshot corrupt, not uploaded")
                last_db = time.time()
        except Exception as e: log.warning("HF sync failed: %s", type(e).__name__)
        time.sleep(90)


# ---------------- notifications, Gemini, backup ----------------
def _tg_ids():
    return [x.strip() for x in os.environ.get("TELEGRAM_ADMIN_ID", "").split(",") if x.strip().lstrip("-").isdigit()]

def notify_admin(title, text):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN")
    for chat in _tg_ids() if tok else []:
        try: requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat, "text": f"{title}\n{text}"[:3900]}, timeout=10)
        except requests.RequestException as e: logging.getLogger("tg").warning("Telegram failed: %s", type(e).__name__)

def generate_text(prompt):
    key = os.environ.get("GEMINI_API_KEY")
    if not key: return {"success": False}
    try:
        j = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{os.environ.get('GEMINI_MODEL', 'gemini-flash-latest')}:generateContent",
                          headers={"x-goog-api-key": key}, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=int(os.environ.get("GEMINI_TIMEOUT", "30"))).json()
        return {"success": True, "text": j["candidates"][0]["content"]["parts"][0]["text"]}
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError): return {"success": False}

import json
def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): h.update(chunk)
    return h.hexdigest()

def make_backup(m):
    """Snapshot + integrity check + sha256 manifest. Rotation never removes the newest verified backup."""
    d = os.path.join(m.DATA_DIR, "backups"); os.makedirs(d, exist_ok=True)
    out = os.path.join(d, time.strftime("sn_backup_%Y%m%d_%H%M%S") + f"_{int(time.time() * 1000) % 1000:03d}.db")  # unique even within one second
    src, dst = m.db(), sqlite3.connect(out); src.backup(dst); dst.execute("PRAGMA journal_mode=DELETE"); dst.close(); src.close()
    if not verify_backup(out, need_manifest=False):
        os.remove(out); return None
    with m.db() as c: counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "payments", "slots", "videos")}
    json.dump({"file": os.path.basename(out), "sha256": _sha(out), "size": os.path.getsize(out), "created": time.time(), "counts": counts}, open(out + ".json", "w"))
    keep = max(1, int(os.environ.get("BACKUP_KEEP", "20")))
    files = sorted(f for f in os.listdir(d) if f.endswith(".db"))
    for old in files[:-keep]:
        for ext in ("", ".json", "-wal", "-shm"):
            try: os.remove(os.path.join(d, old + ext))
            except OSError: pass
    for f in os.listdir(d):  # drop orphan manifests / sidecars
        if f.endswith((".json", "-wal", "-shm")) and not os.path.exists(os.path.join(d, f.rsplit(".db", 1)[0] + ".db")): os.remove(os.path.join(d, f))
    return out

def verify_backup(path, need_manifest=True):
    try:
        if os.path.exists(path + ".json"):
            if _sha(path) != json.load(open(path + ".json"))["sha256"]: return False
        elif need_manifest: return False
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try: return c.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and c.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 0
        finally: c.close()
    except (sqlite3.Error, OSError, ValueError, KeyError): return False

def restore_drill(m):
    """Isolated restore check: opens a COPY of the newest good backup in a temp dir; the live DB is never touched."""
    import tempfile
    d = os.path.join(m.DATA_DIR, "backups")
    for f in sorted((x for x in os.listdir(d) if x.endswith(".db")), reverse=True) if os.path.isdir(d) else []:
        p = os.path.join(d, f)
        if not verify_backup(p): continue
        with tempfile.TemporaryDirectory() as t:
            q = os.path.join(t, "restore.db"); shutil.copy(p, q); c = sqlite3.connect(q)
            try: n = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]; exp = json.load(open(p + ".json"))["counts"]["users"]
            finally: c.close()
        return {"ok": n == exp, "backup": f, "users": n, "age_min": round((time.time() - os.path.getmtime(p)) / 60)}
    return {"ok": False, "error": "no verified backup"}

def config_problems():
    p, e = [], os.environ.get
    if not e("SECRET_KEY"): p.append("SECRET_KEY not set: everyone is logged out on every restart")
    if not e("PUBLIC_URL"): p.append("PUBLIC_URL not set: payment webhook and redirect not sent")
    if not e("FAMGATEWAY_API_KEY"): p.append("FamGateway not configured: payments disabled")
    if not e("HF_TOKEN"): p.append("No remote backup (HF_TOKEN): data is lost if the disk is wiped")
    if not (_tg_ids() and e("TELEGRAM_BOT_TOKEN")): p.append("Telegram alerts off")
    return p

def check_thresholds(m, disk_min_gb=None, ram_min_mb=None):
    disk_min_gb = float(os.environ.get("DISK_MIN_GB", "1")) if disk_min_gb is None else disk_min_gb
    ram_min_mb = float(os.environ.get("RAM_MIN_MB", "150")) if ram_min_mb is None else ram_min_mb
    out, free = [], shutil.disk_usage(m.DATA_DIR).free / 1e9
    if free < disk_min_gb: out.append(f"disk free {free:.1f} GB < {disk_min_gb}")
    if os.path.exists("/proc/meminfo"):
        mem = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
        if mem.get("MemAvailable", 1 << 40) / 1024 < ram_min_mb: out.append(f"RAM available {mem['MemAvailable'] // 1024} MB < {ram_min_mb}")
    return out

# ---------------- roles, stream supervisor, Telegram commands, admin pages ----------------
ROLES = ("owner", "admin", "support", "viewer")

def register_core(m):
    app, flask = m.app, m
    with m.db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS stream_state(slot_id TEXT PRIMARY KEY, user_id TEXT, desired INTEGER, fails INTEGER DEFAULT 0, next_try REAL DEFAULT 0)")
        c.execute("CREATE TABLE IF NOT EXISTS admin_roles(user_id TEXT PRIMARY KEY, role TEXT)")
    _start, _stop = m.START, m.STOP
    def START(sid, suid):
        ok, msg = _start(sid, suid)
        if ok:
            with m.db() as c: c.execute("INSERT OR REPLACE INTO stream_state VALUES(?,?,1,0,0)", (sid, suid))
        return ok, msg
    def STOP(sid):
        with m.db() as c: c.execute("UPDATE stream_state SET desired=0 WHERE slot_id=?", (sid,))
        return _stop(sid)
    m.START, m.STOP = START, STOP

    def supervisor():
        time.sleep(15)
        while True:
            try:
                with m.db() as c: rows = c.execute("SELECT * FROM stream_state WHERE desired=1 AND next_try<?", (time.time(),)).fetchall()
                for r in rows:
                    with m.STR_L: running = m.STR.get(r["slot_id"], {}).get("running")
                    if running: continue
                    ok, msg = _start(r["slot_id"], r["user_id"])
                    with m.db() as c:
                        if ok: c.execute("UPDATE stream_state SET fails=0 WHERE slot_id=?", (r["slot_id"],))
                        elif r["fails"] + 1 >= 5:
                            c.execute("UPDATE stream_state SET desired=0 WHERE slot_id=?", (r["slot_id"],))
                            notify_admin("Stream gave up", f"slot {r['slot_id']} after 5 tries: {msg}")
                        else: c.execute("UPDATE stream_state SET fails=fails+1, next_try=? WHERE slot_id=?", (time.time() + min(600, 30 * 2 ** r["fails"]), r["slot_id"]))
                    if ok: notify_admin("Stream restored", f"slot {r['slot_id']}")
            except Exception: logging.getLogger("sup").exception("supervisor")
            time.sleep(15)
    threading.Thread(target=supervisor, daemon=True).start()

    def shutdown(*_):
        """Render sends SIGTERM on redeploy: end FFmpeg children (desired state stays in DB, so they resume on next boot)."""
        with m.STR_L: procs = [s.get("proc") for s in m.STR.values()]
        for p in procs:
            try:
                if p and p.poll() is None: p.terminate()
            except OSError: pass
    import atexit; atexit.register(shutdown)

    def role_of():
        if not m.RA(): return None
        if m.session.get("email", "").lower() == m.GS()["admin_email"].lower(): return "owner"
        with m.db() as c: row = c.execute("SELECT role FROM admin_roles WHERE user_id=?", (m.session["uid"],)).fetchone()
        return row["role"] if row else "admin"

    @app.before_request
    def rbac():
        p = m.request.path
        if not p.startswith("/admin"): return
        r = role_of() if m.session.get("uid") else None
        if r is None: m.abort(403)  # every /admin page needs a logged-in admin
        post = m.request.method != "GET"
        if (post and (r == "viewer" or (r == "support" and "support" not in p))) or (p.startswith("/admin/roles") and r != "owner") \
           or (post and m.request.endpoint in ("aacc", "aset") and r != "owner"):
            m.abort(403)
        if post: m.log_activity(m.session["uid"], "admin:" + r, p, m.request.remote_addr)

    last_err = [0]
    @app.errorhandler(Exception)
    def on_500(e):
        from werkzeug.exceptions import HTTPException
        if isinstance(e, HTTPException): return e
        rid = uuid.uuid4().hex[:8]
        try:
            import traceback; fr = traceback.extract_tb(e.__traceback__)[-1]; where = f"{os.path.basename(fr.filename)}:{fr.lineno} in {fr.name}"
            with sqlite3.connect(m.DB_FILE, timeout=5) as c:
                c.execute("CREATE TABLE IF NOT EXISTS error_log(id INTEGER PRIMARY KEY AUTOINCREMENT, rid TEXT, path TEXT, kind TEXT, place TEXT, created_at REAL)")
                c.execute("INSERT INTO error_log(rid,path,kind,place,created_at) VALUES(?,?,?,?,?)", (rid, m.request.path[:200], type(e).__name__, where, time.time()))
        except Exception: pass
        logging.getLogger("app").error("500 id=%s %s %s: %s", rid, m.request.method, m.request.path, type(e).__name__, exc_info=True)
        if time.time() - last_err[0] > 300:
            last_err[0] = time.time(); notify_admin("App error", f"id {rid} {m.request.path} {type(e).__name__}")
        return f"<!DOCTYPE html><meta name='viewport' content='width=device-width,initial-scale=1'><body style='font-family:sans-serif;padding:2rem'><h2>Something went wrong</h2><p>Error id: {rid}. Please try again or contact support.</p><a href='/dashboard'>Home</a></body>", 500

    def page(title, body): return m.render(title, body)
    def hid(): return f'<input type="hidden" name="_csrf" value="{m.CSRF()}">'
    def pre(v): return f"<pre style='white-space:pre-wrap'>{html.escape(str(v))}</pre>"

    @app.route("/admin/roles", methods=["GET", "POST"])
    def admin_roles():
        if m.request.method == "POST":
            if not m.VCSRF(): m.abort(403)
            u, role = m.GUE(m.request.form.get("email", "").strip().lower()), m.request.form.get("role")
            if u and u["is_admin"] and role in ROLES[1:]:
                with m.db() as c: c.execute("INSERT OR REPLACE INTO admin_roles VALUES(?,?)", (u["id"], role))
        with m.db() as c: rows = c.execute("SELECT u.email, COALESCE(r.role,'admin') role FROM users u LEFT JOIN admin_roles r ON r.user_id=u.id WHERE u.is_admin=1").fetchall()
        opts = "".join(f"<option>{r}</option>" for r in ROLES[1:])
        return page("Roles", f'<form method="POST" class="card">{hid()}<input name="email" placeholder="admin email" required><select name="role">{opts}</select><button class="btn btn-primary">Set role</button></form>'
                    + "".join(f"<div class='card'>{html.escape(r['email'])}: <b>{r['role']}</b></div>" for r in rows))

    @app.route("/admin/orders")
    def admin_orders():
        with m.db() as c:
            rows = c.execute("SELECT f.order_id, f.expected, f.created, f.notified, p.status, p.utr, u.email FROM fam_orders f JOIN payments p ON p.id=f.payment_id JOIN users u ON u.id=p.user_id ORDER BY f.created DESC LIMIT 200").fetchall()
        t = "".join(f"<tr><td>{time.strftime('%d %b %H:%M', time.localtime(r['created']))}</td><td>{html.escape(r['email'])}</td><td>{html.escape(r['order_id'])}</td><td>{r['expected']}</td><td>{r['status']}{' (alert sent)' if r['notified'] and r['status'] == 'pending' else ''}</td><td>{html.escape(str(r['utr']))}</td></tr>" for r in rows)
        return page("Orders", f'<div class="card" style="overflow-x:auto"><table><tr><th>Time<th>User<th>Order<th>Rs<th>Status<th>UTR/ref</tr>{t}</table></div>')

    def sysinfo():
        mem = dict(l.split(":")[0:2] for l in open("/proc/meminfo")) if os.path.exists("/proc/meminfo") else {}
        kb = lambda k: int(mem.get(k, "0 kB").split()[0]) // 1024
        with m.STR_L: live = sum(1 for s in m.STR.values() if s.get("running"))
        return {"load_avg_1_5_15": os.getloadavg(), "cpu_count": os.cpu_count(), "ram_total_mb": kb("MemTotal"), "ram_free_mb": kb("MemAvailable"),
                "streams_running": live, "ffmpeg": bool(shutil.which("ffmpeg")), "hf_backup": bool(os.environ.get("HF_TOKEN")),
                "telegram": bool(_tg_ids() and os.environ.get("TELEGRAM_BOT_TOKEN")), "gemini": bool(os.environ.get("GEMINI_API_KEY")),
                "famgateway": bool(os.environ.get("FAMGATEWAY_API_KEY")), "firebase": "not implemented"}

    @app.route("/admin/system", methods=["GET", "POST"])
    def admin_system():
        if not m.RA(): m.abort(403)
        res = ""
        if m.request.method == "POST":
            if not m.VCSRF(): m.abort(403)
            act = m.request.form.get("act")
            if act == "backup": res = make_backup(m) or "BACKUP FAILED"
            elif act == "telegram": notify_admin("Test", "SN MAFIA X H4X test alert"); res = "sent if configured"
        return page("System", f'<form method="POST" class="card">{hid()}<button class="btn btn-primary" name="act" value="backup">Backup banao</button> <button class="btn" name="act" value="telegram">Telegram test</button>{pre(res)}</form><div class="card">{pre(sysinfo())}</div><a href="/admin/orders">Orders</a> | <a href="/admin/roles">Roles</a> | <a href="/admin/ops">Ops</a> | <a href="/admin/reports">Reports</a>')

    def stats():
        with m.db() as c:
            q = lambda s: c.execute(s).fetchone()[0]
            return (f"Users {q('SELECT COUNT(*) FROM users')} | Channels {q('SELECT COUNT(*) FROM slots')} | Videos {q('SELECT COUNT(*) FROM videos')}\n"
                    f"Pending pay {q(chr(83)+'ELECT COUNT(*) FROM payments WHERE status=' + chr(39) + 'pending' + chr(39))} | Revenue Rs {q('SELECT COALESCE(SUM(amount),0) FROM payments WHERE status=' + chr(39) + 'approved' + chr(39))}\nLive streams {sysinfo()['streams_running']}")
    def reply(cmd):
        with m.db() as c:
            if cmd == "/users": return "\n".join(r[0] for r in c.execute("SELECT email FROM users ORDER BY created_at DESC LIMIT 10")) or "none"
            if cmd == "/payments": return "\n".join(f"{r['status']} Rs{r['amount']}" for r in c.execute("SELECT status, amount FROM payments ORDER BY created_at DESC LIMIT 10")) or "none"
        if cmd == "/streams":
            with m.STR_L: return "\n".join(f"{k}: {'up' if v.get('running') else 'down'}" for k, v in m.STR.items()) or "none running"
        return stats() if cmd == "/stats" else "Commands: /stats /users /payments /streams"

    def tg_loop():
        tok, ids, off = os.environ.get("TELEGRAM_BOT_TOKEN"), _tg_ids(), 0
        if not (tok and ids): return
        while True:
            try:
                for u in requests.get(f"https://api.telegram.org/bot{tok}/getUpdates", params={"offset": off, "timeout": 25}, timeout=35).json().get("result", []):
                    off = u["update_id"] + 1; msg = u.get("message") or {}
                    if str((msg.get("from") or {}).get("id")) in ids: notify_admin("", reply((msg.get("text") or "").split("@")[0].strip()))
            except (requests.RequestException, ValueError): time.sleep(10)
    def daily():
        while True:
            now = datetime.datetime.utcnow(); nxt = now.replace(hour=3, minute=30, second=0, microsecond=0)
            time.sleep(((nxt if nxt > now else nxt + datetime.timedelta(days=1)) - now).total_seconds())
            notify_admin("Daily stats", stats())
    threading.Thread(target=tg_loop, daemon=True).start(); threading.Thread(target=daily, daemon=True).start()


# ---------------- ops: request ids, latency, security events, reports, backup jobs ----------------
def register_ops(m):
    import csv, io, collections, uuid as _u
    app = m.app
    app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_SECURE=os.environ.get("PUBLIC_URL", "").startswith("https://"))
    with m.db() as c: c.execute("CREATE TABLE IF NOT EXISTS security_events(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, user_id TEXT, path TEXT, ip TEXT, created_at REAL)")
    lat = collections.deque(maxlen=500); lg = logging.getLogger("ops")
    for p in config_problems(): lg.warning("CONFIG: %s", p)

    def start(): m.request.environ["sn.t0"] = time.time(); m.request.environ["sn.rid"] = _u.uuid4().hex[:10]
    app.before_request_funcs.setdefault(None, []).insert(0, start)  # must run first so even aborted requests get an id
    @app.after_request
    def finish(r):
        t0 = m.request.environ.get("sn.t0")
        if t0 is None: return r
        ms = (time.time() - t0) * 1000; lat.append(ms); r.headers["X-Request-ID"] = m.request.environ["sn.rid"]
        if ms > 2000: lg.warning("slow %s %s %.0fms id=%s", m.request.method, m.request.path, ms, m.request.environ["sn.rid"])
        kind = "denied" if r.status_code in (401, 403) else ("login_failed" if m.request.path == "/login" and m.request.method == "POST" and r.status_code == 200 else None)
        if kind and not m.request.path.startswith("/static"):
            try:
                with m.db() as c: c.execute("INSERT INTO security_events(kind,user_id,path,ip,created_at) VALUES(?,?,?,?,?)", (kind, m.session.get("uid"), m.request.path[:200], m.request.remote_addr, time.time()))
            except sqlite3.Error: lg.warning("security event not saved")
        return r

    def stats(days):
        since = time.time() - days * 86400; day = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
        with m.db() as c:
            q = lambda sql, *a: c.execute(sql, a).fetchall()
            dau = q("SELECT COUNT(DISTINCT user_id) FROM activity_log WHERE created_at>?", time.time() - 86400)[0][0]
            mau = q("SELECT COUNT(DISTINCT user_id) FROM activity_log WHERE created_at>?", time.time() - 30 * 86400)[0][0]
            regs = [tuple(r) for r in q("SELECT substr(created_at,1,10) d, COUNT(*) FROM users WHERE substr(created_at,1,10)>=? GROUP BY d ORDER BY d", day)]
            pays = [tuple(r) for r in q("SELECT substr(created_at,1,10) d, status, COUNT(*), ROUND(SUM(amount),2) FROM payments WHERE substr(created_at,1,10)>=? GROUP BY d, status ORDER BY d", day)]
            total = q("SELECT COUNT(*) FROM users")[0][0]; paying = q("SELECT COUNT(DISTINCT user_id) FROM payments WHERE status='approved'")[0][0]
        return {"dau": dau, "mau": mau, "regs": regs, "pays": pays, "conversion_pct": round(100 * paying / total, 1) if total else 0}

    @app.route("/admin/reports")
    def admin_reports():
        d = max(1, min(int(m.request.args.get("days", 30) or 30), 365)); st = stats(d)
        rows = lambda r: "".join("<tr>" + "".join(f"<td>{html.escape(str(x))}" for x in row) + "</tr>" for row in r)
        return m.render("Reports", f'<div class="card"><b>DAU {st["dau"]} | MAU {st["mau"]} | Paying users {st["conversion_pct"]}%</b><br>Last {d} days. No emails in these reports. Video watch-time/popularity is not tracked yet.<br><a href="/admin/reports.csv?kind=registrations&days={d}">CSV registrations</a> | <a href="/admin/reports.csv?kind=payments&days={d}">CSV payments</a></div>'
                        f'<div class="card" style="overflow-x:auto"><h3>Registrations</h3><table><tr><th>Date<th>New</tr>{rows(st["regs"])}</table></div><div class="card" style="overflow-x:auto"><h3>Payments</h3><table><tr><th>Date<th>Status<th>Count<th>Rs</tr>{rows(st["pays"])}</table></div>')

    @app.route("/admin/reports.csv")
    def admin_reports_csv():
        d = max(1, min(int(m.request.args.get("days", 30) or 30), 365)); st = stats(d); kind = m.request.args.get("kind")
        if kind not in ("registrations", "payments"): m.abort(400)
        buf = io.StringIO(); w = csv.writer(buf); w.writerow(["date", "new_users"] if kind == "registrations" else ["date", "status", "count", "amount"])
        w.writerows(st["regs"] if kind == "registrations" else st["pays"])
        return m.app.response_class(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={kind}.csv"})

    @app.route("/admin/ops", methods=["GET", "POST"])
    def admin_ops():
        res = ""
        if m.request.method == "POST":
            if not m.VCSRF(): m.abort(403)
            act = m.request.form.get("act")
            res = (make_backup(m) or "BACKUP FAILED") if act == "backup" else restore_drill(m) if act == "drill" else ""
        l = sorted(lat); p95 = round(l[int(len(l) * .95) - 1]) if len(l) > 1 else 0
        d = os.path.join(m.DATA_DIR, "backups"); bk = sorted(f for f in os.listdir(d) if f.endswith(".db")) if os.path.isdir(d) else []
        with m.db() as c: ev = c.execute("SELECT kind, COUNT(*) FROM security_events WHERE created_at>? GROUP BY kind", (time.time() - 86400,)).fetchall()
        info = {"config_problems": config_problems(), "threshold_alerts": check_thresholds(m), "requests_in_memory": len(l), "latency_ms_avg": round(sum(l) / len(l)) if l else 0, "latency_ms_p95": p95,
                "db_mb": round(os.path.getsize(m.DB_FILE) / 1e6, 2), "backups": [(f, verify_backup(os.path.join(d, f))) for f in bk[-5:]], "security_events_24h": [tuple(e) for e in ev], "recent_errors": recent_errors()}
        return m.render("Ops", f'<form method="POST" class="card"><input type="hidden" name="_csrf" value="{m.CSRF()}"><button class="btn btn-primary" name="act" value="backup">Backup + checksum</button> <button class="btn" name="act" value="drill">Restore drill (copy only)</button>{pre_(res)}</form><div class="card">{pre_(info)}</div>')
    def recent_errors():
        try:
            with m.db() as c: return [f"{time.strftime('%d %b %H:%M', time.localtime(r['created_at']))} id={r['rid']} {r['path']} {r['kind']} at {r['place']}" for r in c.execute("SELECT * FROM error_log ORDER BY id DESC LIMIT 15")]
        except sqlite3.Error: return []
    pre_ = lambda v: f"<pre style='white-space:pre-wrap'>{html.escape(str(v))}</pre>"

    def jobs():
        last_alert, n = {}, 0
        while True:
            time.sleep(60); n += 1
            try:
                for pr in check_thresholds(m):
                    if time.time() - last_alert.get(pr[:4], 0) > 3600: last_alert[pr[:4]] = time.time(); notify_admin("Resource alert", pr)
                if n % (int(os.environ.get("BACKUP_INTERVAL_H", "6")) * 60) == 0:
                    if not make_backup(m): notify_admin("Backup FAILED", "local backup could not be verified")
            except Exception: lg.exception("ops jobs")
    threading.Thread(target=jobs, daemon=True).start()


# ---------------- speed, payment history, invoices ----------------
def register_more(m):
    import gzip
    app = m.app

    @app.after_request
    def compress(r):
        if r.status_code != 200 or r.direct_passthrough or r.mimetype not in ("text/html", "text/css", "application/json", "text/csv"): return r
        if "gzip" not in m.request.headers.get("Accept-Encoding", "") or "Content-Encoding" in r.headers: return r
        data = r.get_data()
        if len(data) < 1024: return r
        r.set_data(gzip.compress(data, 5)); r.headers["Content-Encoding"] = "gzip"; r.headers["Vary"] = "Accept-Encoding"
        return r

    @app.route("/ping")
    def ping(): return "ok", 200, {"Cache-Control": "no-store"}  # no database: for uptime pingers

    def mine(uid):
        with m.db() as c:
            return c.execute("SELECT p.id, p.amount, p.status, p.created_at, p.plan_days, COALESCE(f.order_id,'') oid FROM payments p LEFT JOIN fam_orders f ON f.payment_id=p.id WHERE p.user_id=? ORDER BY p.created_at DESC LIMIT 100", (uid,)).fetchall()

    @app.route("/pay/history")
    def pay_history():
        uid = m.session.get("uid")
        if not uid or not m.RU(uid): return m.redirect("/login")
        rows = "".join(f"<tr><td>{html.escape(str(r['created_at']))}<td>{r['plan_days']} days<td>Rs {r['amount']}<td>{html.escape(r['status'])}<td>" + (f"<a href='/invoice/{html.escape(r['id'])}'>Invoice</a>" if r["status"] == "approved" else "") + "</tr>" for r in mine(uid))
        return m.render("Payments", f'<div class="card" style="overflow-x:auto"><table><tr><th>Date<th>Plan<th>Amount<th>Status<th></tr>{rows}</table><p><a href="/pay">Buy / renew plan</a></p></div>')

    @app.route("/invoice/<pid>")
    def invoice(pid):
        uid = m.session.get("uid")
        if not uid or not m.RU(uid): return m.redirect("/login")
        with m.db() as c:
            p = c.execute("SELECT p.*, u.email, u.name FROM payments p JOIN users u ON u.id=p.user_id WHERE p.id=?", (pid,)).fetchone()
        if not p or p["status"] != "approved" or (p["user_id"] != uid and not m.RA()): m.abort(404)
        site = html.escape(m.GS().get("site_name", "SN MAFIA X H4X"))
        return m.render("Invoice", f'<div class="card"><h2>Invoice {html.escape(p["id"])}</h2><p>{site}</p><p>Customer: {html.escape(p["name"] or "")} ({html.escape(p["email"])})</p><p>Plan: {p["plan_days"]} days</p><p>Amount paid: Rs {p["amount"]}</p><p>Date: {html.escape(str(p["created_at"]))}</p><p>Reference: {html.escape(str(p["utr"]))}</p><button class="btn btn-primary" onclick="window.print()">Print</button></div>')
