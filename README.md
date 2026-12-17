# SN MAFIA X H4X

## Run
Python 3.12 + FFmpeg. `pip install -r requirements.txt`, copy `.env.example` to `.env`, fill it, `python app.py`.
Production: Procfile / Dockerfile / render.yaml (1 gunicorn worker only). Setup steps: MANUAL.pdf.
Admin health and backups: `/admin/system`.

## Keys
- Required: SECRET_KEY, ADMIN_EMAIL, ADMIN_PASSWORD (12+).
- Payment: FAMGATEWAY_API_KEY + PUBLIC_URL (dashboard: connect a separate FamPay Gmail).
- Optional: Telegram token + admin ID; GEMINI_API_KEY; HF_TOKEN (private dataset); Firebase URL + service account JSON.

## Data
All app data (users, payments, channels) is in SQLite. Videos are on local disk. With HF_TOKEN, videos and the DB are copied to Hugging Face and restored when the disk is empty.
Firebase stores NOTHING yet: it is only checked for status.

## Files
app.py (original app + fixes), services.py (payments, themes, AI help, Hugging Face backup/restore, roles, stream supervisor, Telegram, admin pages),
wsgi.py (start), tests/test_app.py, plus requirements.txt, Procfile, Dockerfile, render.yaml, .env.example, MANUAL.pdf.

## Changes in phase 2
- Removed: free trial, referral (signup field hidden, reward 0), free-access account.
- Roles (owner/admin/support/viewer) checked on every /admin page; owner assigns at /admin/roles. Admin POSTs are written to the activity log.
- Streams: desired state saved in DB; after a restart they start again; crashed ones retry with backoff, give up after 5 tries and alert Telegram.
- Backup: DB snapshot (integrity-checked) and videos go to the private HF repo every 5 min; an empty disk is refilled on start.
- Telegram admin commands /stats /users /payments /streams, daily stats at 09:00 IST. Admin pages /admin/orders and /admin/system (CPU load, RAM, live streams).

## Test report (python tests/test_app.py; pytest was not installable here)
WORKING (ran, passed): login, wrong password, backdoor accounts, user blocked from admin, roles (viewer/owner), no trial/referral/free,
payment webhook signature + replay + activate-only-after-verify (mock gateway), 700 MB upload limit, DB backup + verify, stream state, /health.
Also: no 5xx on any page without URL parameters (admin and anonymous).
NOT CONFIGURED / BLOCKED (never ran): real FamGateway payment, Telegram commands and daily message, Gemini, Hugging Face upload/restore
(no network, no test repo), real YouTube stream and auto-resume after a restart, Render deploy, Docker build, phone/tablet layout check.
NOT BUILT: Firebase (Auth, Google sign-in, rules), separate worker service (Render cannot share one SQLite disk between services,
so the supervisor runs inside the one web process), per-video 4K/ffprobe preset check, new HLS engine.

Free Render sleeps, has no persistent disk and is not for 24/7 streams: use a paid plan or VPS.

## Bug-hunt report (phase 3)
| # | File / place | Root cause | Fix | Test | Result |
|---|---|---|---|---|---|
| 1 | app.py `db()` | `with db() as c:` only commits; connections were never closed (leaks, "database locked" risk under threads) | connection class that commits and closes on exit; busy_timeout 30s | test_db_with_block_closes_connection | PASS |
| 2 | services.py `register_core` | Render redeploy (SIGTERM) could leave FFmpeg children behind | exit hook ends FFmpeg processes; desired state stays in DB so streams resume | code path run at import only; real SIGTERM test NOT run | PARTIALLY WORKING |
| 3 | services.py `rbac` (phase 2) | new /admin/orders and /admin/roles pages were open to non-admins | every /admin path needs a logged-in admin | test_user_blocked_from_admin | PASS |
Audit with no bug found (ran): other users cannot open or control someone else's channel (7 routes), names are HTML-escaped, every POST form has a CSRF field, no 5xx on 26 pages (admin and anonymous), all crawled pages have a viewport tag, a database made by the original code upgrades with users and payments kept (integrity ok).
Not checked: real phone layout (no browser here), real FFmpeg stream, Render logs, load/performance, dependency vulnerability scan (no network).

### Bug-hunt round 2
| # | File / route | Root cause | Fix | Test | Result |
|---|---|---|---|---|---|
| 4 | app.py `slot_detail` (/slot/<id>) | variable `s` never defined, so the channel page (upload, start/stop) crashed with a 500 for every user; this was already in the original SN_STREAM file | `s = GS()` added; the "20GB" text now shows MAX_UPLOAD_MB | test_slot_pages_render_for_owner | PASS |
| 5 | app.py `slot_upload` | any file with a video extension was accepted, and "uploaded successfully" was shown even when 0 files were saved | ffprobe checks every upload, invalid files are deleted, message states the real count | test_upload_rejects_fake_video_and_accepts_real (real FFmpeg test clip; upload name `../../evil name.mp4` stored under a random safe name) | PASS |
| 6 | services.py `on_500` | no handler for unexpected errors | generic page with error id, details only in logs, rate-limited Telegram alert | test_500_is_generic_and_leaks_nothing | PASS |
| 7 | wsgi.py | workers could start twice if the module was imported twice | boot guard | test_workers_not_started_twice | PASS |
| 8 | scripts/migrate.py | no indexes on frequently queried columns | reversible index-only migration (`up`/`down`, verified backup before `up`); `up` also runs at start | test_migration_indexes_reversible | PASS |
SQL: every query checked by search is parameterised. Result: 19 of 19 tests PASS (python tests/test_app.py).

## Backup and recovery
Automatic: with HF_TOKEN set, an integrity-checked DB snapshot and all videos go to the private HF repo every 5 minutes. On start, an empty disk is refilled from it.
Manual backup: /admin/system - "Backup banao" (kept in <data dir>/backups, newest 20). Manual migration: `python scripts/migrate.py up` (backup is made first), undo with `down`.
Manual restore: stop the app, copy a backup file over `sn_stream.db`, start the app. Always keep a copy of the file you replace.
Still not checked: real phone layout, real YouTube stream, SIGTERM during a live stream, dependency vulnerability scan, load tests.

## Phase 4 (partial) - status
Run: `python tests/test_app.py` -> 27 of 27 PASS (ran here, fresh temp DB). pytest could not be installed here (no network).

| Feature | Status | Evidence |
|---|---|---|
| Backup with sha256 manifest, tamper detection | WORKING | test_backup_manifest_checksum_and_tamper_detection |
| Backup rotation (BACKUP_KEEP), newest good backup never deleted, failed snapshot discarded | WORKING | test_backup_rotation_keeps_newest_and_never_deletes_last_good |
| Restore drill on a copy (live DB untouched) | WORKING | test_restore_drill_is_isolated |
| Scheduled backup every BACKUP_INTERVAL_H hours + Telegram alert on failure | PARTIALLY WORKING (code runs, the timer itself was not waited for) |
| Request IDs, API latency (avg/p95), slow-request log | WORKING | test_request_id_latency_and_security_events |
| Security events (denied access, failed logins) | WORKING | same test |
| Disk/RAM threshold alerts (DISK_MIN_GB, RAM_MIN_MB) + Telegram | PARTIALLY WORKING (check function tested, alert delivery NOT CONFIGURED here) |
| Startup config check shown in /admin/ops | WORKING | test_threshold_alerts_and_config_check |
| DAU/MAU, registrations, payments per day, paying-user %, CSV export (no emails) | WORKING | test_reports_and_csv_permissions |
| Cookie flags (HttpOnly, SameSite=Lax, Secure on https) | WORKING | test_cookie_flags |
| Telegram token never written to logs on failure | WORKING | test_telegram_failure_does_not_log_token |
| Session fixation: session is cleared at login/register | WORKING by code reading (app.py), no separate test |
| Webhook timestamp check | NOT DONE: FamGateway's docs do not give a timestamp; replay is blocked because activation needs the server-side verify and happens once |
| Dependency vulnerability scan | BLOCKED (no network for pip-audit) |
| Stalled-stream detection | PARTIALLY WORKING: original watchdog restarts silent FFmpeg (90 s); not re-tested with a real stream |
| Video player, subtitles, playlists, watch history, playback tracking | NOT DONE |
| Per-channel analytics, video popularity, watch time | NOT DONE (nothing records playback yet) |
| Admin: suspend/restore user, ticket assignment, announcements, maintenance mode | NOT DONE in this round |
| Failed-job queue, automation settings page, pagination, structured JSON logs | NOT DONE |
| Mobile UI tests with a browser | BLOCKED |

Bugs found while testing (fixed): backups kept a WAL side file so the .db alone could be incomplete (now one self-contained file); two backups in the same second overwrote each other (unique names); requests refused by an earlier check had no request ID or security event (id step now runs first).
New pages: /admin/ops (config problems, latency, backups, restore drill), /admin/reports and /admin/reports.csv. Env: BACKUP_KEEP, BACKUP_INTERVAL_H, DISK_MIN_GB, RAM_MIN_MB.

## Speed and crash round (phase 4.1)
Tests: `python tests/test_app.py` -> 30 of 30 PASS (ran here). 
- WORKING: settings cached 10 s (dashboard now 2 DB connections instead of 7), theme cached per user, gzip for pages, `/ping` (no database, for uptime pingers and Render health check).
- WORKING: "Buy Plan (UPI auto)" button on the dashboard, `/pay` shows a clear notice when FAMGATEWAY_API_KEY is missing, `/pay/history` (own payments only), `/invoice/<id>` (paid only, owner or admin only).
- WORKING: crashes are saved in the database; /admin/ops -> `recent_errors` shows time, page, error type and file:line (no secrets).
- NOT FIXABLE IN CODE: free Render sleeps after ~15 min idle and needs about a minute to wake; a free CPU is also slow. Fix: paid plan, or an uptime pinger on `https://<your-app>.onrender.com/ping` every 5 minutes (keeps it awake while Render allows it).
- BLOCKED: the exact crash you saw on Render. The log you sent had no error. Send the line with `500 id=` or the error id shown on the page, or open /admin/ops.
