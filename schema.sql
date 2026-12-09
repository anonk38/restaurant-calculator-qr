CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT, emp_id TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN('admin','manager','employee','kitchen')), manager_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
 pw_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT (datetime('now')), last_login TEXT);
CREATE TABLE IF NOT EXISTS bills(id INTEGER PRIMARY KEY AUTOINCREMENT, cid TEXT UNIQUE NOT NULL, no INTEGER NOT NULL,
 user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, user_label TEXT NOT NULL, total REAL NOT NULL, cur TEXT NOT NULL,
 pay TEXT, tbl TEXT, data TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL DEFAULT (datetime('now')),
 user_id INTEGER, emp_id TEXT, event TEXT NOT NULL, ip TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_bills_user ON bills(user_id);
CREATE INDEX IF NOT EXISTS ix_act_ts ON activity(ts);

-- Tables, QR menu, self-order, kitchen display, waiter calls, split payments, reviews
CREATE TABLE IF NOT EXISTS dtables(id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT UNIQUE NOT NULL, token TEXT UNIQUE NOT NULL,
 seats INTEGER NOT NULL DEFAULT 4, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT, tid INTEGER NOT NULL REFERENCES dtables(id) ON DELETE CASCADE,
 status TEXT NOT NULL DEFAULT 'new' CHECK(status IN('new','cooking','ready','served','cancelled')), items TEXT NOT NULL, total REAL NOT NULL,
 note TEXT, dev TEXT, hold INTEGER NOT NULL DEFAULT 0, paid INTEGER NOT NULL DEFAULT 0, bill_cid TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS calls(id INTEGER PRIMARY KEY AUTOINCREMENT, tid INTEGER NOT NULL REFERENCES dtables(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN('waiter','bill')), done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (datetime('now')), done_at TEXT, meta TEXT);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, tid INTEGER REFERENCES dtables(id) ON DELETE SET NULL, tlabel TEXT,
 rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5), comment TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY AUTOINCREMENT, bill_cid TEXT, tid INTEGER, tlabel TEXT, method TEXT, split_n INTEGER NOT NULL DEFAULT 1,
 tip REAL NOT NULL DEFAULT 0, tip_pct REAL NOT NULL DEFAULT 0, total REAL NOT NULL, cur TEXT, user_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX IF NOT EXISTS ix_orders_tid ON orders(tid, paid);
CREATE INDEX IF NOT EXISTS ix_calls_open ON calls(done, tid);
