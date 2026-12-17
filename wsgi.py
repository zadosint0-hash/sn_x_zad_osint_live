import os, threading
BASE = os.path.dirname(os.path.abspath(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE, ".env"))
except ImportError: pass
for k in [k for k, v in os.environ.items() if v == ""]: del os.environ[k]  # blank = unset
data = os.environ.get("SN_DATA_DIR", BASE)
os.makedirs(data, exist_ok=True)
os.environ.setdefault("DB_PATH", os.path.join(data, "sn_stream.db"))
os.environ.setdefault("SN_DATA_DIR", data)
import services
services.restore(data)  # refills DB and videos from the private HF repo if the disk was wiped
import app as m
if not getattr(m, "_booted", False):  # never start workers twice, even if this module is imported again
    m._booted = True
    m.bootstrap()
    import sqlite3, importlib.util
    sp = importlib.util.spec_from_file_location("migrate", os.path.join(BASE, "scripts", "migrate.py")); mg = importlib.util.module_from_spec(sp); sp.loader.exec_module(mg)
    with m.db() as c: mg.up(c)  # indexes only
    services.register_fam(m); services.register_extras(m); services.register_core(m); services.register_ops(m); services.register_more(m)
    for f in (m.email_worker, m.expiry_checker): threading.Thread(target=f, daemon=True).start()
app = m.app
if __name__ == "__main__":
    from waitress import serve
    serve(app, host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), threads=8)
