"""Safe, reversible DB migration: indexes only (no table or column is changed).
python scripts/migrate.py up|down [--db PATH]  -- `up` first makes a verified backup next to the DB."""
import os, sys, sqlite3, time
INDEXES = {"ix_slots_user": "slots(user_id)", "ix_videos_slot": "videos(slot_id)", "ix_payments_user": "payments(user_id)",
           "ix_payments_status": "payments(status)", "ix_notif_user": "notifications(user_id)", "ix_wallet_user": "wallet_tx(user_id)",
           "ix_activity_created": "activity_log(created_at)", "ix_fam_payment": "fam_orders(payment_id)"}

def up(c):
    n = 0
    for name, target in INDEXES.items():
        try: c.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {target}"); n += 1
        except sqlite3.OperationalError: pass  # table not created yet on this install
    return n
def down(c):
    for name in INDEXES: c.execute(f"DROP INDEX IF EXISTS {name}")
def backup(path):
    out = f"{path}.premigrate_{time.strftime('%Y%m%d_%H%M%S')}"
    src, dst = sqlite3.connect(path), sqlite3.connect(out); src.backup(dst); ok = dst.execute("PRAGMA integrity_check").fetchone()[0] == "ok"; src.close(); dst.close()
    if not ok: os.remove(out); raise SystemExit("backup failed integrity check; nothing changed")
    return out
if __name__ == "__main__":
    a = sys.argv[1:]; db = a[a.index("--db") + 1] if "--db" in a else os.path.join(os.environ.get("SN_DATA_DIR", "."), "sn_stream.db")
    if not a or a[0] not in ("up", "down") or not os.path.exists(db): raise SystemExit(__doc__)
    if a[0] == "up": print("backup:", backup(db))
    with sqlite3.connect(db) as c: print(a[0], up(c) if a[0] == "up" else down(c))
