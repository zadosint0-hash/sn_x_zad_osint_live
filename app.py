#!/usr/bin/env python3
"""
SN STREAM — Ultimate 4K Edition
Features:
  • 4K / 1080p / 720p / 480p video upload & streaming
  • Resolution auto-detect from source video
  • Per-slot resolution selection (admin can set default)
  • 24/7 Long-Run Streaming (watchdog + auto-restart)
  • Free User / Kisi bhi user ko Admin banane ka feature
  • Video Thumbnails, Stream Logs, Health Monitor
  • User Activity Log, Email Notifications, Auto-Restart
  • 2FA (TOTP), Backup & Restore, REST API v1
  • Rate Limiting, Expiry Warning, Dark/Light Theme
  • HLS Stream Preview
  • 🎨 FULL SITE BUILDER — Admin panel se har UI element control
"""
import os, sys, time, uuid, sqlite3, threading, subprocess, json, re, csv, io, zipfile
import datetime, hashlib, hmac, base64, logging, shutil, smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from collections import defaultdict
from flask import Flask, render_template_string, request, redirect, url_for, session, flash, abort, jsonify, send_file, make_response
from werkzeug.security import generate_password_hash, check_password_hash

try:
    import pyotp
    HAS_PYOTP = True
except ImportError:
    HAS_PYOTP = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("SN_DATA_DIR", BASE_DIR)
DB_FILE = os.path.join(DATA_DIR, "sn_stream.db")
VIDEOS_DIR = os.path.join(DATA_DIR, "videos")
LOGS_DIR = os.path.join(DATA_DIR, "logs")
STATIC_DIR = os.path.join(DATA_DIR, "static")
HLS_DIR = os.path.join(STATIC_DIR, "hls")
THUMBS_DIR = os.path.join(STATIC_DIR, "thumbs")

for d in (DATA_DIR, VIDEOS_DIR, LOGS_DIR, STATIC_DIR, HLS_DIR, THUMBS_DIR):
    os.makedirs(d, exist_ok=True)

YT_RTMP = "rtmp://a.rtmp.youtube.com/live2"
MAX_VIDEO = 20 * 1024 * 1024 * 1024  # 20GB (4K videos bade hote hain)

# ─── RESOLUTION PRESETS ───
RESOLUTIONS = {
    "2160p": {"size": "3840x2160", "bitrate": 20000, "fps": 30, "label": "4K UHD (2160p)"},
    "1440p": {"size": "2560x1440", "bitrate": 12000, "fps": 30, "label": "2K QHD (1440p)"},
    "1080p": {"size": "1920x1080", "bitrate": 6000, "fps": 30, "label": "Full HD (1080p)"},
    "720p": {"size": "1280x720", "bitrate": 3000, "fps": 30, "label": "HD (720p)"},
    "480p": {"size": "854x480", "bitrate": 1500, "fps": 30, "label": "SD (480p)"},
}

DEFAULT_SETTINGS = {
    # Branding
    "site_name": "SN STREAM", "site_logo_letter": "⚡", "site_tagline": "Stream 24/7",
    "site_description": "Best YouTube streaming",
    # Colors
    "color_primary": "#00e5ff", "color_secondary": "#7c3aed", "color_bg": "#05080f",
    "color_surface": "rgba(20,25,35,.4)", "color_text": "#ffffff", "color_muted": "#8b9bb4",
    "color_success": "#10b981", "color_danger": "#ef4444", "color_warning": "#f59e0b",
    "color_border": "rgba(255,255,255,.08)", "color_navbar": "rgba(10,15,25,0.7)",
    "gradient_angle": "135",
    # Layout
    "border_radius": "20", "font_family": "Outfit", "font_size_base": "16",
    "navbar_style": "glass", "button_style": "gradient", "card_style": "glass",
    "animation_enabled": "1", "compact_mode": "0", "container_width": "1200",
    "sidebar_position": "top", "hero_align": "center", "card_padding": "2.5",
    # Hero / Landing
    "landing_title": "Stream on YouTube 24/7 Non-Stop",
    "landing_subtitle": "Upload videos, loop automatically. Fast, secure, fully automated.",
    "landing_btn_text": "Get Started", "landing_btn2_text": "Create Account",
    "landing_show_features": "1", "landing_feature_1": "4K Streaming Support",
    "landing_feature_2": "Bank-Grade Security", "landing_feature_3": "Lightning Fast Setup",
    "landing_show_stats": "1", "landing_show_pricing": "1",
    # Navbar
    "navbar_sticky": "1", "navbar_blur": "1", "navbar_show_tagline": "0",
    "navbar_logo_size": "42", "navbar_height": "1.2",
    # Footer
    "footer_text": "Developed by SNHACKER", "footer_show_social": "1",
    "footer_show_links": "1",
    # Social
    "youtube_url": "https://youtube.com/@subhamnayahacker",
    "telegram_url": "https://t.me/snhyt0103", "whatsapp_url": "", "instagram_url": "",
    # Support
    "support_email": "kumarsateesh44932@gmail.com", "support_phone": "",
    "terms_url": "", "privacy_url": "", "show_terms_privacy": "1",
    # Announcement
    "announcement": "", "announcement_color": "#ffffff",
    "announcement_bg": "linear-gradient(90deg, #00e5ff, #7c3aed)",
    # Payment
    "upi_id": "sunny8127@fam", "upi_name": "SUNNY",
    "payment_instructions": "Scan the QR or use UPI App, then submit the 12-digit UTR.",
    # Auth
    "admin_email": "kumarsateesh44932@gmail.com", "free_email": "shubhamnayahacker@gmail.com",
    "sender_email": "kumarsateesh44932@gmail.com", "sender_app_password": "",
    "special_password": "",
    # Toggles
    "show_wallet": "1", "show_referral": "1", "show_notifications": "1",
    "show_history": "1", "show_analytics": "1", "show_telegram_float": "1",
    # SEO
    "meta_keywords": "streaming,youtube,4k", "meta_author": "SNHACKER",
    "favicon_url": "", "og_image": "",
    # System
    "maintenance_mode": "0", "maintenance_msg": "🛠️ We are upgrading our servers.",
    "registration_open": "1", "max_videos": "5",
    "default_resolution": "1080p", "default_bitrate": "6000", "default_fps": "30",
    "max_videos_per_slot": "10", "referral_reward": "50",
    # Professional
    "smtp_host": "smtp.gmail.com", "smtp_port": "587",
    "email_notifications": "1", "auto_restart_hours": "0",
    "stream_preview_enabled": "1", "max_login_attempts": "5",
    "activity_log_enabled": "1", "api_enabled": "0",
    "admin_2fa_secret": "",
}

EDIT = {
    "site_name": ("Site Name", "text"), "site_logo_letter": ("Logo", "text"),
    "site_tagline": ("Tagline", "text"),
    "color_primary": ("Primary", "color"), "color_secondary": ("Secondary", "color"),
    "color_bg": ("Background", "color"), "color_surface": ("Surface", "color"),
    "color_text": ("Text", "color"), "color_muted": ("Muted", "color"),
    "color_success": ("Success", "color"), "color_danger": ("Danger", "color"),
    "color_warning": ("Warning", "color"), "color_border": ("Border", "color"),
    "color_navbar": ("Navbar", "color"), "gradient_angle": ("Gradient Angle", "number"),
    "border_radius": ("Radius (px)", "number"), "font_family": ("Font", "select"),
    "font_size_base": ("Font Size (px)", "number"),
    "navbar_style": ("Navbar Style", "select"), "button_style": ("Button Style", "select"),
    "card_style": ("Card Style", "select"),
    "landing_title": ("Landing Title", "text"), "landing_subtitle": ("Subtitle", "textarea"),
    "landing_btn_text": ("Btn 1", "text"), "landing_btn2_text": ("Btn 2", "text"),
    "footer_text": ("Footer", "text"), "youtube_url": ("YouTube", "url"),
    "telegram_url": ("Telegram", "url"), "whatsapp_url": ("WhatsApp", "url"),
    "instagram_url": ("Instagram", "url"),
    "upi_id": ("UPI ID", "text"), "upi_name": ("UPI Name", "text"),
    "announcement": ("Announcement", "textarea"),
    "max_videos": ("Max Videos", "number"), "stream_bitrate": ("Bitrate", "number"),
    "auto_restart_hours": ("Auto-Restart (hours, 0=off)", "number"),
    "max_login_attempts": ("Max Login Attempts", "number"),
    "default_resolution": ("Default Resolution", "select"),
}

BANNED_DOMAINS = {"mailinator.com", "10minutemail.com", "tempmail.com", "guerrillamail.com", "yopmail.com"}
VIDEO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".m4v", ".ts", ".mts"}

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S", handlers=[logging.StreamHandler(sys.stdout)])
log = logging.getLogger("sn")

app = Flask(__name__, static_folder=STATIC_DIR)
app.secret_key = os.environ.get("SECRET_KEY") or hashlib.sha256(os.urandom(32)).hexdigest()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=1),
    MAX_CONTENT_LENGTH=MAX_VIDEO * 2
)

@app.after_request
def sec(r):
    r.headers['X-Content-Type-Options'] = 'nosniff'
    r.headers['X-Frame-Options'] = 'SAMEORIGIN'
    return r

class _Conn(sqlite3.Connection):
    """`with db() as c:` commits (or rolls back) AND closes, so connections never leak."""
    def __exit__(self, *exc):
        try: return super().__exit__(*exc)
        finally: self.close()

def db():
    c = sqlite3.connect(DB_FILE, timeout=30, check_same_thread=False, factory=_Conn)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA busy_timeout=30000"); c.execute("PRAGMA synchronous=NORMAL")
    return c

def init_db():
    with db() as c:

        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT, pass_hash TEXT NOT NULL, is_admin INTEGER DEFAULT 0, sub_expires REAL DEFAULT 0, created_at TEXT, wallet REAL DEFAULT 0, referral_code TEXT, referred_by TEXT, notif_unread INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS payments(id TEXT PRIMARY KEY, user_id TEXT NOT NULL, plan_days INTEGER, amount REAL, utr TEXT UNIQUE, status TEXT DEFAULT 'pending', created_at TEXT, coupon_code TEXT DEFAULT '', discount REAL DEFAULT 0, original_amount REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS slots(id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, stream_key TEXT DEFAULT '', bitrate INTEGER DEFAULT 6000, fps INTEGER DEFAULT 30, resolution TEXT DEFAULT '1920x1080', resolution_key TEXT DEFAULT '1080p', created_at TEXT, total_uptime REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS videos(id TEXT PRIMARY KEY, slot_id TEXT NOT NULL, name TEXT NOT NULL, filename TEXT NOT NULL, size INTEGER DEFAULT 0, uploaded_at TEXT);
        CREATE TABLE IF NOT EXISTS support(id TEXT PRIMARY KEY, user_id TEXT, email TEXT, message TEXT, status TEXT DEFAULT 'open', created_at TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS plans(id TEXT PRIMARY KEY, days INTEGER, price REAL, tag TEXT DEFAULT '', sort_order INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS coupons(id TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, type TEXT DEFAULT 'fixed', value REAL NOT NULL, min_order REAL DEFAULT 0, usage_limit INTEGER DEFAULT 0, used_count INTEGER DEFAULT 0, active INTEGER DEFAULT 1, max_discount REAL DEFAULT 0, per_user_limit INTEGER DEFAULT 1, expires_at REAL DEFAULT 0, created_at TEXT);
        CREATE TABLE IF NOT EXISTS coupon_uses(id TEXT PRIMARY KEY, coupon_id TEXT NOT NULL, user_id TEXT NOT NULL, payment_id TEXT, used_at TEXT);
        CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, user_id TEXT, title TEXT, message TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS wallet_tx(id TEXT PRIMARY KEY, user_id TEXT, amount REAL, note TEXT, created_at TEXT);
        CREATE TABLE IF NOT EXISTS stream_logs(id INTEGER PRIMARY KEY AUTOINCREMENT, slot_id TEXT, level TEXT, message TEXT, created_at REAL);
        CREATE TABLE IF NOT EXISTS activity_log(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, action TEXT, detail TEXT, ip TEXT, created_at REAL);
        CREATE TABLE IF NOT EXISTS video_thumbs(video_id TEXT PRIMARY KEY, thumb_file TEXT, duration REAL, resolution TEXT);
        CREATE TABLE IF NOT EXISTS api_keys(id TEXT PRIMARY KEY, user_id TEXT, key_hash TEXT, name TEXT, created_at REAL, last_used REAL);
        CREATE TABLE IF NOT EXISTS rate_limits(key TEXT PRIMARY KEY, count INTEGER DEFAULT 0, window_start REAL);
        CREATE TABLE IF NOT EXISTS email_queue(id INTEGER PRIMARY KEY AUTOINCREMENT, to_email TEXT, subject TEXT, body TEXT, status TEXT DEFAULT 'pending', created_at REAL);
        CREATE TABLE IF NOT EXISTS custom_pages(id TEXT PRIMARY KEY, slug TEXT UNIQUE NOT NULL, title TEXT, html TEXT, show_in_nav INTEGER DEFAULT 1, sort_order INTEGER DEFAULT 0, created_at TEXT);
        CREATE TABLE IF NOT EXISTS custom_css(key TEXT PRIMARY KEY, value TEXT);
        """)

        # Auto-repair: slots table mein resolution_key column add karo
        try: c.execute("SELECT resolution_key FROM slots LIMIT 1")
        except sqlite3.OperationalError:
            try: c.execute("ALTER TABLE slots ADD COLUMN resolution_key TEXT DEFAULT '1080p'")
            except: pass

        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, str(v)))

        if c.execute("SELECT COUNT(*) n FROM plans").fetchone()["n"] == 0:
            for i, (d, p, t) in enumerate([(1,20,""),(2,30,""),(3,50,""),(5,90,""),(10,180,""),(20,299,""),(30,499,""),(90,1200,"Popular"),(180,2299,"Best"),(365,4299,"Ultimate")]):
                c.execute("INSERT INTO plans(id,days,price,tag,sort_order) VALUES(?,?,?,?,?)", (uuid.uuid4().hex[:12], d, p, t, i))
    log.info("DB Ready — Ultimate 4K Edition")

_GS_CACHE = {"t": 0.0, "v": None}
def GS():
    """Settings are read many times per request: cache for 10 s (SS() clears the cache at once)."""
    v = _GS_CACHE["v"]
    if v is not None and time.time() - _GS_CACHE["t"] < 10: return dict(v)
    with db() as c: rows = c.execute("SELECT key,value FROM settings").fetchall()
    s = dict(DEFAULT_SETTINGS)
    for r in rows: s[r["key"]] = r["value"]
    _GS_CACHE["v"], _GS_CACHE["t"] = s, time.time()
    return dict(s)

def SS(k, v):
    with db() as c: c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, str(v)))
    _GS_CACHE["v"] = None

def GU(uid):
    if not uid: return None
    with db() as c: r = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return dict(r) if r else None

def GUE(e):
    if not e: return None
    with db() as c: r = c.execute("SELECT * FROM users WHERE lower(email)=lower(?)", (e,)).fetchone()
    return dict(r) if r else None

def RU(uid):
    s = GS()
    if uid == "admin_master": return GUE(s["admin_email"])
    if uid == "free_user": return GUE(s["free_email"])
    return GU(uid)

def IS(user):
    if not user: return False
    if user.get("is_admin"): return True
    s = GS()
    if user["email"].lower() in {s["admin_email"].lower(), s["free_email"].lower()}: return True
    return (user.get("sub_expires") or 0) > time.time()

def GSL(uid):
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM slots WHERE user_id=? ORDER BY created_at DESC", (uid,)).fetchall()]

def GSL_all():
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM slots").fetchall()]

def GSL1(sid, uid):
    with db() as c: return c.execute("SELECT * FROM slots WHERE id=? AND user_id=?", (sid, uid)).fetchone()

def GSV(sid):
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM videos WHERE slot_id=? ORDER BY uploaded_at", (sid,)).fetchall()]

def GP():
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM plans ORDER BY sort_order, days").fetchall()]

def NT(uid, title, msg):
    with db() as c:
        c.execute("INSERT INTO notifications(id,user_id,title,message,created_at) VALUES(?,?,?,?,?)", (uuid.uuid4().hex[:12], uid, title, msg, time.strftime("%Y-%m-%d %H:%M")))
        c.execute("UPDATE users SET notif_unread=notif_unread+1 WHERE id=?", (uid,))

def GCP(code):
    if not code: return None
    with db() as c: r = c.execute("SELECT * FROM coupons WHERE upper(code)=upper(?)", (code.strip(),)).fetchone()
    return dict(r) if r else None

def LC():
    with db() as c: return [dict(r) for r in c.execute("SELECT * FROM coupons ORDER BY created_at DESC").fetchall()]

def WA(uid, amt, kind, note=""):
    with db() as c:
        c.execute("UPDATE users SET wallet=COALESCE(wallet,0)+? WHERE id=?", (amt, uid))
        c.execute("INSERT INTO wallet_tx(id,user_id,amount,note,created_at) VALUES(?,?,?,?,?)", (uuid.uuid4().hex[:12], uid, amt, note, time.strftime("%Y-%m-%d %H:%M")))

def WB(uid):
    with db() as c: r = c.execute("SELECT COALESCE(wallet,0) w FROM users WHERE id=?", (uid,)).fetchone()
    return float(r["w"]) if r else 0.0

def VC(code, uid, amt):
    cp = GCP(code)
    if not cp or not cp["active"]: return False, "Invalid coupon", None, 0
    if cp["min_order"] and amt < cp["min_order"]: return False, f"Min ₹{int(cp['min_order'])}", None, 0
    with db() as c: n = c.execute("SELECT COUNT(*) n FROM coupon_uses WHERE coupon_id=? AND user_id=?", (cp["id"], uid)).fetchone()["n"]
    if n >= (cp.get("per_user_limit") or 1): return False, "Already used", None, 0
    disc = amt * (cp["value"]/100.0) if cp["type"] == "percent" else float(cp["value"])
    if cp.get("max_discount") and cp["max_discount"] > 0: disc = min(disc, cp["max_discount"])
    return True, "Applied", cp, min(disc, amt)

def CC(cp_id, uid, pid):
    with db() as c:
        c.execute("INSERT INTO coupon_uses(id,coupon_id,user_id,payment_id,used_at) VALUES(?,?,?,?,?)", (uuid.uuid4().hex[:12], cp_id, uid, pid, time.strftime("%Y-%m-%d %H:%M")))
        c.execute("UPDATE coupons SET used_count=used_count+1 WHERE id=?", (cp_id,))

def release_coupon(cp_id, pid):
    with db() as c:
        c.execute("DELETE FROM coupon_uses WHERE payment_id=?", (pid,))
        c.execute("UPDATE coupons SET used_count=MAX(0,used_count-1) WHERE id=?", (cp_id,))

def _MK():
    p = os.path.join(DATA_DIR, ".master.key")
    if os.path.exists(p):
        with open(p, "rb") as f: return f.read()
    k = os.urandom(32)
    with open(p, "wb") as f: f.write(k)
    return k

_M = _MK(); _MH = hashlib.sha256(_M).digest()

def ENC(t):
    if not t: return ""
    d = t.encode(); n = os.urandom(16); ks = hashlib.sha256(_MH+n).digest()
    c = bytes(b ^ ks[i % len(ks)] for i, b in enumerate(d))
    m = hmac.new(_MH, n+c, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(n+m+c).decode()

def DEC(t):
    if not t: return ""
    try:
        p = base64.urlsafe_b64decode(t.encode())
        if len(p) < 48: return ""
        n, m, c = p[:16], p[16:48], p[48:]
        if not hmac.compare_digest(m, hmac.new(_MH, n+c, hashlib.sha256).digest()): return ""
        ks = hashlib.sha256(_MH+n).digest()
        return bytes(b ^ ks[i % len(ks)] for i, b in enumerate(c)).decode()
    except: return ""

def CSRF():
    if "_csrf" not in session: session["_csrf"] = uuid.uuid4().hex
    return session["_csrf"]

def VCSRF():
    if request.method == "POST":
        t = request.form.get("_csrf", ""); e = session.get("_csrf", "")
        if not t or not e or not hmac.compare_digest(t, e): return False
    return True

def validate_utr(u):
    if not u: return False, "Empty"
    u = u.strip()
    if not u.isdigit(): return False, "Digits only"
    if len(u) != 12: return False, "12 digits required"
    if len(set(u)) == 1: return False, "Same digits"
    if u[0] not in {"1","2","3","4","5","6"}: return False, "Invalid prefix"
    return True, ""

def stream_log(slot_id, level, message):
    try:
        with db() as c:
            c.execute("INSERT INTO stream_logs(slot_id,level,message,created_at) VALUES(?,?,?,?)",
                      (slot_id, level, message, time.time()))
            c.execute("""DELETE FROM stream_logs WHERE slot_id=? AND id NOT IN
                         (SELECT id FROM stream_logs WHERE slot_id=? ORDER BY created_at DESC LIMIT 500)""",
                      (slot_id, slot_id))
    except Exception as e:
        log.error(f"stream_log error: {e}")

def log_activity(user_id, action, detail="", ip=""):
    if GS().get("activity_log_enabled") != "1": return
    try:
        with db() as c:
            c.execute("INSERT INTO activity_log(user_id,action,detail,ip,created_at) VALUES(?,?,?,?,?)",
                      (user_id, action, detail, ip, time.time()))
    except: pass

def check_rate_limit(key, max_attempts=5, window=300):
    try:
        now = time.time()
        with db() as c:
            r = c.execute("SELECT count, window_start FROM rate_limits WHERE key=?", (key,)).fetchone()
            if not r or (now - r["window_start"]) > window:
                c.execute("INSERT INTO rate_limits(key,count,window_start) VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=1, window_start=?", (key, now, now))
                return True
            if r["count"] >= max_attempts:
                return False
            c.execute("UPDATE rate_limits SET count=count+1 WHERE key=?", (key,))
        return True
    except: return True

# ─── 4K VIDEO PROBE ───
def probe_video(video_path):
    """Video ka resolution, duration, bitrate detect karo"""
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,bit_rate:format=duration,bit_rate",
             "-of", "json", video_path],
            capture_output=True, text=True, timeout=60
        )
        info = json.loads(probe.stdout)
        duration = float(info.get("format", {}).get("duration", 0) or 0)
        stream = (info.get("streams") or [{}])[0]
        width = int(stream.get("width", 0) or 0)
        height = int(stream.get("height", 0) or 0)
        return {
            "duration": duration,
            "width": width,
            "height": height,
            "resolution": f"{width}x{height}",
            "is_4k": width >= 3840 or height >= 2160,
            "is_2k": width >= 2560,
            "is_1080p": width >= 1920,
        }
    except Exception as e:
        log.error(f"Probe error: {e}")
        return {"duration": 0, "width": 0, "height": 0, "resolution": "?", "is_4k": False, "is_2k": False, "is_1080p": False}

def generate_thumbnail(video_path, video_id):
    thumb_file = f"{video_id}.jpg"
    thumb_path = os.path.join(THUMBS_DIR, thumb_file)
    try:
        info = probe_video(video_path)
        duration = info["duration"]
        seek = max(1, duration * 0.1) if duration > 0 else 1
        subprocess.run(
            ["ffmpeg", "-y", "-ss", str(seek), "-i", video_path,
             "-vframes", "1", "-vf", "scale=320:-1", thumb_path],
            capture_output=True, timeout=60
        )
        with db() as c:
            c.execute("INSERT OR REPLACE INTO video_thumbs(video_id,thumb_file,duration,resolution) VALUES(?,?,?,?)",
                      (video_id, thumb_file, duration, info["resolution"]))
        return True
    except Exception as e:
        log.error(f"Thumbnail error: {e}")
        return False

def queue_email(to, subject, body):
    if GS().get("email_notifications") != "1": return
    try:
        with db() as c:
            c.execute("INSERT INTO email_queue(to_email,subject,body,created_at) VALUES(?,?,?,?)",
                      (to, subject, body, time.time()))
    except: pass

def send_email_sync(to, subject, body):
    try:
        s = GS()
        msg = MIMEMultipart()
        msg['From'] = s["sender_email"]
        msg['To'] = to
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'html'))
        with smtplib.SMTP(s["smtp_host"], int(s["smtp_port"])) as srv:
            srv.starttls()
            srv.login(s["sender_email"], s["sender_app_password"])
            srv.send_message(msg)
        return True
    except Exception as e:
        log.error(f"Email error: {e}")
        return False

def email_worker():
    while True:
        try:
            with db() as c:
                m = c.execute("SELECT * FROM email_queue WHERE status='pending' ORDER BY created_at LIMIT 1").fetchone()
            if m:
                ok = send_email_sync(m["to_email"], m["subject"], m["body"])
                with db() as c:
                    c.execute("UPDATE email_queue SET status=? WHERE id=?",
                              ('sent' if ok else 'failed', m["id"]))
            else:
                time.sleep(10)
        except Exception as e:
            log.error(f"Email worker: {e}")
            time.sleep(30)

def expiry_checker():
    while True:
        try:
            s = GS()
            if s.get("email_notifications") == "1":
                with db() as c:
                    soon = c.execute("SELECT * FROM users WHERE sub_expires > ? AND sub_expires < ?",
                                    (time.time(), time.time() + 3*86400)).fetchall()
                for u in soon:
                    try:
                        queue_email(u["email"], "⏰ Subscription Expiry Warning",
                                    f"<p>Aapki subscription {datetime.datetime.fromtimestamp(u['sub_expires']).strftime('%d %b %Y')} ko khatam ho jayegi. Renew karein!</p>")
                    except: pass
            time.sleep(21600)
        except: time.sleep(3600)

# ═══════════════════════════════════════════════════════════════════
#  STREAM ENGINE — 4K SUPPORTED + WATCHDOG
# ═══════════════════════════════════════════════════════════════════
STR = {}
STR_L = threading.Lock()

def LIVE(sid):
    with STR_L:
        st = STR.get(sid)
        return bool(st and st.get("running"))

def _watchdog(sid, proc, started, max_silence=90):
    last_activity = [time.time()]

    def _reader(pipe):
        try:
            for line in iter(pipe.readline, b''):
                last_activity[0] = time.time()
                if line:
                    txt = line.decode('utf-8', 'ignore').strip()
                    if txt and any(kw in txt.lower() for kw in ("error", "broken", "fail", "timeout", "refused")):
                        log.warning(f"[FFMPEG {sid}] {txt[-180:]}")
                        stream_log(sid, "warning", txt[-200:])
        except Exception:
            pass

    threading.Thread(target=_reader, args=(proc.stderr,), daemon=True).start()

    while True:
        time.sleep(20)
        with STR_L:
            if sid not in STR or not STR[sid].get("running"):
                break
        if proc.poll() is not None:
            break
        silence = time.time() - last_activity[0]
        if silence > max_silence:
            log.warning(f"⚠️  FFmpeg HANG slot {sid} ({int(silence)}s silent) → killing")
            stream_log(sid, "error", f"HANG detected ({int(silence)}s silent) - killing")
            try: proc.kill()
            except Exception: pass
            break

def START(sid, suid):
    user = RU(suid)
    if not user: return False, "User not found"
    if not IS(user): return False, "Subscription expired"
    slot = GSL1(sid, user["id"])
    if not slot: return False, "Slot not found"

    with STR_L:
        if sid in STR and STR[sid].get("running"): return False, "Already running"

    key = DEC(slot["stream_key"])
    if not key: return False, "Stream key corrupted"

    vids = GSV(sid)
    if not vids: return False, "No videos uploaded"

    paths = [os.path.join(VIDEOS_DIR, v["filename"]) for v in vids
             if os.path.exists(os.path.join(VIDEOS_DIR, v["filename"]))]
    if not paths: return False, "Video files missing from disk"

    # 4K SUPPORT: Resolution from slot
    res_key = slot.get("resolution_key", "1080p") if hasattr(slot, "get") else "1080p"
    if res_key not in RESOLUTIONS:
        res_key = "1080p"
    preset = RESOLUTIONS[res_key]
    resolution = slot["resolution"] or preset["size"]
    bitrate = slot["bitrate"] or preset["bitrate"]
    fps = slot["fps"] or preset["fps"]

    log.info(f"🎬 Starting slot {sid} at {res_key} ({resolution}, {bitrate}k, {fps}fps)")

    st = {"proc": None, "running": True, "started": time.time(), "restarts": 0, "resolution": res_key}
    with STR_L:
        STR[sid] = st

    def w():
        cf = os.path.join(VIDEOS_DIR, f".c_{sid}.txt")
        try:
            with open(cf, "w") as f:
                for p in paths:
                    f.write(f"file '{p}'\n")
        except Exception as e:
            log.error(f"Concat file error: {e}")
            with STR_L: STR.pop(sid, None)
            return

        hls_dir = os.path.join(HLS_DIR, sid)
        os.makedirs(hls_dir, exist_ok=True)
        hls_playlist = os.path.join(hls_dir, "index.m3u8")

        # 4K-READY FFmpeg command
        # -vf scale se 4K video ko 1080p bana sakte hain (CPU save)
        # -preset veryfast 4K ke liye zaroori
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
            "-re", "-f", "concat", "-safe", "0", "-stream_loop", "-1", "-i", cf,
            # Video codec
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-tune", "zerolatency",
            "-b:v", f"{bitrate}k",
            "-maxrate", f"{bitrate}k",
            "-bufsize", f"{bitrate*2}k",
            "-pix_fmt", "yuv420p",
            # 4K scaling
            "-vf", f"scale={resolution.replace('x', ':')}:force_original_aspect_ratio=decrease,pad={resolution.replace('x', ':')}:(ow-iw)/2:(oh-ih)/2",
            "-r", str(fps),
            "-g", str(fps * 2),
            # Audio
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100",
            # Output
            "-flvflags", "+no_duration_filesize",
            "-f", "flv",
            "-rw_timeout", "15000000",
            f"{YT_RTMP}/{key}"
        ]

        log.info(f"🎬 FFmpeg cmd: {' '.join(cmd[:8])}... {resolution} {bitrate}k")

        restart_count = 0
        last_start = 0
        while True:
            with STR_L:
                if sid not in STR or not STR[sid].get("running"):
                    break

            restart_hours = int(GS().get("auto_restart_hours", 0))
            if restart_hours > 0 and last_start > 0:
                elapsed_h = (time.time() - last_start) / 3600
                if elapsed_h >= restart_hours:
                    log.info(f"🔄 Auto-restart triggered ({elapsed_h:.1f}h)")
                    stream_log(sid, "info", f"Auto-restart after {elapsed_h:.1f}h")
                    last_start = 0

            restart_count += 1
            last_start = time.time()
            with STR_L:
                if sid in STR:
                    STR[sid]["restarts"] = restart_count
                    STR[sid]["proc"] = None

            log.info(f"▶️  FFmpeg start slot {sid} (attempt #{restart_count}, {res_key})")
            stream_log(sid, "info", f"FFmpeg started (attempt #{restart_count}, {res_key})")

            try:
                p = subprocess.Popen(
                    cmd,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    bufsize=1
                )
                with STR_L:
                    if sid in STR: STR[sid]["proc"] = p

                threading.Thread(
                    target=_watchdog,
                    args=(sid, p, time.time(), 90),
                    daemon=True
                ).start()

                p.wait()
                rc = p.returncode
                log.warning(f"⚠️  FFmpeg exit slot {sid} rc={rc} (attempt #{restart_count})")
                stream_log(sid, "warning", f"FFmpeg exited with code {rc}")

            except Exception as e:
                log.error(f"FFMPEG spawn error: {e}")
                stream_log(sid, "error", f"Spawn error: {str(e)[:150]}")

            with STR_L:
                if sid not in STR or not STR[sid].get("running"):
                    break

            log.info("⏳ Restart in 15s...")
            time.sleep(15)

        try: os.remove(cf)
        except: pass
        with STR_L: STR.pop(sid, None)
        log.info(f"🛑 Slot {sid} worker stopped")
        stream_log(sid, "info", "Worker stopped")

    threading.Thread(target=w, daemon=True).start()
    return True, f"Live Started ({res_key})!"

def STOP(sid):
    with STR_L:
        st = STR.get(sid)
        if not st: return False, "Not running"
        st["running"] = False
        proc = st.get("proc")
        started = st.get("started", 0)
    if proc:
        try:
            proc.terminate()
            try: proc.wait(timeout=5)
            except: proc.kill()
        except: pass
    if started:
        up = time.time() - started
        with db() as c:
            c.execute("UPDATE slots SET total_uptime=COALESCE(total_uptime,0)+? WHERE id=?", (up, sid))
    stream_log(sid, "info", "Stream stopped by user")
    return True, "Stopped"

# ═══════════════════════════════════════════════════════════════════
#  UI STYLES
# ═══════════════════════════════════════════════════════════════════
def CSS(s):
    glow_intensity = int(s.get("color_glow_intensity", 51))
    return f""":root{{
--bg:{s.get('color_bg','#05080f')};
--surface:{s.get('color_surface','rgba(20,25,35,.4)')};
--surface-2:rgba(30,40,55,.6);
--border:{s.get('color_border','rgba(255,255,255,.08)')};
--text:{s.get('color_text','#fff')};
--text-3:{s.get('color_muted','#8b9bb4')};
--accent:{s.get('color_primary','#00e5ff')};
--accent-2:{s.get('color_secondary','#7c3aed')};
--success:{s.get('color_success','#10b981')};
--danger:{s.get('color_danger','#ef4444')};
--warn:{s.get('color_warning','#f59e0b')};
--glow:{s.get('color_primary','#00e5ff')}{glow_intensity:02x};
--radius:{s.get('border_radius','20')}px;
--font-size:{s.get('font_size_base','16')}px;
}}
body{{font-family:'{s.get('font_family','Outfit')}',sans-serif!important;background:var(--bg)!important;color:var(--text)!important;font-size:var(--font-size)!important}}
.card{{border-radius:var(--radius)!important;padding:{s.get('card_padding','2.5')}rem!important}}
.btn-primary{{border-radius:var(--radius)!important;}}
.container{{max-width:{s.get('container_width','1200')}px!important;}}
[data-theme="light"]{{--bg:#f5f7fa;--surface:rgba(255,255,255,.7);--surface-2:rgba(240,242,245,.9);--text:#1a202c;--text-3:#64748b;--border:rgba(0,0,0,.08);}}"""

BASE_T = '''<!DOCTYPE html><html lang="en" data-theme="dark"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{{ sn }} — {{ title }}</title>
<link href="https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;500;600;700;800&family=Inter:wght@300;400;500;600;700;800&family=Poppins:wght@300;400;500;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css">
<style>{{ css|safe }}
*{margin:0;padding:0;box-sizing:border-box;}
body{min-height:100vh;display:flex;flex-direction:column;overflow-x:hidden;}
body::before{content:'';position:fixed;top:0;left:0;width:100%;height:100%;background:radial-gradient(circle at 15% 50%,var(--glow) 0%,transparent 50%),radial-gradient(circle at 85% 30%,rgba(124,58,237,0.15) 0%,transparent 50%);z-index:-1;pointer-events:none}
.navbar{background:{{ navbar_bg|safe }};backdrop-filter:blur(20px);border-bottom:1px solid var(--border);padding:1.2rem 2rem;display:flex;justify-content:space-between;align-items:center;position:sticky;top:0;z-index:100;gap:1rem;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:.8rem;font-size:1.5rem;font-weight:800;color:var(--text);text-decoration:none;}
.brand .logo{width:{{ logo_size }}px;height:{{ logo_size }}px;border-radius:12px;background:linear-gradient(135deg,var(--accent),var(--accent-2));display:flex;align-items:center;justify-content:center;color:#fff;font-size:1.2rem;box-shadow:0 4px 20px var(--glow)}
.content{flex:1;padding:3rem 1.5rem;max-width:{{ container_w }}px;margin:0 auto;width:100%}
.card{background:var(--surface);backdrop-filter:blur(20px);border:1px solid var(--border);padding:2.5rem;margin-bottom:1.5rem;box-shadow:0 10px 40px rgba(0,0,0,0.4);position:relative;overflow:hidden}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:.5rem;padding:1rem 1.8rem;border:none;border-radius:12px;font-weight:700;cursor:pointer;text-decoration:none;font-family:inherit;font-size:1rem;}
.btn-primary{background:linear-gradient(135deg,var(--accent),var(--accent-2));color:#fff;box-shadow:0 8px 25px var(--glow)}
.btn-danger{background:linear-gradient(135deg,#ef4444,#b91c1c);color:#fff}
.btn-success{background:linear-gradient(135deg,#10b981,#047857);color:#fff}
.btn-warn{background:linear-gradient(135deg,#f59e0b,#b45309);color:#fff}
.btn-outline{background:rgba(255,255,255,0.03);border:1px solid rgba(255,255,255,0.1);color:var(--text)}
.btn-block{width:100%}.btn-sm{padding:.6rem 1.2rem;font-size:.85rem;border-radius:8px}
.form-group{margin-bottom:1.5rem}
label{display:block;margin-bottom:.6rem;color:var(--text-3);font-size:.9rem;font-weight:500}
input,textarea,select{width:100%;padding:1rem 1.2rem;background:rgba(0,0,0,0.2);border:1px solid var(--border);border-radius:12px;color:var(--text);font-family:inherit;font-size:1rem;}
input:focus,textarea:focus,select:focus{outline:none;border-color:var(--accent);}
.alert{padding:1rem 1.2rem;border-radius:12px;margin-bottom:1rem;font-weight:600;display:flex;align-items:center;gap:.8rem;border:1px solid;}
.alert-success{background:rgba(16,185,129,.15);color:var(--success);border-color:rgba(16,185,129,.3)}
.alert-error{background:rgba(239,68,68,.15);color:var(--danger);border-color:rgba(239,68,68,.3)}
.alert-warn{background:rgba(245,158,11,.15);color:var(--warn);border-color:rgba(245,158,11,.3)}
.grid{display:grid;gap:1.2rem}
.grid-2{grid-template-columns:repeat(auto-fit,minmax(280px,1fr))}
.grid-3{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))}
.grid-4{grid-template-columns:repeat(auto-fit,minmax(200px,1fr))}
.plan-card{border:1px solid var(--border);border-radius:20px;padding:2rem 1.5rem;text-align:center;cursor:pointer;background:rgba(255,255,255,0.02);position:relative;}
.plan-card.active{border-color:var(--accent);background:var(--glow);}
.plan-tag{position:absolute;top:-12px;left:50%;transform:translateX(-50%);background:linear-gradient(135deg,var(--accent),var(--accent-2));color:#fff;font-size:.7rem;font-weight:800;text-transform:uppercase;padding:.35rem 1rem;border-radius:20px;letter-spacing:1px;}
.plan-price{font-size:2.5rem;font-weight:800;margin-bottom:.3rem;color:var(--text);}
.plan-days{font-size:.85rem;color:var(--text-3);font-weight:600;text-transform:uppercase;letter-spacing:1px}
.auth-wrap{min-height:100vh;display:flex;align-items:center;justify-content:center;padding:2rem 1rem}
.auth-card{width:100%;max-width:450px;background:rgba(15,20,30,0.7);backdrop-filter:blur(24px);border:1px solid rgba(255,255,255,0.1);border-radius:24px;padding:3rem;}
.footer{padding:2rem;text-align:center;border-top:1px solid var(--border);background:rgba(0,0,0,0.2);margin-top:auto}
.social-icon{width:45px;height:45px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;font-size:1.2rem;color:#fff;margin:0 .5rem;}
.social-icon.yt{background:#ff0000}.social-icon.tg{background:#0088cc}.social-icon.wa{background:#25d366}.social-icon.ig{background:linear-gradient(45deg,#f09433,#dc2743,#bc1888)}
.status-badge{display:inline-flex;align-items:center;gap:.35rem;padding:.3rem .8rem;border-radius:20px;font-size:.7rem;font-weight:800;text-transform:uppercase;letter-spacing:1px}
.status-live{background:rgba(239,68,68,.15);color:#ef4444;border:1px solid rgba(239,68,68,.3);}
.status-offline{background:rgba(148,163,184,.15);color:var(--text-3);border:1px solid var(--border)}
.status-4k{background:linear-gradient(135deg,#ff6b6b,#ff8e53);color:#fff;font-weight:800}
.slot-item{background:rgba(255,255,255,0.02);border:1px solid var(--border);border-radius:20px;padding:1.5rem;margin-bottom:1rem;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:1rem;}
.locked-banner{background:linear-gradient(135deg,rgba(239,68,68,.1),rgba(245,158,11,.1));border:1px solid rgba(239,68,68,.3);border-radius:24px;padding:3rem 2rem;text-align:center;margin-bottom:2rem}
.qr-box{background:#fff;padding:15px;border-radius:20px;display:inline-block;margin:1.5rem 0;box-shadow:0 15px 40px rgba(0,0,0,0.5)}
.upload-area{cursor:pointer;display:block;text-align:center;border:2px dashed var(--border);padding:4rem 1rem;border-radius:20px;background:rgba(0,0,0,0.2);}
.tab-bar{display:flex;gap:.5rem;flex-wrap:wrap;margin-bottom:2rem;background:rgba(0,0,0,0.2);padding:.5rem;border-radius:16px;border:1px solid var(--border)}
.tab-bar a{padding:.7rem 1.2rem;border-radius:12px;text-decoration:none;color:var(--text-3);font-weight:600;font-size:.9rem;}
.tab-bar a.active{background:linear-gradient(135deg,var(--accent),var(--accent-2));color:#fff;}
.admin-section{background:rgba(0,0,0,0.2);border:1px solid var(--border);border-radius:16px;padding:1.8rem;margin-bottom:1.5rem}
.admin-section h4{margin-bottom:1.2rem;color:var(--accent);font-size:1.1rem;text-transform:uppercase;border-bottom:1px solid var(--border);padding-bottom:.5rem}
.coupon-card{background:rgba(255,255,255,0.03);border:1px solid var(--border);border-radius:14px;padding:1.2rem;margin-bottom:1rem;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap}
.coupon-code{font-family:monospace;font-weight:800;font-size:1.3rem;color:var(--accent);letter-spacing:4px;background:rgba(0,229,255,0.1);padding:.3rem .8rem;border-radius:8px;display:inline-block}
.theme-toggle{background:rgba(255,255,255,0.05);border:1px solid var(--border);color:var(--text);font-size:1.1rem;cursor:pointer;padding:.6rem .8rem;border-radius:10px;}
.res-badge{display:inline-flex;align-items:center;gap:.3rem;padding:.25rem .6rem;border-radius:8px;font-size:.7rem;font-weight:800;background:rgba(0,229,255,0.15);color:var(--accent)}
.res-badge.uhd{background:linear-gradient(135deg,#ff6b6b,#ff8e53);color:#fff}
@media(max-width:640px){.navbar{padding:1rem}.content{padding:1.5rem 1rem}.card,.auth-card{padding:1.5rem}}
{{ custom_css|safe }}
</style></head><body>
{% if ann %}<div style="background:{{ abg }};color:{{ aco }};padding:.8rem;text-align:center;font-weight:600;"><i class="fas fa-bullhorn"></i> {{ ann }}</div>{% endif %}
{% if session.get('uid') %}
<nav class="navbar">
  <a href="/dashboard" class="brand"><div class="logo">{{ sl }}</div><span>{{ sn }}</span></a>
  <div style="display:flex;gap:.8rem;align-items:center;flex-wrap:wrap">
    <span style="font-size:.85rem;color:var(--text-3);font-weight:600;"><i class="fas fa-user-circle"></i> {{ session.email }}</span>
    {% if session.email.lower() == ae.lower() %}
    <a href="/admin" class="btn btn-outline btn-sm" style="border-color:var(--warn);color:var(--warn);"><i class="fas fa-crown"></i> Admin</a>
    {% endif %}
    <button class="theme-toggle" onclick="toggleTheme()" title="Toggle theme"><i id="theme-icon" class="fas fa-moon"></i></button>
    <a href="/logout" class="btn btn-outline btn-sm"><i class="fas fa-sign-out-alt"></i> Logout</a>
  </div>
</nav>
{% endif %}

<div class="content">
  {% with msgs=get_flashed_messages(with_categories=true) %}
    {% for c,m in msgs %}
      <div class="alert alert-{{ 'success' if c=='success' else ('warn' if c=='warn' else 'error') }}"><i class="fas fa-info-circle"></i> {{ m }}</div>
    {% endfor %}
  {% endwith %}
  {{ body|safe }}
</div>

<footer class="footer">
  {% if show_social %}
  <div style="margin-bottom:1.5rem">
    {% if yt %}<a href="{{ yt }}" target="_blank" class="social-icon yt"><i class="fab fa-youtube"></i></a>{% endif %}
    {% if tg %}<a href="{{ tg }}" target="_blank" class="social-icon tg"><i class="fab fa-telegram-plane"></i></a>{% endif %}
    {% if wa %}<a href="{{ wa }}" target="_blank" class="social-icon wa"><i class="fab fa-whatsapp"></i></a>{% endif %}
    {% if ig %}<a href="{{ ig }}" target="_blank" class="social-icon ig"><i class="fab fa-instagram"></i></a>{% endif %}
  </div>
  {% endif %}
  <div style="font-size:.95rem;color:var(--text-3);font-weight:500;">{{ ft }}</div>
</footer>

<script>
function toggleTheme(){
    const h=document.documentElement;
    const d=h.getAttribute('data-theme')==='dark';
    h.setAttribute('data-theme',d?'light':'dark');
    const ic=document.getElementById('theme-icon');
    if(ic) ic.className=d?'fas fa-sun':'fas fa-moon';
    try{localStorage.setItem('sn_theme',d?'light':'dark')}catch(e){}
}
try{const t=localStorage.getItem('sn_theme');if(t){document.documentElement.setAttribute('data-theme',t);window.addEventListener('DOMContentLoaded',()=>{const ic=document.getElementById('theme-icon');if(ic)ic.className=t==='light'?'fas fa-sun':'fas fa-moon'})}}catch(e){}
</script>
</body></html>'''

def render(title, body):
    s = GS()
    return render_template_string(BASE_T, title=title, body=body, sn=s.get("site_name","SN STREAM"),
        sl=s.get("site_logo_letter","⚡"), ae=s["admin_email"], ann=s.get("announcement",""),
        aco=s.get("announcement_color","#fff"), abg=s.get("announcement_bg","#7c3aed"),
        yt=s.get("youtube_url",""), tg=s.get("telegram_url",""), wa=s.get("whatsapp_url",""),
        ig=s.get("instagram_url",""), ft=s.get("footer_text",""), css=CSS(s),
        navbar_bg=s.get("color_navbar","rgba(10,15,25,0.7)"),
        logo_size=s.get("navbar_logo_size","42"),
        container_w=s.get("container_width","1200"),
        custom_css=s.get("custom_css",""),
        show_social=s.get("footer_show_social","1") == "1")

@app.errorhandler(403)
def h403(e): return render("403", f"<div class='card'><h2>403</h2><p>{str(e.description)}</p><a href='/login' class='btn btn-primary' style='margin-top:1rem'>Back</a></div>"), 403
@app.errorhandler(404)
def h404(e): return render("404", "<div class='card'><h2>404</h2><a href='/dashboard' class='btn btn-primary'>Home</a></div>"), 404
@app.errorhandler(413)
def h413(e): return render("Too Large", "<div class='card'><h2>File too large</h2><p>Max " + os.environ.get("MAX_UPLOAD_MB", "700") + " MB per video. Contact admin.</p><a href='/dashboard' class='btn btn-primary'>Back</a></div>"), 413
@app.errorhandler(503)
def h503(e): return render("Maint", f"<div class='card'><h2>Maintenance</h2><p>{str(e.description)}</p></div>"), 503

@app.route("/")
def landing():
    if session.get("uid"): return redirect(url_for("dashboard"))
    s = GS()
    f = "" if s.get("landing_show_features") != "1" else f'<div style="margin-top:5rem;display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:1.5rem;max-width:950px;margin-left:auto;margin-right:auto"><div class="card" style="padding:2rem;text-align:center"><i class="fas fa-bolt" style="font-size:2.5rem;color:var(--accent);margin-bottom:1rem;display:block"></i><h4 style="font-size:1.2rem;margin-bottom:.5rem">{s.get("landing_feature_1","4K Streaming")}</h4><p style="color:var(--text-3);font-size:.9rem">4K / 1080p / 720p supported.</p></div><div class="card" style="padding:2rem;text-align:center"><i class="fas fa-shield-alt" style="font-size:2.5rem;color:var(--success);margin-bottom:1rem;display:block"></i><h4 style="font-size:1.2rem;margin-bottom:.5rem">{s.get("landing_feature_2","Bank-Grade Security")}</h4><p style="color:var(--text-3);font-size:.9rem">Encrypted keys.</p></div><div class="card" style="padding:2rem;text-align:center"><i class="fas fa-rocket" style="font-size:2.5rem;color:var(--accent-2);margin-bottom:1rem;display:block"></i><h4 style="font-size:1.2rem;margin-bottom:.5rem">{s.get("landing_feature_3","Fast Setup")}</h4><p style="color:var(--text-3);font-size:.9rem">Go live in minutes.</p></div></div>'
    body = f'<div style="text-align:center;padding:5rem 1rem"><h1 style="font-size:3.5rem;font-weight:800;margin-bottom:1.5rem;line-height:1.2">{s.get("landing_title","Welcome")}</h1><p style="font-size:1.2rem;color:var(--text-3);max-width:650px;margin:0 auto 3rem;line-height:1.6">{s.get("landing_subtitle","")}</p><div style="display:flex;gap:1.5rem;justify-content:center;flex-wrap:wrap"><a href="/login" class="btn btn-primary" style="padding:1.2rem 3rem;font-size:1.1rem">{s.get("landing_btn_text","Login")}</a><a href="/register" class="btn btn-outline" style="padding:1.2rem 3rem;font-size:1.1rem">{s.get("landing_btn2_text","Register")}</a></div>{f}</div>'
    return render("Welcome", body)

@app.route("/register", methods=["GET","POST"])
def register():
    if session.get("uid"): return redirect(url_for("dashboard"))
    s = GS()
    if s.get("registration_open") != "1": flash("Registration closed", "warn"); return redirect(url_for("login"))
    if request.method == "POST":
        if not VCSRF(): abort(403)
        email = request.form.get("email","").strip().lower()
        pwd = request.form.get("password","")
        name = request.form.get("name","").strip() or email.split("@")[0]
        ref = ""
        if len(pwd) < 6: flash("Password must be 6+ chars", "error"); return redirect(url_for("register"))
        if email.split("@")[-1] in BANNED_DOMAINS: flash("Temp emails banned", "error"); return redirect(url_for("register"))
        if GUE(email): flash("Email already registered", "error"); return redirect(url_for("register"))
        uid = uuid.uuid4().hex[:12]; my_ref = "REF" + uid[:6].upper()
        is_admin = 1 if email == s["admin_email"].lower() else 0
        referred_by = None
        if ref:
            with db() as c: r = c.execute("SELECT id FROM users WHERE referral_code=?", (ref,)).fetchone()
            if r: referred_by = r["id"]
        with db() as c:
            c.execute("INSERT INTO users(id,email,name,pass_hash,is_admin,created_at,referral_code,referred_by) VALUES(?,?,?,?,?,?,?,?)",
                      (uid, email, name, generate_password_hash(pwd, method='pbkdf2:sha256:600000'), is_admin, time.strftime("%Y-%m-%d %H:%M"), my_ref, referred_by))
        if referred_by:
            rw = float(s.get("referral_reward", 50))
            WA(referred_by, rw, "referral", f"Bonus {email}"); WA(uid, rw, "welcome", "Welcome")
            NT(referred_by, "Referral Bonus", f"₹{rw} earned!")
        NT(uid, "Welcome!", f"Welcome to {s['site_name']}!")
        log_activity(uid, "register", email, request.remote_addr)
        session.clear(); session["uid"] = uid; session["email"] = email; session["name"] = name
        flash("Registered successfully!", "success"); return redirect(url_for("dashboard"))

    body = f'''<div class="auth-wrap"><div class="auth-card">
        <h2 style="text-align:center;font-size:1.8rem;margin-bottom:.5rem">Create Account</h2>
        <p style="text-align:center;color:var(--text-3);margin-bottom:2.5rem;font-size:.95rem">Join us and start streaming in 4K</p>
        <form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}">
        <div class="form-group"><label>Email Address</label><input type="email" name="email" required placeholder="name@example.com"></div>
        <div class="form-group"><label>Full Name</label><input name="name" placeholder="John Doe"></div>
        <div class="form-group"><label>Password</label><input type="password" name="password" required placeholder="••••••••"></div>
        
        <button class="btn btn-primary btn-block" style="margin-top:1rem">Create Account</button></form>
        <p style="text-align:center;margin-top:2rem;font-size:.95rem;color:var(--text-3)">Already have an account? <a href="/login" style="color:var(--accent);font-weight:700;text-decoration:none">Login here</a></p>
    </div></div>'''
    return render("Register", body)

@app.route("/login", methods=["GET","POST"])
def login():
    if session.get("uid"): return redirect(url_for("dashboard"))
    s = GS()
    show_totp = False
    if request.method == "POST":
        if not VCSRF(): abort(403)
        ip = request.remote_addr or "unknown"
        max_att = int(s.get("max_login_attempts", 5))
        if not check_rate_limit(f"login:{ip}", max_att, 300):
            flash("Too many attempts. 5 min wait karein.", "error")
            return redirect(url_for("login"))
        email = request.form.get("email","").strip().lower()
        pwd = request.form.get("password","")
        if True:
            user = GUE(email)
            ok = bool(user and check_password_hash(user["pass_hash"], pwd))
            sec_ = s.get("admin_2fa_secret", "")
            if ok and user.get("is_admin") and sec_ and HAS_PYOTP and not pyotp.TOTP(sec_).verify(request.form.get("totp","").strip(), valid_window=1):
                ok, show_totp = False, True
            if ok:
                session.clear(); session["uid"] = user["id"]; session["email"] = user["email"]; session["name"] = user["name"]
                log_activity(user["id"], "login", email, ip)
                if user.get("is_admin"):
                    flash("Welcome Admin!", "success"); return redirect(url_for("admin_panel"))
                return redirect(url_for("dashboard"))
            flash("Invalid email or password", "error")

    totp_field = f'<div class="form-group"><label>2FA Code (6 digits)</label><input name="totp" required maxlength="6" pattern="[0-9]{{6}}" placeholder="123456" style="text-align:center;letter-spacing:8px;font-family:monospace;font-size:1.3rem"></div>' if show_totp else ""

    body = f'''<div class="auth-wrap"><div class="auth-card">
        <h2 style="text-align:center;font-size:1.8rem;margin-bottom:.5rem">Welcome Back</h2>
        <p style="text-align:center;color:var(--text-3);margin-bottom:2.5rem;font-size:.95rem">Login to manage your 4K streams</p>
        <form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}">
        <div class="form-group"><label>Email Address</label><input type="email" name="email" required placeholder="name@example.com"></div>
        <div class="form-group"><label>Password</label><input type="password" name="password" required placeholder="••••••••"></div>
        {totp_field}
        <button class="btn btn-primary btn-block" style="margin-top:1rem">Login</button></form>
        <p style="text-align:center;margin-top:2rem;font-size:.95rem;color:var(--text-3)">Don't have an account? <a href="/register" style="color:var(--accent);font-weight:700;text-decoration:none">Register now</a></p>
    </div></div>'''
    return render("Login", body)

@app.route("/logout")
def logout():
    log_activity(session.get("uid",""), "logout", "", request.remote_addr)
    session.clear(); return redirect(url_for("landing"))

@app.route("/dashboard")
def dashboard():
    if not session.get("uid"): return redirect(url_for("login"))
    user = RU(session["uid"])
    if not user: session.clear(); return redirect(url_for("login"))
    if user.get("is_admin") and session["uid"] != "free_user": return redirect(url_for("admin_panel"))
    s = GS()

    if not IS(user):
        plans = ""
        for p in GP():
            tag = f'<div class="plan-tag">{p["tag"]}</div>' if p.get("tag") else ""
            plans += f'<div class="plan-card" data-days="{p["days"]}" data-price="{p["price"]}" onclick="sel(this)">{tag}<div class="plan-price">₹{int(p["price"])}</div><div class="plan-days">{p["days"]} Days</div></div>'

        body = f'''<div class="locked-banner">
            <h2 style="font-size:2rem;margin-bottom:.5rem">🔒 Premium Access</h2>
            <p style="color:var(--text-3);font-size:1.1rem">{s.get("payment_instructions","")}</p>
        </div>
        <div class="card"><h3 style="margin-bottom:2rem;text-align:center;font-size:1.5rem">Select Your Plan</h3>
        <div class="grid grid-4">{plans}</div>

        <div id="pay-sec" style="display:none;max-width:500px;margin:3rem auto 0;border-top:1px solid var(--border);padding-top:2.5rem">
            <h3 style="text-align:center;margin-bottom:1.5rem">Total Amount: <span style="color:var(--accent)">₹<span id="amt">0</span></span></h3>

            <div style="text-align:center">
                <div class="qr-box" style="background:white; padding:15px; border-radius:20px; display:inline-block;">
                    <img id="qr-img" src="https://api.qrserver.com/v1/create-qr-code/?size=250x250&data=upi://pay?pa={s["upi_id"]}%26pn={s["upi_name"]}" style="width:250px;height:250px;display:block;border-radius:10px;">
                </div>
            </div>

            <div style="text-align:center; margin-bottom:1.5rem;">
                <p style="font-size:.95rem;color:var(--text-3);margin-bottom:.5rem">Or copy UPI ID to pay manually:</p>
                <div style="display:flex; align-items:center; justify-content:center; gap:10px; background:rgba(255,255,255,0.05); padding:10px 15px; border-radius:10px; border:1px solid var(--border); display:inline-flex;">
                    <span style="font-family:monospace; font-weight:bold; color:var(--accent); font-size:1.1rem;">{s["upi_id"]}</span>
                    <button onclick="copyUpi()" class="btn btn-primary btn-sm" style="padding:.4rem .8rem;"><i class="fas fa-copy"></i> Copy</button>
                </div>
            </div>

            <div style="display:flex;gap:10px;justify-content:center;margin-bottom:2rem;">
                <a id="upi-btn" href="#" class="btn btn-primary" style="border-radius:50px; padding: 1rem 2rem; font-size: 1.1rem;"><i class="fas fa-mobile-alt"></i> Pay with UPI App</a>
            </div>

            <div id="cbox" style="display:none;margin:1.5rem 0;padding:1.5rem;background:rgba(0,0,0,0.2);border:1px dashed var(--border);border-radius:16px">
                <label>🎟️ Apply Coupon</label>
                <div style="display:flex;gap:.5rem;margin-top:.5rem"><input id="cin" placeholder="Enter Code" style="flex:1;text-transform:uppercase"><button class="btn btn-primary btn-sm" onclick="ac()">Apply</button></div>
                <div id="cm" style="margin-top:.8rem;font-size:.9rem;font-weight:600"></div>
            </div>

            <form method="POST" action="/submit_payment"><input type="hidden" name="_csrf" value="{CSRF()}">
            <input type="hidden" name="plan_days" id="pd" value="0"><input type="hidden" name="amount" id="pa" value="0">
            <input type="hidden" name="original_amount" id="po" value="0"><input type="hidden" name="discount" id="pdi" value="0">
            <input type="hidden" name="coupon_code" id="pc" value="">
            <div class="form-group"><label>UTR / Transaction ID (12 digits)</label><input name="utr" required minlength="12" maxlength="12" pattern="[0-9]{{12}}" placeholder="123456789012" style="text-align:center;letter-spacing:5px;font-family:monospace;font-size:1.2rem"></div>
            <button class="btn btn-success btn-block" style="padding:1.2rem;font-size:1.1rem">Submit Payment</button></form>

            <div style="text-align:center; margin-top:1.5rem; font-size:.9rem; color:var(--warn); background:rgba(245,158,11,0.1); padding:10px; border-radius:10px; border:1px solid rgba(245,158,11,0.3);">
                <i class="fas fa-info-circle"></i> Admin approval ke baad hi slot active hoga.
            </div>
        </div></div>
        <script>
        let sp=0,sd=0,ad=0,acd="";
        function sel(el){{
            document.querySelectorAll(".plan-card").forEach(x=>x.classList.remove("active"));
            el.classList.add("active");
            sd=el.dataset.days; sp=parseFloat(el.dataset.price); ad=0; acd="";
            document.getElementById("pd").value=sd;
            document.getElementById("pay-sec").style.display="block";
            document.getElementById("cbox").style.display=sp>=499?"block":"none";
            up();
        }}
        function up(){{
            const f=Math.max(0,sp-ad);
            document.getElementById("amt").innerText=f.toFixed(0);
            document.getElementById("pa").value=f;
            document.getElementById("po").value=sp;
            document.getElementById("pdi").value=ad;
            document.getElementById("pc").value=acd;
            const upiUrl = `upi://pay?pa={s["upi_id"]}&pn={s["upi_name"]}&am=${{f.toFixed(0)}}&cu=INR`;
            document.getElementById("qr-img").src = `https://api.qrserver.com/v1/create-qr-code/?size=250x250&data=${{encodeURIComponent(upiUrl)}}`;
            document.getElementById("upi-btn").href = upiUrl;
        }}
        function copyUpi(){{
            navigator.clipboard.writeText("{s["upi_id"]}");
            alert("UPI ID Copied!");
        }}
        async function ac(){{
            const c=document.getElementById("cin").value.trim().toUpperCase();
            const m=document.getElementById("cm");
            if(!c||sp<499){{ m.innerHTML="<span style=color:var(--danger)>Coupon valid on ₹499+ plans only</span>"; return; }}
            m.innerHTML="<span style=color:var(--warn)>Checking...</span>";
            try{{
                const r=await fetch("/validate_coupon",{{method:"POST",headers:{{"Content-Type":"application/json","X-CSRF":"{CSRF()}"}},body:JSON.stringify({{code:c,amount:sp}})}});
                const d=await r.json();
                if(d.ok){{ ad=d.discount;acd=c; m.innerHTML="<span style=color:var(--success)>✅ Coupon Applied! Save ₹"+d.discount.toFixed(0)+"</span>"; }}
                else{{ ad=0;acd=""; m.innerHTML="<span style=color:var(--danger)>"+d.message+"</span>"; }}
                up();
            }}catch(e){{}}
        }}
        </script>'''
        return render("Subscribe", body)

    slots = GSL(user["id"]); sd = []
    for sl in slots: sd.append({**sl, "videos": GSV(sl["id"]), "is_live": LIVE(sl["id"])})
    exp = "Lifetime Admin" if user.get("is_admin") else ("Free Access" if user["email"].lower() == s["free_email"].lower() else datetime.datetime.fromtimestamp(user["sub_expires"]).strftime("%d %b %Y, %I:%M %p"))
    wb = WB(user["id"])

    btns = '<a href="/new-slot" class="btn btn-primary"><i class="fas fa-plus"></i> Create Slot</a><a href="/support" class="btn btn-outline"><i class="fas fa-headset"></i> Support</a>'
    btns += '<a href="/pay" class="btn btn-primary"><i class="fas fa-credit-card"></i> Buy Plan (UPI auto)</a>'
    if s.get("show_wallet") == "1": btns += '<a href="/wallet" class="btn btn-outline"><i class="fas fa-wallet"></i> Wallet</a>'
    if s.get("show_history") == "1": btns += '<a href="/history" class="btn btn-outline"><i class="fas fa-history"></i> History</a>'

    st = f'<div style="background:rgba(255,255,255,0.03);padding:1rem 1.5rem;border-radius:16px;border:1px solid var(--border)"><div style="font-size:.75rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:.3rem">Active Plan</div><div style="font-weight:800;color:var(--accent);font-size:1.1rem">{exp}</div></div>'
    if s.get("show_wallet") == "1": st += f'<div style="background:rgba(255,255,255,0.03);padding:1rem 1.5rem;border-radius:16px;border:1px solid var(--border)"><div style="font-size:.75rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:.3rem">Wallet</div><div style="font-weight:800;color:var(--success);font-size:1.1rem">₹{wb:.0f}</div></div>'
    if s.get("show_referral") == "1": st += f'<div style="background:rgba(255,255,255,0.03);padding:1rem 1.5rem;border-radius:16px;border:1px solid var(--border)"><div style="font-size:.75rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px;margin-bottom:.3rem">Referral Code</div><div style="font-weight:800;color:var(--warn);font-size:1.1rem">{user.get("referral_code","-")}</div></div>'

    body = f'<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:2.5rem;flex-wrap:wrap;gap:1.5rem"><h2 style="font-size:2rem">Dashboard</h2><div style="display:flex;gap:1rem;flex-wrap:wrap">{st}</div></div><div style="margin-bottom:2.5rem;display:flex;gap:1rem;flex-wrap:wrap">{btns}</div>'

    if not sd: body += '<div class="card" style="text-align:center;padding:4rem 2rem"><i class="fas fa-tv" style="font-size:4rem;color:var(--border);margin-bottom:1.5rem"></i><h3 style="font-size:1.5rem">No active slots</h3><p style="color:var(--text-3);margin-top:.5rem">Create a slot to start streaming.</p></div>'

    for sl in sd:
        res_key = sl.get("resolution_key", "1080p") if hasattr(sl, "get") else "1080p"
        res_badge = f'<span class="res-badge {"uhd" if res_key == "2160p" else ""}"><i class="fas fa-tv"></i> {res_key}</span>' if res_key else ""
        bd = '<span class="status-badge status-live"><i class="fas fa-circle" style="font-size:.6rem"></i> LIVE</span>' if sl['is_live'] else '<span class="status-badge status-offline">OFFLINE</span>'
        act = f'<form method="POST" action="/slot/{sl["id"]}/stop" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><button class="btn btn-danger btn-sm"><i class="fas fa-stop"></i> Stop</button></form>' if sl['is_live'] else f'<form method="POST" action="/slot/{sl["id"]}/start" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><button class="btn btn-success btn-sm"><i class="fas fa-play"></i> Start</button></form>'
        body += f'''<div class="slot-item"><div style="flex:1;min-width:200px">
            <div style="display:flex;gap:1rem;align-items:center;margin-bottom:.5rem;flex-wrap:wrap"><h3 style="font-size:1.3rem">{sl["name"]}</h3>{bd} {res_badge}</div>
            <p style="font-size:.9rem;color:var(--text-3)"><i class="fas fa-video"></i> {len(sl["videos"])} videos uploaded</p>
            <div data-sid="{sl['id']}" id="health-{sl['id']}" style="font-size:.85rem;color:var(--text-3);margin-top:.5rem"></div>
        </div><div style="display:flex;gap:.5rem;flex-wrap:wrap">{act}<a href="/slot/{sl["id"]}" class="btn btn-outline btn-sm"><i class="fas fa-cog"></i> Manage</a><a href="/slot/{sl['id']}/logs" class="btn btn-outline btn-sm"><i class="fas fa-list"></i> Logs</a><form method="POST" action="/slot/{sl['id']}/delete" style="margin:0" onsubmit="return confirm('Delete this slot?')"><input type="hidden" name="_csrf" value="{CSRF()}"><button class="btn btn-danger btn-sm"><i class="fas fa-trash"></i></button></form></div></div>'''
    body += '''
    <script>
    function updateHealth(sid){
        fetch(`/api/slot/${sid}/health`).then(r=>r.json()).then(d=>{
            const el = document.getElementById(`health-${sid}`);
            if(!el) return;
            const up = d.uptime;
            const h = Math.floor(up/3600), m = Math.floor((up%3600)/60), s = up%60;
            el.innerHTML = d.live 
                ? `<span style="color:var(--success)">● LIVE</span> | ⏱ ${h}h ${m}m ${s}s | 🔄 ${d.restarts} restarts | ⚠️ ${d.errors_1h} errors/hr | 📺 ${d.resolution}`
                : `<span style="color:var(--danger)">● OFFLINE</span>`;
        }).catch(()=>{});
    }
    setInterval(()=>{
        document.querySelectorAll('[data-sid]').forEach(el=>updateHealth(el.dataset.sid));
    }, 10000);
    document.querySelectorAll('[data-sid]').forEach(el=>updateHealth(el.dataset.sid));
    </script>'''
    return render("Dashboard", body)

@app.route("/validate_coupon", methods=["POST"])
def vc():
    if not session.get("uid"): return jsonify(ok=False), 401
    if request.headers.get("X-CSRF","") != session.get("_csrf",""): return jsonify(ok=False), 403
    d = request.get_json(silent=True) or {}
    user = RU(session["uid"])
    if not user: return jsonify(ok=False), 400
    ok, msg, cp, disc = VC((d.get("code") or "").strip(), user["id"], float(d.get("amount", 0)))
    return jsonify(ok=ok, message=msg, discount=disc if ok else 0)

@app.route("/submit_payment", methods=["POST"])
def submit_payment():
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    user = RU(session["uid"])
    if not user: return redirect(url_for("dashboard"))
    try:
        days = int(request.form.get("plan_days", 0)); orig = float(request.form.get("original_amount", 0)); amt = float(request.form.get("amount", 0))
    except: flash("Invalid data", "error"); return redirect(url_for("dashboard"))
    utr = request.form.get("utr","").strip()
    cc = request.form.get("coupon_code","").strip().upper()
    ok, err = validate_utr(utr)
    if not ok: flash(f"❌ {err}", "error"); return redirect(url_for("dashboard"))
    with db() as c: plan = c.execute("SELECT * FROM plans WHERE days=? ORDER BY price DESC LIMIT 1", (days,)).fetchone()
    if not plan: flash("Invalid plan", "error"); return redirect(url_for("dashboard"))
    so = float(plan["price"]); fa = so; ad = 0; cp = None
    if cc:
        ok, msg, cp, disc = VC(cc, user["id"], so)
        if not ok: flash(msg, "error"); return redirect(url_for("dashboard"))
        ad = disc; fa = max(0, so - disc)
    with db() as c:
        if c.execute("SELECT id FROM payments WHERE utr=?", (utr,)).fetchone(): flash("This UTR has already been used", "error"); return redirect(url_for("dashboard"))
    pid = uuid.uuid4().hex[:12]
    with db() as c:
        c.execute("INSERT INTO payments(id,user_id,plan_days,amount,utr,status,created_at,coupon_code,discount,original_amount) VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (pid, user["id"], days, fa, utr, 'pending', time.strftime("%Y-%m-%d %H:%M"), cc if cp else "", ad, so))
    if cp: CC(cp["id"], user["id"], pid)
    NT(user["id"], "Payment Submitted", f"Your payment of ₹{fa:.0f} is pending verification.")
    log_activity(user["id"], "payment_submit", f"₹{fa:.0f}", request.remote_addr)
    flash("✅ Payment submitted successfully! Please wait for admin approval.", "success"); return redirect(url_for("dashboard"))

@app.route("/wallet")
def wallet():
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    with db() as c: txs = [dict(r) for r in c.execute("SELECT * FROM wallet_tx WHERE user_id=? ORDER BY created_at DESC LIMIT 30", (u["id"],)).fetchall()]
    rows = "".join([f'<div style="padding:1.2rem;background:rgba(255,255,255,0.03);border-radius:14px;margin-bottom:.8rem;display:flex;justify-content:space-between;align-items:center;border:1px solid var(--border)"><div><div style="font-weight:600">{t["note"]}</div><div style="font-size:.8rem;color:var(--text-3)">{t["created_at"]}</div></div><b style="font-size:1.2rem;color:{"var(--success)" if t["amount"]>0 else "var(--danger)"}">{"+" if t["amount"]>0 else ""}₹{t["amount"]:.0f}</b></div>' for t in txs]) or '<p style="text-align:center;color:var(--text-3);padding:2rem">No transactions yet</p>'
    return render("Wallet", f'<h2 style="margin-bottom:2rem;font-size:2rem">My Wallet</h2><div class="card" style="text-align:center;padding:3rem"><div style="color:var(--text-3);text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:.5rem">Available Balance</div><div style="font-size:4rem;font-weight:800;color:var(--success);line-height:1">₹{WB(u["id"]):.0f}</div></div><div class="card"><h3 style="margin-bottom:1.5rem">Transaction History</h3>{rows}</div><a href="/dashboard" class="btn btn-outline"><i class="fas fa-arrow-left"></i> Back to Dashboard</a>')

@app.route("/history")
def history():
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    with db() as c: pays = [dict(r) for r in c.execute("SELECT * FROM payments WHERE user_id=? ORDER BY created_at DESC LIMIT 50", (u["id"],)).fetchall()]
    rows = "".join([f'<div style="padding:1.2rem;background:rgba(255,255,255,0.03);border-radius:14px;margin-bottom:.8rem;border:1px solid var(--border)"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:.5rem"><b style="font-size:1.2rem">₹{p["amount"]:.0f}</b><span style="color:{"var(--success)" if p["status"]=="approved" else "var(--warn)"};font-weight:800;text-transform:uppercase;font-size:.8rem;letter-spacing:1px;padding:.2rem .6rem;border-radius:6px;background:rgba(255,255,255,0.05)">{p["status"]}</span></div><div style="font-size:.9rem;color:var(--text-3);display:flex;justify-content:space-between"><span>Plan: {p["plan_days"]} Days</span><span>UTR: <span style="font-family:monospace">{p["utr"]}</span></span></div><div style="font-size:.8rem;color:var(--text-3);margin-top:.3rem">Date: {p["created_at"]}</div></div>' for p in pays]) or '<p style="color:var(--text-3);text-align:center;padding:2rem">No payments yet</p>'
    return render("History", f'<h2 style="margin-bottom:2rem;font-size:2rem">Payment History</h2><div class="card">{rows}</div><a href="/dashboard" class="btn btn-outline"><i class="fas fa-arrow-left"></i> Back to Dashboard</a>')

@app.route("/new-slot", methods=["GET","POST"])
def new_slot():
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    if not IS(u): flash("Active subscription required", "error"); return redirect(url_for("dashboard"))
    s = GS()
    if request.method == "POST":
        if not VCSRF(): abort(403)
        sid = uuid.uuid4().hex[:12]
        res_key = request.form.get("resolution_key", "1080p")
        if res_key not in RESOLUTIONS: res_key = "1080p"
        preset = RESOLUTIONS[res_key]
        with db() as c:
            c.execute("INSERT INTO slots(id,user_id,name,stream_key,bitrate,fps,resolution,resolution_key,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (sid, u["id"], request.form["name"], ENC(request.form["stream_key"]),
                       preset["bitrate"], preset["fps"], preset["size"], res_key,
                       time.strftime("%Y-%m-%d %H:%M")))
        log_activity(u["id"], "slot_create", f"{request.form['name']} ({res_key})", request.remote_addr)
        flash(f"Slot created ({res_key})", "success"); return redirect(url_for("slot_detail", sid=sid))
    
    res_options = ""
    for k, v in RESOLUTIONS.items():
        selected = 'selected' if k == s.get("default_resolution", "1080p") else ''
        res_options += f'<option value="{k}" {selected}>{v["label"]} - {v["bitrate"]}k {v["fps"]}fps</option>'
    
    return render("New Slot", f'''<div class="card" style="max-width:600px;margin:3rem auto">
        <h2 style="text-align:center;margin-bottom:2rem;font-size:1.8rem">Create New Slot</h2>
        <form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}">
        <div class="form-group"><label>Slot Name</label><input name="name" required placeholder="e.g. Gaming Stream"></div>
        <div class="form-group"><label>Stream Resolution</label>
        <select name="resolution_key" required>{res_options}</select>
        <p style="font-size:.8rem;color:var(--text-3);margin-top:.5rem"><i class="fas fa-info-circle"></i> 4K ke liye powerful CPU chahiye. 1080p recommended.</p></div>
        <div class="form-group"><label>YouTube Stream Key</label><input type="password" name="stream_key" required placeholder="xxxx-xxxx-xxxx-xxxx"></div>
        <button class="btn btn-primary btn-block" style="margin-top:1rem">Create Slot</button></form>
        <a href="/dashboard" class="btn btn-outline btn-block" style="margin-top:1rem">Cancel</a></div>''')

@app.route("/slot/<sid>")
def slot_detail(sid):
    s = GS()
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    slot = GSL1(sid, u["id"])
    if not slot: abort(404)
    vids = GSV(sid)
    res_key = slot.get("resolution_key", "1080p") if hasattr(slot, "get") else "1080p"
    
    rows = ""
    for v in vids:
        with db() as c:
            th = c.execute("SELECT * FROM video_thumbs WHERE video_id=?", (v["id"],)).fetchone()
        thumb_url = f"/static/thumbs/{th['thumb_file']}" if th else ""
        dur = f"{int(th['duration']//60)}:{int(th['duration']%60):02d}" if th else ""
        res_txt = th["resolution"] if th else "?"
        is_4k = th and th["resolution"] and "3840" in th["resolution"]
        res_badge = f'<span class="res-badge {"uhd" if is_4k else ""}">{res_txt}</span>' if res_txt != "?" else ""
        rows += f'''<div style="padding:1rem;background:rgba(255,255,255,0.03);border-radius:12px;display:flex;gap:1rem;align-items:center;margin-bottom:.8rem;border:1px solid var(--border);flex-wrap:wrap">
            {f'<img src="{thumb_url}" style="width:100px;height:56px;object-fit:cover;border-radius:8px">' if thumb_url else '<div style="width:100px;height:56px;background:var(--surface-2);border-radius:8px;display:flex;align-items:center;justify-content:center"><i class="fas fa-video"></i></div>'}
            <div style="flex:1;min-width:150px"><div style="font-weight:600">{v["name"]} {res_badge}</div>
            <div style="font-size:.8rem;color:var(--text-3)">{dur} • {res_txt} • {v["size"]//(1024*1024)}MB</div></div>
            <form method="POST" action="/slot/{sid}/delete_video/{v["id"]}" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><button class="btn btn-danger btn-sm"><i class="fas fa-trash"></i></button></form>
        </div>'''
    if not rows: rows = '<p style="text-align:center;color:var(--text-3);padding:2rem">No videos uploaded yet</p>'
    
    res_options = ""
    for k, v in RESOLUTIONS.items():
        selected = 'selected' if k == res_key else ''
        res_options += f'<option value="{k}" {selected}>{v["label"]}</option>'
    
    return render("Manage Slot", f'''<div style="display:flex;justify-content:space-between;margin-bottom:2.5rem;flex-wrap:wrap;gap:1rem;align-items:center">
        <div><h2 style="font-size:2rem">{slot["name"]}</h2>
        <span class="res-badge {"uhd" if res_key == "2160p" else ""}"><i class="fas fa-tv"></i> {res_key} • {slot["bitrate"]}k • {slot["fps"]}fps</span></div>
        <div style="display:flex;gap:.5rem;flex-wrap:wrap">
            <a href="/slot/{sid}/logs" class="btn btn-outline"><i class="fas fa-list"></i> Logs</a>
            <a href="/slot/{sid}/preview" class="btn btn-primary"><i class="fas fa-eye"></i> Preview</a>
            <a href="/dashboard" class="btn btn-outline"><i class="fas fa-arrow-left"></i> Back</a>
        </div></div>
        
        <div class="card"><h3 style="margin-bottom:1.5rem;font-size:1.2rem">Stream Resolution</h3>
        <form method="POST" action="/slot/{sid}/change_resolution">
        <input type="hidden" name="_csrf" value="{CSRF()}">
        <div style="display:flex;gap:1rem;flex-wrap:wrap;align-items:end">
            <div style="flex:1;min-width:200px"><label>Change Resolution</label><select name="resolution_key">{res_options}</select></div>
            <button class="btn btn-warn"><i class="fas fa-sync"></i> Update</button>
        </div>
        <p style="font-size:.8rem;color:var(--text-3);margin-top:.5rem"><i class="fas fa-info-circle"></i> Resolution change karne ke baad stream restart karein.</p>
        </form></div>
        
        <div class="card"><h3 style="margin-bottom:1.5rem;font-size:1.2rem">Upload Videos (Max 20GB each)</h3>
        <form method="POST" action="/slot/{sid}/upload" enctype="multipart/form-data"><input type="hidden" name="_csrf" value="{CSRF()}">
        <label class="upload-area"><i class="fas fa-cloud-upload-alt" style="font-size:3rem;color:var(--accent);margin-bottom:1rem;display:block"></i>
        <div style="font-weight:700;font-size:1.1rem;margin-bottom:.5rem">Click to select videos</div>
        <div style="color:var(--text-3);font-size:.9rem">MP4, MKV, MOV, WEBM - Max {s.get("max_videos_per_slot", 10)} files ({os.environ.get("MAX_UPLOAD_MB", "700")} MB each)</div>
        <div style="color:var(--accent);font-size:.85rem;margin-top:.5rem;font-weight:600">✨ 4K videos supported</div>
        <input type="file" name="videos" accept="video/*" multiple required style="display:none" onchange="this.form.submit()"></label></form></div>
        
        <div class="card"><h3 style="margin-bottom:1.5rem;font-size:1.2rem">Uploaded Videos ({len(vids)})</h3>{rows}</div>''')

@app.route("/slot/<sid>/change_resolution", methods=["POST"])
def change_resolution(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    slot = GSL1(sid, u["id"])
    if not slot: abort(404)
    res_key = request.form.get("resolution_key", "1080p")
    if res_key not in RESOLUTIONS:
        flash("Invalid resolution", "error"); return redirect(url_for("slot_detail", sid=sid))
    preset = RESOLUTIONS[res_key]
    with db() as c:
        c.execute("UPDATE slots SET resolution=?, resolution_key=?, bitrate=?, fps=? WHERE id=?",
                  (preset["size"], res_key, preset["bitrate"], preset["fps"], sid))
    log_activity(u["id"], "resolution_change", f"{sid} -> {res_key}", request.remote_addr)
    flash(f"Resolution changed to {res_key}. Restart stream to apply.", "success")
    return redirect(url_for("slot_detail", sid=sid))

@app.route("/slot/<sid>/upload", methods=["POST"])
def slot_upload(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    slot = GSL1(sid, u["id"])
    if not slot: abort(404)
    files = request.files.getlist("videos")
    s = GS(); mv = int(s.get("max_videos_per_slot", 10))
    with db() as c: ex = c.execute("SELECT COUNT(*) n FROM videos WHERE slot_id=?", (sid,)).fetchone()["n"]
    al = max(0, mv - ex); sv = 0; rej = 0
    for f in files[:al]:
        if not f or not f.filename: continue
        ext = os.path.splitext(f.filename)[1].lower()
        if ext not in VIDEO_EXT: continue
        vid = uuid.uuid4().hex[:12]; fn = f"{vid}{ext}"
        full_path = os.path.join(VIDEOS_DIR, fn)
        f.save(full_path)
        try:
            pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", full_path], capture_output=True, text=True, timeout=60)
            valid = pr.stdout.strip().startswith("video")
        except (OSError, subprocess.SubprocessError): valid = True  # ffprobe missing: cannot check, keep file
        if not valid:
            os.remove(full_path); rej += 1; continue
        with db() as c:
            c.execute("INSERT INTO videos(id,slot_id,name,filename,size,uploaded_at) VALUES(?,?,?,?,?,?)",
                      (vid, sid, f.filename, fn, os.path.getsize(full_path), time.strftime("%Y-%m-%d %H:%M")))
        threading.Thread(target=generate_thumbnail, args=(full_path, vid), daemon=True).start()
        sv += 1
    log_activity(u["id"], "video_upload", f"{sv} files to {slot['name']}", request.remote_addr)
    if sv: flash(f"✅ {sv} video(s) uploaded" + (f", {rej} rejected (not a valid video)" if rej else ""), "success")
    else: flash("No video uploaded: file type not allowed, not a valid video, or slot is full", "error")
    return redirect(url_for("slot_detail", sid=sid))

@app.route("/slot/<sid>/delete_video/<vid>", methods=["POST"])
def delete_video(sid, vid):
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    with db() as c:
        r = c.execute("SELECT filename FROM videos WHERE id=? AND slot_id=?", (vid, sid)).fetchone()
        if r:
            try: os.remove(os.path.join(VIDEOS_DIR, r["filename"]))
            except: pass
            c.execute("DELETE FROM videos WHERE id=?", (vid,))
            c.execute("DELETE FROM video_thumbs WHERE video_id=?", (vid,))
    flash("Video deleted", "success"); return redirect(url_for("slot_detail", sid=sid))

@app.route("/slot/<sid>/start", methods=["POST"])
def slot_start(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    ok, msg = START(sid, session["uid"])
    if ok: log_activity(session["uid"], "stream_start", sid, request.remote_addr)
    flash(msg, "success" if ok else "error"); return redirect(url_for("dashboard"))

@app.route("/slot/<sid>/stop", methods=["POST"])
def slot_stop(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    STOP(sid)
    log_activity(session["uid"], "stream_stop", sid, request.remote_addr)
    flash("Stream stopped", "success"); return redirect(url_for("dashboard"))

@app.route("/slot/<sid>/delete", methods=["POST"])
def delete_slot(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    if not VCSRF(): abort(403)
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    if LIVE(sid): STOP(sid)
    with db() as c:
        vids = c.execute("SELECT filename FROM videos WHERE slot_id=?", (sid,)).fetchall()
        for v in vids:
            try: os.remove(os.path.join(VIDEOS_DIR, v["filename"]))
            except: pass
        c.execute("DELETE FROM videos WHERE slot_id=?", (sid,))
        c.execute("DELETE FROM slots WHERE id=? AND user_id=?", (sid, u["id"]))
        c.execute("DELETE FROM stream_logs WHERE slot_id=?", (sid,))
    shutil.rmtree(os.path.join(HLS_DIR, sid), ignore_errors=True)
    flash("Slot deleted permanently", "success"); return redirect(url_for("dashboard"))

@app.route("/slot/<sid>/logs")
def slot_logs(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    if not u: return redirect(url_for("login"))
    slot = GSL1(sid, u["id"])
    if not slot: abort(404)
    with db() as c:
        logs = [dict(r) for r in c.execute(
            "SELECT * FROM stream_logs WHERE slot_id=? ORDER BY created_at DESC LIMIT 200", (sid,)
        ).fetchall()]
    rows = ""
    for l in logs:
        color = {"info": "var(--accent)", "warning": "var(--warn)", "error": "var(--danger)"}.get(l["level"], "var(--text-3)")
        ts = datetime.datetime.fromtimestamp(l["created_at"]).strftime("%d %b %H:%M:%S")
        rows += f'<div style="padding:.6rem 1rem;background:rgba(0,0,0,.2);border-radius:8px;margin-bottom:.4rem;font-family:monospace;font-size:.85rem;border-left:3px solid {color}"><span style="color:var(--text-3)">[{ts}]</span> <span style="color:{color};font-weight:700">{l["level"].upper()}</span> {l["message"]}</div>'
    if not rows: rows = '<p style="color:var(--text-3);text-align:center;padding:2rem">No logs yet</p>'
    return render("Stream Logs", f'''<div style="display:flex;justify-content:space-between;margin-bottom:2rem;flex-wrap:wrap;gap:1rem"><h2 style="font-size:2rem">📋 Stream Logs — {slot["name"]}</h2><div style="display:flex;gap:.5rem"><a href="/slot/{sid}" class="btn btn-outline"><i class="fas fa-arrow-left"></i> Back</a><a href="/slot/{sid}/logs" class="btn btn-primary"><i class="fas fa-sync"></i> Refresh</a></div></div><div class="card">{rows}</div>''')

@app.route("/slot/<sid>/preview")
def slot_preview(sid):
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    slot = GSL1(sid, u["id"]) if u else None
    if not slot: abort(404)
    return render("Preview", f'''<h2 style="margin-bottom:2rem">📺 Live Preview — {slot["name"]}</h2>
        <div class="card" style="text-align:center">
        <video id="preview" controls autoplay muted style="width:100%;max-width:900px;border-radius:16px;background:#000"></video>
        <p style="color:var(--text-3);font-size:.9rem;margin-top:1rem">Stream start karne ke baad preview dikhega.</p>
        <script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
        <script>
        const video = document.getElementById('preview');
        if(Hls.isSupported()){{
            const hls = new Hls();
            hls.loadSource('/static/hls/{sid}/index.m3u8');
            hls.attachMedia(video);
        }} else if(video.canPlayType('application/vnd.apple.mpegurl')){{
            video.src = '/static/hls/{sid}/index.m3u8';
        }}
        </script>
        </div>''')

@app.route("/api/slot/<sid>/health")
def slot_health(sid):
    if not session.get("uid"): return jsonify(ok=False), 401
    u = RU(session["uid"])
    if not u: return jsonify(ok=False), 401
    slot = GSL1(sid, u["id"])
    if not slot: return jsonify(ok=False), 404
    with STR_L:
        st = STR.get(sid, {})
    uptime = 0
    if st.get("running") and st.get("started"):
        uptime = time.time() - st["started"]
    with db() as c:
        recent = c.execute(
            "SELECT COUNT(*) n FROM stream_logs WHERE slot_id=? AND level='error' AND created_at>?",
            (sid, time.time() - 3600)
        ).fetchone()["n"]
    return jsonify(ok=True, live=LIVE(sid), uptime=int(uptime),
                   restarts=st.get("restarts", 0), errors_1h=recent,
                   bitrate=slot["bitrate"], fps=slot["fps"],
                   resolution=slot.get("resolution_key", "1080p") if hasattr(slot, "get") else "1080p")

@app.route("/support", methods=["GET","POST"])
def support():
    if not session.get("uid"): return redirect(url_for("login"))
    u = RU(session["uid"])
    if request.method == "POST":
        if not VCSRF(): abort(403)
        msg = request.form.get("message","").strip()
        if msg and u:
            with db() as c: c.execute("INSERT INTO support(id,user_id,email,message,created_at) VALUES(?,?,?,?,?)",
                (uuid.uuid4().hex[:12], u["id"], u["email"], msg, time.strftime("%Y-%m-%d %H:%M")))
            flash("Message sent to support", "success"); return redirect(url_for("dashboard"))
    return render("Support", f'<div class="card" style="max-width:600px;margin:3rem auto"><h2 style="margin-bottom:1.5rem;font-size:1.8rem">Contact Support</h2><p style="color:var(--text-3);margin-bottom:2rem">Need help? Send us a message.</p><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}"><div class="form-group"><label>Your Message</label><textarea name="message" rows="6" required placeholder="Describe your issue..."></textarea></div><button class="btn btn-primary btn-block">Send Message</button></form><a href="/dashboard" class="btn btn-outline btn-block" style="margin-top:1rem">Back</a></div>')

# ═══════════════════════════════════════════════════════════════════
#  REST API v1
# ═══════════════════════════════════════════════════════════════════

@app.route("/api/v1/me")
def api_me():
    if not session.get("uid"): return jsonify(error="unauthorized"), 401
    u = RU(session["uid"])
    if not u: return jsonify(error="not_found"), 404
    return jsonify(id=u["id"], email=u["email"], name=u["name"],
                   active=IS(u), wallet=WB(u["id"]),
                   referral_code=u.get("referral_code"),
                   sub_expires=u.get("sub_expires", 0))

@app.route("/api/v1/slots")
def api_slots():
    if not session.get("uid"): return jsonify(error="unauthorized"), 401
    u = RU(session["uid"])
    if not u: return jsonify(error="not_found"), 404
    return jsonify(slots=[{**s, "live": LIVE(s["id"]), "videos": GSV(s["id"])} for s in GSL(u["id"])])

# ═══════════════════════════════════════════════════════════════════
#  ADMIN PANEL
# ═══════════════════════════════════════════════════════════════════

def RA():
    if not session.get("uid"): return False
    s = GS()
    if session.get("email","").lower() == s["admin_email"].lower(): return True
    u = RU(session["uid"])
    return bool(u and u.get("is_admin"))

@app.route("/admin")
def admin_panel():
    if not RA(): abort(403)
    with db() as c:
        pays = [dict(r) for r in c.execute("SELECT p.*,u.email FROM payments p JOIN users u ON p.user_id=u.id WHERE p.status='pending' ORDER BY p.created_at DESC").fetchall()]
        msgs = [dict(r) for r in c.execute("SELECT * FROM support WHERE status='open' ORDER BY created_at DESC").fetchall()]
        users = [dict(r) for r in c.execute("SELECT * FROM users ORDER BY created_at DESC LIMIT 200").fetchall()]
        tu = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        tr = c.execute("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE status='approved'").fetchone()["s"]
        live_count = sum(1 for s in GSL_all() if LIVE(s["id"]))
        active_streams = c.execute("SELECT COUNT(*) n FROM slots").fetchone()["n"]
        total_uptime = c.execute("SELECT COALESCE(SUM(total_uptime),0) s FROM slots").fetchone()["s"]
        errors_24h = c.execute("SELECT COUNT(*) n FROM stream_logs WHERE level='error' AND created_at>?", (time.time()-86400,)).fetchone()["n"]
        ta = c.execute("SELECT COUNT(*) n FROM users WHERE is_admin=1").fetchone()["n"]

    ph = "".join([f'<div style="padding:1.2rem;background:rgba(255,255,255,0.03);border-radius:14px;margin-bottom:1rem;border:1px solid var(--border)"><div style="font-weight:700;font-size:1.1rem">{p["email"]}</div><div style="font-size:.9rem;color:var(--text-3);margin-top:.3rem">Plan: {p["plan_days"]} Days | UTR: <b style="color:var(--warn);font-family:monospace">{p["utr"]}</b></div><div style="font-size:.8rem;color:var(--danger);margin-top:.3rem;font-weight:600"><i class="fas fa-exclamation-triangle"></i> Verify UTR first</div><div style="margin-top:.8rem;font-size:1.1rem">Amount: <b>₹{p["amount"]:.0f}</b></div><div style="display:flex;gap:.8rem;margin-top:1rem"><form method="POST" action="/admin/approve/{p["id"]}" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><button class="btn btn-success btn-sm" style="flex:1"><i class="fas fa-check"></i> Approve</button></form><form method="POST" action="/admin/reject/{p["id"]}" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><button class="btn btn-danger btn-sm" style="flex:1"><i class="fas fa-times"></i> Reject</button></form></div></div>' for p in pays]) or '<p style="color:var(--text-3)">No pending payments</p>'

    uh = ""
    for u in users:
        is_adm = u["is_admin"]
        crown = '<span style="color:var(--warn)" title="Admin"><i class="fas fa-crown"></i></span>' if is_adm else ""
        if is_adm:
            btn = f'''<form method="POST" action="/admin/make_user" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="user_id" value="{u['id']}"><input type="hidden" name="action" value="demote"><button class="btn btn-danger btn-sm" style="padding:.4rem .8rem;font-size:.75rem">Remove Admin</button></form>'''
        else:
            btn = f'''<form method="POST" action="/admin/make_user" style="margin:0" onsubmit="return confirm('Make {u['email']} an admin?')"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="user_id" value="{u['id']}"><input type="hidden" name="action" value="promote"><button class="btn btn-warn btn-sm" style="padding:.4rem .8rem;font-size:.75rem"><i class="fas fa-crown"></i> Make Admin</button></form>'''
        uh += f'''<div style="padding:1rem;background:rgba(255,255,255,0.03);border-radius:12px;margin-bottom:.8rem;border:1px solid var(--border);display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap"><div style="flex:1;min-width:180px"><b style="font-size:.95rem">{u["email"]}</b> {crown}<div style="font-size:.8rem;color:var(--text-3);margin-top:.2rem">{u["created_at"]}</div></div><div style="display:flex;gap:.5rem;align-items:center"><span style="color:{"var(--success)" if IS(u) else "var(--danger)"};font-weight:700;font-size:.8rem;text-transform:uppercase">{"Active" if IS(u) else "Expired"}</span>{btn}</div></div>'''

    mh = "".join([f'<div style="padding:1.2rem;background:rgba(255,255,255,0.03);border-radius:14px;margin-bottom:1rem;border:1px solid var(--border)"><b>{m["email"]}</b><div style="margin-top:.5rem;font-size:.95rem;color:var(--text-3)">{m["message"]}</div></div>' for m in msgs]) or '<p style="color:var(--text-3)">No messages</p>'

    tabs = '<div class="tab-bar"><a href="/admin" class="active">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'

    body = f'''<h2 style="margin-bottom:2rem;font-size:2rem">Admin Dashboard</h2>{tabs}
    <div class="grid grid-4" style="margin-bottom:2rem">
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px">Users</div><div style="font-size:2.2rem;font-weight:800;color:var(--accent)">{tu}</div></div>
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px">Admins</div><div style="font-size:2.2rem;font-weight:800;color:var(--warn)">{ta}</div></div>
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px">Revenue</div><div style="font-size:2.2rem;font-weight:800;color:var(--success)">₹{tr:.0f}</div></div>
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3);text-transform:uppercase;letter-spacing:1px">Pending</div><div style="font-size:2.2rem;font-weight:800;color:var(--danger)">{len(pays)}</div></div>
    </div>
    <div class="grid grid-4" style="margin-bottom:2rem">
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3)">Live Streams</div><div style="font-size:2rem;font-weight:800;color:var(--success)">{live_count}/{active_streams}</div></div>
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3)">Total Uptime</div><div style="font-size:2rem;font-weight:800;color:var(--accent)">{total_uptime/3600:.0f}h</div></div>
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3)">Errors (24h)</div><div style="font-size:2rem;font-weight:800;color:var(--danger)">{errors_24h}</div></div>
        <div class="card" style="text-align:center;padding:1.5rem"><div style="font-size:.8rem;color:var(--text-3)">Messages</div><div style="font-size:2rem;font-weight:800;color:var(--warn)">{len(msgs)}</div></div>
    </div>
    <div class="grid grid-2"><div class="card"><h3 style="margin-bottom:1.5rem">Pending Payments</h3>{ph}</div><div class="card"><h3 style="margin-bottom:1.5rem">Users — Admin Manage</h3>{uh}</div></div>
    <div class="card" style="margin-top:1.5rem"><h3 style="margin-bottom:1.5rem">Support Messages</h3>{mh}</div>'''
    return render("Admin", body)

@app.route("/admin/make_user", methods=["POST"])
def admin_make_user():
    if not RA(): abort(403)
    if not VCSRF(): abort(403)
    s = GS()
    uid = request.form.get("user_id", "").strip()
    action = request.form.get("action", "").strip()
    if not uid or action not in ("promote", "demote"):
        flash("Invalid request", "error"); return redirect(url_for("admin_panel"))
    target = GU(uid)
    if not target:
        flash("User not found", "error"); return redirect(url_for("admin_panel"))
    if target["email"].lower() == s["admin_email"].lower():
        flash("Cannot modify main admin", "error"); return redirect(url_for("admin_panel"))
    if action == "promote":
        with db() as c: c.execute("UPDATE users SET is_admin=1 WHERE id=?", (uid,))
        NT(uid, "👑 Admin Access Granted", "You are now an admin. Login to access /admin")
        log_activity(uid, "promote_admin", target["email"], request.remote_addr)
        flash(f"✅ {target['email']} is now an admin!", "success")
    else:
        with db() as c: c.execute("UPDATE users SET is_admin=0 WHERE id=?", (uid,))
        log_activity(uid, "demote_admin", target["email"], request.remote_addr)
        flash(f"⚠️ {target['email']} removed from admin", "warn")
    return redirect(url_for("admin_panel"))

@app.route("/admin/approve/<pid>", methods=["POST"])
def ap(pid):
    try:
        if not RA(): abort(403)
        if not VCSRF(): flash("Session expired", "error"); return redirect(url_for("admin_panel"))
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            p = c.execute("SELECT * FROM payments WHERE id=? AND status='pending'", (pid,)).fetchone()
            if not p:
                flash("Payment not found or already processed.", "warn")
                return redirect(url_for("admin_panel"))
            u = c.execute("SELECT sub_expires FROM users WHERE id=?", (p["user_id"],)).fetchone()
            current_time = time.time()
            existing_exp = float(u["sub_expires"]) if u and u["sub_expires"] else 0
            new_exp = max(current_time, existing_exp) + (p["plan_days"] * 86400)
            c.execute("UPDATE users SET sub_expires=? WHERE id=?", (new_exp, p["user_id"]))
            c.execute("UPDATE payments SET status='approved' WHERE id=?", (pid,))
            us = GU(p["user_id"])
            if us:
                NT(us["id"], "✅ Payment Approved", f"Your payment of ₹{p['amount']:.0f} was approved.")
                queue_email(us["email"], "✅ Payment Approved",
                            f"<h2>Payment Approved</h2><p>₹{p['amount']:.0f} approved. Plan: {p['plan_days']} days.</p>")
            flash("✅ Payment approved successfully!", "success")
    except Exception as e:
        log.error(f"Approve Error: {e}")
        flash(f"Error: {str(e)}", "error")
    return redirect(url_for("admin_panel"))

@app.route("/admin/reject/<pid>", methods=["POST"])
def rj(pid):
    if not RA(): abort(403)
    if not VCSRF(): abort(403)
    with db() as c:
        p = c.execute("SELECT * FROM payments WHERE id=? AND status='pending'", (pid,)).fetchone()
        if p:
            if p["coupon_code"]:
                cp = GCP(p["coupon_code"])
                if cp: release_coupon(cp["id"], pid)
            c.execute("UPDATE payments SET status='rejected' WHERE id=?", (pid,))
            us = GU(p["user_id"])
            if us:
                queue_email(us["email"], "❌ Payment Rejected",
                            f"<p>Your payment of ₹{p['amount']:.0f} was rejected. Contact support.</p>")
            flash("Payment rejected", "warn")
    return redirect(url_for("admin_panel"))

@app.route("/admin/settings", methods=["GET","POST"])
def aset():
    if not RA(): abort(403)
    if request.method == "POST":
        if not VCSRF(): abort(403)
        for k in ["admin_email","free_email","sender_email","sender_app_password","special_password","referral_reward","smtp_host","smtp_port","email_notifications","auto_restart_hours","max_login_attempts","default_resolution","max_videos_per_slot"]:
            if k in request.form: SS(k, request.form[k])
        flash("Settings saved successfully", "success"); return redirect(url_for("aset"))
    s = GS()
    res_opts = "".join([f'<option value="{k}" {"selected" if s.get("default_resolution","1080p")==k else ""}>{v["label"]}</option>' for k, v in RESOLUTIONS.items()])
    tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings" class="active">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'
    body = f'''<h2 style="margin-bottom:2rem;font-size:2rem">System Settings</h2>{tabs}
    <form method="POST" class="card"><input type="hidden" name="_csrf" value="{CSRF()}">
    <div class="admin-section"><h4>Email Configuration</h4>
    <div class="grid grid-2">
        <div class="form-group"><label>Admin Email</label><input type="email" name="admin_email" value="{s["admin_email"]}"></div>
        <div class="form-group"><label>Free Email</label><input type="email" name="free_email" value="{s["free_email"]}"></div>
        <div class="form-group"><label>Sender</label><input type="email" name="sender_email" value="{s["sender_email"]}"></div>
        <div class="form-group"><label>App Password</label><input type="password" name="sender_app_password" value="{s["sender_app_password"]}"></div>
        <div class="form-group"><label>SMTP Host</label><input name="smtp_host" value="{s["smtp_host"]}"></div>
        <div class="form-group"><label>SMTP Port</label><input name="smtp_port" value="{s["smtp_port"]}"></div>
        <div class="form-group"><label>Email Notifications (1/0)</label><input name="email_notifications" value="{s["email_notifications"]}"></div>
        <div class="form-group"><label>Special Password</label><input name="special_password" value="{s["special_password"]}"></div>
        <div class="form-group"><label>Referral Reward (₹)</label><input type="number" name="referral_reward" value="{s.get("referral_reward","50")}"></div>
        <div class="form-group"><label>Auto-Restart Hours (0=off)</label><input type="number" name="auto_restart_hours" value="{s.get("auto_restart_hours","0")}"></div>
        <div class="form-group"><label>Max Login Attempts</label><input type="number" name="max_login_attempts" value="{s.get("max_login_attempts","5")}"></div>
    </div></div>
    <div class="admin-section"><h4>4K Streaming</h4>
    <div class="grid grid-2">
        <div class="form-group"><label>Default Resolution</label><select name="default_resolution">{res_opts}</select></div>
        <div class="form-group"><label>Max Videos per Slot</label><input type="number" name="max_videos_per_slot" value="{s.get("max_videos_per_slot","10")}"></div>
    </div></div>
    <button class="btn btn-primary btn-block" style="padding:1.2rem;font-size:1.1rem">Save Settings</button></form>'''
    return render("Settings", body)

@app.route("/admin/customize", methods=["GET","POST"])
def acust():
    try:
        if not RA(): abort(403)
        if request.method == "POST":
            if not VCSRF(): abort(403)
            if request.form.get("_reset") == "1":
                for k in EDIT:
                    if k in DEFAULT_SETTINGS: SS(k, DEFAULT_SETTINGS[k])
                flash("UI reset to defaults", "success"); return redirect(url_for("acust"))
            # Save all UI settings from form
            ui_keys = ["site_name","site_logo_letter","site_tagline","color_primary","color_secondary","color_bg","color_surface","color_text","color_muted","color_success","color_danger","color_warning","color_border","color_navbar","gradient_angle","border_radius","font_family","font_size_base","container_width","card_padding","landing_title","landing_subtitle","landing_btn_text","landing_btn2_text","footer_text","youtube_url","telegram_url","whatsapp_url","instagram_url","upi_id","upi_name","announcement","max_videos","stream_bitrate","auto_restart_hours","max_login_attempts","custom_css","custom_head_html","custom_body_js"]
            for k in ui_keys:
                if k in request.form: SS(k, request.form[k])
            flash("UI customized successfully", "success"); return redirect(url_for("acust"))
        s = GS()
        groups = {
            "🎨 Branding": [("site_name","text"),("site_logo_letter","text"),("site_tagline","text")],
            "🌈 Colors": [("color_primary","color"),("color_secondary","color"),("color_bg","color"),("color_surface","color"),("color_text","color"),("color_muted","color"),("color_success","color"),("color_danger","color"),("color_warning","color"),("color_border","color"),("color_navbar","color"),("gradient_angle","number")],
            "📐 Layout": [("border_radius","number"),("font_family","select"),("font_size_base","number"),("container_width","number"),("card_padding","number")],
            "🏠 Landing": [("landing_title","text"),("landing_subtitle","textarea"),("landing_btn_text","text"),("landing_btn2_text","text")],
            "🔗 Footer & Social": [("footer_text","text"),("youtube_url","url"),("telegram_url","url"),("whatsapp_url","url"),("instagram_url","url")],
            "📢 Announcement": [("announcement","textarea")],
            "💰 Payment": [("upi_id","text"),("upi_name","text")],
            "⚙️ System": [("max_videos","number"),("stream_bitrate","number"),("auto_restart_hours","number"),("max_login_attempts","number")],
        }
        sec = ""
        for gn, fields in groups.items():
            it = ""
            for k, t in fields:
                cur = s.get(k, DEFAULT_SETTINGS.get(k, ""))
                l = EDIT.get(k, (k, t))[0]
                if t == "color":
                    it += f'<div class="form-group"><label>{l}</label><div style="display:flex;gap:.5rem"><input type="color" name="{k}" value="{cur}" style="width:60px;height:50px;padding:.2rem"><input type="text" value="{cur}" readonly style="flex:1;font-family:monospace;font-size:.9rem;text-align:center"></div></div>'
                elif t == "textarea":
                    it += f'<div class="form-group"><label>{l}</label><textarea name="{k}" rows="3">{cur}</textarea></div>'
                elif t == "select":
                    if k == "font_family":
                        opts = ["Outfit","Inter","Poppins","Roboto","Arial"]
                    else:
                        opts = ["glass","solid","minimal"]
                    o = "".join([f'<option value="{x}" {"selected" if cur==x else ""}>{x}</option>' for x in opts])
                    it += f'<div class="form-group"><label>{l}</label><select name="{k}">{o}</select></div>'
                elif t == "number":
                    it += f'<div class="form-group"><label>{l}</label><input type="number" name="{k}" value="{cur}"></div>'
                elif t in ("url","email"):
                    it += f'<div class="form-group"><label>{l}</label><input type="{t}" name="{k}" value="{cur}"></div>'
                else:
                    it += f'<div class="form-group"><label>{l}</label><input name="{k}" value="{cur}"></div>'
            sec += f'<div class="card"><h3 style="margin-bottom:1.5rem;color:var(--accent);font-size:1.2rem;border-bottom:1px solid var(--border);padding-bottom:.5rem">{gn}</h3><div class="grid grid-2">{it}</div></div>'
        
        # Custom CSS section
        sec += f'''<div class="card"><h3 style="margin-bottom:1.5rem;color:var(--accent);font-size:1.2rem;border-bottom:1px solid var(--border);padding-bottom:.5rem">💻 Custom CSS</h3>
        <div class="form-group"><label>Inject Custom CSS (advanced)</label><textarea name="custom_css" rows="10" style="font-family:monospace;font-size:.85rem" placeholder=".card {{ background: red; }}">{s.get("custom_css","")}</textarea></div></div>'''
        
        tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize" class="active">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'
        body = f'<h2 style="margin-bottom:2rem;font-size:2rem">Customize UI</h2>{tabs}<div class="alert alert-success"><i class="fas fa-magic"></i> Change colors, fonts, layout, and text instantly. Changes apply live.</div><div style="display:flex;gap:1rem;margin-bottom:2rem"><a href="/" target="_blank" class="btn btn-primary"><i class="fas fa-eye"></i> Preview Site</a><form method="POST" style="margin:0" onsubmit="return confirm(\'Reset all UI to defaults?\')"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="_reset" value="1"><button class="btn btn-danger"><i class="fas fa-undo"></i> Reset Defaults</button></form></div><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}">{sec}<button class="btn btn-primary btn-block" style="padding:1.2rem;font-size:1.1rem;position:sticky;bottom:20px;box-shadow:0 10px 30px var(--glow)">💾 Save All Changes</button></form>'
        return render("Customize UI", body)
    except Exception as e:
        log.error(f"Customize Error: {e}")
        flash(f"Error: {str(e)}", "error")
        return redirect(url_for("admin_panel"))

@app.route("/admin/account", methods=["GET","POST"])
def aacc():
    if not RA(): abort(403)
    s = GS(); me = GUE(s["admin_email"])
    if request.method == "POST":
        if not VCSRF(): abort(403)
        a = request.form.get("action")
        if a == "change_email":
            ne = request.form.get("new_email","").strip().lower()
            if not ne or "@" not in ne: flash("Invalid email address", "error")
            elif GUE(ne): flash("Email already in use", "error")
            else:
                with db() as c: c.execute("UPDATE users SET email=? WHERE id=?", (ne, me["id"]))
                SS("admin_email", ne); session["email"] = ne
                flash(f"Admin email updated to {ne}", "success")
        elif a == "change_password":
            np = request.form.get("new_password","").strip()
            if len(np) < 6: flash("Password must be 6+ characters", "error")
            else:
                with db() as c: c.execute("UPDATE users SET pass_hash=? WHERE id=?", (generate_password_hash(np, method='pbkdf2:sha256:600000'), me["id"]))
                flash("Admin password updated", "success")
        elif a == "add_subadmin":
            se = request.form.get("sub_email","").strip().lower(); sp = request.form.get("sub_password","").strip()
            if not se or len(sp) < 6: flash("Invalid details", "error")
            elif GUE(se):
                u = GUE(se)
                with db() as c: c.execute("UPDATE users SET is_admin=1 WHERE id=?", (u["id"],))
                flash(f"{se} promoted to admin", "success")
            else:
                uid = uuid.uuid4().hex[:12]
                with db() as c: c.execute("INSERT INTO users(id,email,name,pass_hash,is_admin,created_at,referral_code) VALUES(?,?,?,?,?,?,?)", (uid, se, se.split("@")[0], generate_password_hash(sp, method='pbkdf2:sha256:600000'), 1, time.strftime("%Y-%m-%d %H:%M"), "REF"+uid[:6].upper()))
                flash(f"Sub-admin {se} created", "success")
        elif a == "remove_admin":
            t = request.form.get("target_email","").strip().lower()
            if t == s["admin_email"].lower(): flash("Cannot remove main admin", "error")
            else:
                u = GUE(t)
                if u and u["is_admin"]:
                    with db() as c: c.execute("UPDATE users SET is_admin=0 WHERE id=?", (u["id"],))
                    flash(f"{t} removed from admin", "success")
        return redirect(url_for("aacc"))
    with db() as c: admins = [dict(r) for r in c.execute("SELECT * FROM users WHERE is_admin=1").fetchall()]
    ah = ""
    for ad in admins:
        im = ad["email"].lower() == s["admin_email"].lower()
        bd = '<span style="color:var(--warn);font-size:.8rem;margin-left:.5rem"><i class="fas fa-star"></i> Main</span>' if im else ""
        dm = "" if im else f'<form method="POST" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="remove_admin"><input type="hidden" name="target_email" value="{ad["email"]}"><button class="btn btn-danger btn-sm">Remove</button></form>'
        ah += f'<div style="padding:1.2rem;background:rgba(255,255,255,0.03);border-radius:14px;margin-bottom:.8rem;display:flex;justify-content:space-between;align-items:center;border:1px solid var(--border)"><div><b style="font-size:1.05rem">{ad["email"]}</b>{bd}</div>{dm}</div>'
    tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account" class="active">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'
    tfa_btn = '<a href="/admin/2fa/setup" class="btn btn-warn">🔐 Enable 2FA</a>' if not s.get("admin_2fa_secret") else '<span style="color:var(--success);font-weight:700">✅ 2FA Enabled</span>'
    body = f'''<h2 style="margin-bottom:2rem;font-size:2rem">Admin Account</h2>{tabs}
    <div class="card"><h3 style="margin-bottom:1.5rem">Change Email</h3><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="change_email"><div style="display:flex;gap:1rem;flex-wrap:wrap"><input type="email" name="new_email" required style="flex:1" placeholder="new@email.com"><button class="btn btn-primary">Update Email</button></div></form></div>
    <div class="card"><h3 style="margin-bottom:1.5rem">Change Password</h3><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="change_password"><div style="display:flex;gap:1rem"><input name="new_password" required minlength="6" style="flex:1" placeholder="New Password (min 6 chars)"><button class="btn btn-warn">Change Password</button></div></form></div>
    <div class="card"><h3 style="margin-bottom:1.5rem">2FA (Two-Factor Authentication)</h3><p style="color:var(--text-3);margin-bottom:1rem">Google Authenticator se extra security add karein.</p>{tfa_btn}</div>
    <div class="card"><h3 style="margin-bottom:1.5rem">Add Sub-Admin</h3><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="add_subadmin"><div class="grid grid-2"><div class="form-group"><label>Email</label><input type="email" name="sub_email" required></div><div class="form-group"><label>Password</label><input name="sub_password" required minlength="6"></div></div><button class="btn btn-warn">Add Sub-Admin</button></form></div>
    <div class="card"><h3 style="margin-bottom:1.5rem">All Admins</h3>{ah}</div>'''
    return render("Account", body)

@app.route("/admin/2fa/setup")
def setup_2fa():
    if not RA(): abort(403)
    if not HAS_PYOTP:
        flash("pyotp install karein: pip install pyotp", "error")
        return redirect(url_for("aacc"))
    s = GS()
    if s.get("admin_2fa_secret"):
        flash("2FA already enabled", "warn")
        return redirect(url_for("admin_panel"))
    secret = pyotp.random_base32()
    SS("admin_2fa_secret", secret)
    totp = pyotp.TOTP(secret)
    uri = totp.provisioning_uri(name=s["admin_email"], issuer_name=s["site_name"])
    return render("2FA Setup", f'''
        <div class="card" style="max-width:500px;margin:3rem auto;text-align:center">
        <h2>🔐 Setup 2FA</h2>
        <p style="margin:1rem 0">Google Authenticator mein scan karein:</p>
        <div style="background:#fff;padding:1rem;border-radius:12px;display:inline-block">
            <img src="https://api.qrserver.com/v1/create-qr-code/?size=200x200&data={uri}" style="width:200px">
        </div>
        <p style="margin:1rem 0;font-family:monospace;font-size:1.2rem;background:rgba(0,0,0,.2);padding:1rem;border-radius:8px">{secret}</p>
        <p style="color:var(--text-3);font-size:.9rem">Secret save karein! Ab login pe code maanga jayega.</p>
        <a href="/admin" class="btn btn-primary">Done</a>
        </div>
    ''')

@app.route("/admin/backup")
def backup():
    if not RA(): abort(403)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.write(DB_FILE, "sn_stream.db")
        for root, _, files in os.walk(THUMBS_DIR):
            for f in files:
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, DATA_DIR))
    buf.seek(0)
    log_activity(session.get("uid",""), "backup", "", request.remote_addr)
    return send_file(buf, mimetype="application/zip",
                     as_attachment=True,
                     download_name=f"sn_backup_{int(time.time())}.zip")

@app.route("/admin/activity")
def aactivity():
    if not RA(): abort(403)
    with db() as c:
        logs = [dict(r) for r in c.execute(
            "SELECT a.*, u.email FROM activity_log a LEFT JOIN users u ON a.user_id=u.id ORDER BY a.created_at DESC LIMIT 500"
        ).fetchall()]
    rows = "".join([
        f'<div style="padding:.8rem 1rem;background:rgba(255,255,255,.03);border-radius:10px;margin-bottom:.5rem;display:flex;justify-content:space-between;border:1px solid var(--border);flex-wrap:wrap;gap:.5rem"><div><b>{l["email"] or l["user_id"]}</b> — <span style="color:var(--accent)">{l["action"]}</span> {l["detail"] or ""}</div><div style="font-size:.8rem;color:var(--text-3)">{datetime.datetime.fromtimestamp(l["created_at"]).strftime("%d %b %H:%M")} | {l["ip"] or ""}</div></div>'
        for l in logs
    ]) or '<p style="color:var(--text-3);text-align:center;padding:2rem">No activity</p>'
    tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity" class="active">Activity</a><a href="/admin/backup">Backup</a></div>'
    return render("Activity", f'<h2 style="margin-bottom:2rem;font-size:2rem">📊 User Activity</h2>{tabs}<div class="card">{rows}</div>')

@app.route("/admin/plans", methods=["GET","POST"])
def aplans():
    if not RA(): abort(403)
    if request.method == "POST":
        if not VCSRF(): abort(403)
        a = request.form.get("action")
        if a == "add":
            with db() as c: c.execute("INSERT INTO plans(id,days,price,tag,sort_order) VALUES(?,?,?,?,?)", (uuid.uuid4().hex[:12], int(request.form["days"]), float(request.form["price"]), request.form.get("tag",""), int(time.time())))
            flash("Plan added", "success")
        elif a == "delete":
            with db() as c: c.execute("DELETE FROM plans WHERE id=?", (request.form["pid"],))
            flash("Plan deleted", "success")
        elif a == "update":
            with db() as c: c.execute("UPDATE plans SET days=?,price=?,tag=? WHERE id=?", (int(request.form["days"]), float(request.form["price"]), request.form.get("tag",""), request.form["pid"]))
            flash("Plan updated", "success")
        return redirect(url_for("aplans"))
    plans = GP()
    rows = "".join([f'<form method="POST" style="display:grid;grid-template-columns:1fr 1fr 1fr auto;gap:.8rem;margin-bottom:.8rem;align-items:center;background:rgba(255,255,255,0.03);padding:.8rem;border-radius:12px;border:1px solid var(--border)"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="update"><input type="hidden" name="pid" value="{p["id"]}"><input name="days" type="number" value="{p["days"]}" required style="padding:.6rem"><input name="price" type="number" step="0.01" value="{p["price"]}" required style="padding:.6rem"><input name="tag" value="{p["tag"]}" style="padding:.6rem"><button class="btn btn-success btn-sm">Save</button></form><form method="POST" style="margin:0 0 .8rem 0"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="delete"><input type="hidden" name="pid" value="{p["id"]}"><button class="btn btn-danger btn-sm" style="width:100%">Delete Plan</button></form>' for p in plans])
    tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans" class="active">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'
    body = f'<h2 style="margin-bottom:2rem;font-size:2rem">Manage Plans</h2>{tabs}<div class="card"><h3 style="margin-bottom:1.5rem">Create New Plan</h3><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="add"><div class="grid grid-3"><div class="form-group"><label>Days</label><input name="days" type="number" required></div><div class="form-group"><label>Price (₹)</label><input name="price" type="number" step="0.01" required></div><div class="form-group"><label>Tag (Optional)</label><input name="tag" placeholder="e.g. Popular"></div></div><button class="btn btn-primary">Create Plan</button></form></div><div class="card"><h3 style="margin-bottom:1.5rem">Existing Plans</h3>{rows}</div>'
    return render("Plans", body)

@app.route("/admin/coupons", methods=["GET","POST"])
def acoupons():
    try:
        if not RA(): abort(403)
        if request.method == "POST":
            if not VCSRF(): abort(403)
            a = request.form.get("action")
            if a == "add":
                code = request.form.get("code","").strip().upper()
                if not code: flash("Code required", "error"); return redirect(url_for("acoupons"))
                if GCP(code): flash("Coupon already exists", "error"); return redirect(url_for("acoupons"))
                es = request.form.get("expires_at","").strip(); et = 0
                if es:
                    try: et = datetime.datetime.strptime(es, "%Y-%m-%d").timestamp()
                    except: pass
                with db() as c: c.execute("INSERT INTO coupons(id,code,type,value,max_discount,min_order,usage_limit,per_user_limit,used_count,expires_at,active,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (uuid.uuid4().hex[:12], code, request.form.get("type","fixed"), float(request.form.get("value",0)), float(request.form.get("max_discount",0) or 0), float(request.form.get("min_order",499) or 499), int(request.form.get("usage_limit",0) or 0), int(request.form.get("per_user_limit",1) or 1), 0, et, 1, time.strftime("%Y-%m-%d %H:%M")))
                flash(f"Coupon {code} created", "success")
            elif a == "delete":
                with db() as c: c.execute("DELETE FROM coupons WHERE id=?", (request.form["cid"],))
                flash("Coupon deleted", "success")
            elif a == "toggle":
                with db() as c: c.execute("UPDATE coupons SET active=1-active WHERE id=?", (request.form["cid"],))
                flash("Coupon status updated", "success")
            return redirect(url_for("acoupons"))
        cs = LC()
        cards = ""
        for cp in cs:
            exp = datetime.datetime.fromtimestamp(cp["expires_at"]).strftime("%d %b %Y") if cp["expires_at"] else "Never"
            v = f'{cp["value"]}%' if cp["type"] == "percent" else f'₹{cp["value"]:.0f}'
            cards += f'<div class="coupon-card"><div><div class="coupon-code">{cp["code"]}</div><div style="font-size:.9rem;color:var(--text-3);margin-top:.5rem;font-weight:500">{v} OFF | Min: ₹{cp["min_order"]:.0f} | Used: {cp["used_count"]}/{cp["usage_limit"] or "∞"} | Exp: {exp}</div></div><div style="display:flex;gap:.5rem"><form method="POST" style="margin:0"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="toggle"><input type="hidden" name="cid" value="{cp["id"]}"><button class="btn btn-warn btn-sm">{"Disable" if cp["active"] else "Enable"}</button></form><form method="POST" style="margin:0" onsubmit="return confirm(\'Delete coupon?\')"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="delete"><input type="hidden" name="cid" value="{cp["id"]}"><button class="btn btn-danger btn-sm"><i class="fas fa-trash"></i></button></form></div></div>'
        if not cards: cards = '<p style="color:var(--text-3);text-align:center;padding:1rem">No coupons created yet</p>'
        tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons" class="active">Coupons</a><a href="/admin/analytics">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'
        body = f'<h2 style="margin-bottom:2rem;font-size:2rem">Manage Coupons</h2>{tabs}<div class="card"><h3 style="margin-bottom:1.5rem">Create Coupon</h3><form method="POST"><input type="hidden" name="_csrf" value="{CSRF()}"><input type="hidden" name="action" value="add"><div class="grid grid-2"><div class="form-group"><label>Coupon Code</label><input name="code" required style="text-transform:uppercase" placeholder="SAVE10"></div><div class="form-group"><label>Discount Type</label><select name="type"><option value="fixed">Fixed ₹</option><option value="percent">Percentage %</option></select></div><div class="form-group"><label>Discount Value</label><input name="value" type="number" step="0.01" required placeholder="10"></div><div class="form-group"><label>Min Order Amount (₹)</label><input name="min_order" type="number" value="499"></div><div class="form-group"><label>Usage Limit (0 = ∞)</label><input name="usage_limit" type="number" value="0"></div><div class="form-group"><label>Expiry Date</label><input name="expires_at" type="date"></div></div><button class="btn btn-primary btn-block" style="margin-top:1rem">Create Coupon</button></form></div><div class="card"><h3 style="margin-bottom:1.5rem">Active Coupons</h3>{cards}</div>'
        return render("Coupons", body)
    except Exception as e:
        log.error(f"Coupons Error: {e}")
        flash(f"Error: {str(e)}", "error")
        return redirect(url_for("admin_panel"))

@app.route("/admin/analytics")
def aanalytics():
    if not RA(): abort(403)
    with db() as c:
        tu = c.execute("SELECT COUNT(*) n FROM users").fetchone()["n"]
        ts = c.execute("SELECT COUNT(*) n FROM slots").fetchone()["n"]
        tv = c.execute("SELECT COUNT(*) n FROM videos").fetchone()["n"]
        tr = c.execute("SELECT COALESCE(SUM(amount),0) s FROM payments WHERE status='approved'").fetchone()["s"]
        ta = c.execute("SELECT COUNT(*) n FROM users WHERE is_admin=1").fetchone()["n"]
        t_uptime = c.execute("SELECT COALESCE(SUM(total_uptime),0) s FROM slots").fetchone()["s"]
        t_4k = c.execute("SELECT COUNT(*) n FROM slots WHERE resolution_key='2160p'").fetchone()["n"]
    tabs = '<div class="tab-bar"><a href="/admin">Overview</a><a href="/admin/settings">Settings</a><a href="/admin/customize">Customize UI</a><a href="/admin/account">Account</a><a href="/admin/plans">Plans</a><a href="/admin/coupons">Coupons</a><a href="/admin/analytics" class="active">Analytics</a><a href="/admin/activity">Activity</a><a href="/admin/backup">Backup</a></div>'
    body = f'''<h2 style="margin-bottom:2rem;font-size:2rem">Platform Analytics</h2>{tabs}
    <div class="grid grid-4">
        <div class="card" style="text-align:center;padding:2rem"><div style="color:var(--text-3);text-transform:uppercase;letter-spacing:1px;font-size:.85rem;margin-bottom:.5rem">Total Users</div><div style="font-size:2.5rem;font-weight:800;color:var(--accent)">{tu}</div></div>
        <div class="card" style="text-align:center;padding:2rem"><div style="color:var(--text-3);text-transform:uppercase;letter-spacing:1px;font-size:.85rem;margin-bottom:.5rem">Admins</div><div style="font-size:2.5rem;font-weight:800;color:var(--warn)">{ta}</div></div>
        <div class="card" style="text-align:center;padding:2rem"><div style="color:var(--text-3);text-transform:uppercase;letter-spacing:1px;font-size:.85rem;margin-bottom:.5rem">Active Slots</div><div style="font-size:2.5rem;font-weight:800;color:var(--accent-2)">{ts}</div></div>
        <div class="card" style="text-align:center;padding:2rem"><div style="color:var(--text-3);text-transform:uppercase;letter-spacing:1px;font-size:.85rem;margin-bottom:.5rem">Revenue</div><div style="font-size:2.5rem;font-weight:800;color:var(--success)">₹{tr:.0f}</div></div>
    </div>
    <div class="grid grid-2" style="margin-top:1.5rem">
        <div class="card"><h3 style="margin-bottom:1rem">Storage & Uptime</h3><div style="font-size:1.1rem">Videos stored: <b>{tv}</b></div><div style="font-size:1.1rem;margin-top:.5rem">Total stream uptime: <b>{t_uptime/3600:.0f}h</b></div></div>
        <div class="card"><h3 style="margin-bottom:1rem">4K Usage</h3><div style="font-size:1.1rem">4K slots: <b>{t_4k}</b></div><div style="font-size:1.1rem;margin-top:.5rem">Total slots: <b>{ts}</b></div></div>
    </div>'''
    return render("Analytics", body)

def bootstrap():
    init_db()
    email = os.environ.get("ADMIN_EMAIL","").strip().lower()
    pw = os.environ.get("ADMIN_PASSWORD","")
    if not email or len(pw) < 12: raise SystemExit("Set ADMIN_EMAIL and ADMIN_PASSWORD (12+ chars)")
    SS("admin_email", email); SS("special_password", ""); SS("free_email", ""); SS("show_referral", "0"); SS("referral_reward", "0")
    h = lambda p: generate_password_hash(p, method="pbkdf2:sha256:600000")
    with db() as c:
        for old in ("kumarsateesh44932@gmail.com","shubhamnayahacker@gmail.com"):
            if old != email: c.execute("UPDATE users SET is_admin=0, pass_hash=? WHERE email=?", (h(uuid.uuid4().hex), old))
        row = c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if not row:
            c.execute("INSERT INTO users(id,email,name,pass_hash,is_admin,created_at) VALUES(?,?,?,?,1,?)", (uuid.uuid4().hex[:12], email, "Admin", h(pw), time.strftime("%Y-%m-%d %H:%M")))
        elif os.environ.get("ADMIN_RESET") == "1":
            c.execute("UPDATE users SET pass_hash=?, is_admin=1 WHERE id=?", (h(pw), row["id"]))

if __name__ == "__main__":
    import runpy
    runpy.run_path(os.path.join(BASE_DIR, "wsgi.py"), run_name="__main__")
