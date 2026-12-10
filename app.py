import os, json, sqlite3, secrets, functools
from datetime import timedelta
from flask import Flask, g, request, session, redirect, render_template, jsonify, Response, abort, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from markupsafe import escape

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get('DB_PATH', os.path.join(BASE, 'data', 'restaurant.db'))
CURS = ('BDT', 'USD', 'GBP')

def _key():
    if os.environ.get('SECRET_KEY'): return os.environ['SECRET_KEY']
    p = os.path.join(BASE, 'data', 'secret.key'); os.makedirs(os.path.dirname(p), exist_ok=True)
    if not os.path.exists(p):
        open(p, 'w').write(secrets.token_hex(32))
        try: os.chmod(p, 0o600)
        except OSError: pass
    return open(p).read().strip()

app = Flask(__name__)
app.secret_key = _key()
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
    SESSION_COOKIE_SECURE=os.environ.get('INSECURE_COOKIES') != '1',
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30), MAX_CONTENT_LENGTH=1 << 20)

def init_db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB); c.executescript(open(os.path.join(BASE, 'schema.sql')).read()); c.commit()
    # older databases only allow the roles admin/manager/employee: rebuild the users table once to also allow 'kitchen'
    r = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    if r and "'kitchen'" not in r[0]:
        c.executescript('''PRAGMA foreign_keys=OFF; BEGIN;
        CREATE TABLE users_new(id INTEGER PRIMARY KEY AUTOINCREMENT, emp_id TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
         role TEXT NOT NULL CHECK(role IN('admin','manager','employee','kitchen')), manager_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
         pw_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT (datetime('now')), last_login TEXT);
        INSERT INTO users_new(id,emp_id,name,role,manager_id,pw_hash,active,created_at,last_login) SELECT id,emp_id,name,role,manager_id,pw_hash,active,created_at,last_login FROM users;
        DROP TABLE users; ALTER TABLE users_new RENAME TO users; COMMIT; PRAGMA foreign_keys=ON;''')
    c.close()
init_db()

def db():
    if 'db' not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row; g.db.execute('PRAGMA foreign_keys=ON')
    return g.db
@app.teardown_appcontext
def _close(e):
    d = g.pop('db', None)
    if d: d.close()

CSS = """
:root {
  --bg: #14100d;
  --surface: #1d1713;
  --border: #34291f;
  --text: #f3ebe3;
  --muted: #a39487;
  --accent: #e8560c;
  --accent-hover: #cf4a08;
  --emerald: #10b981;
  --emerald-hover: #059669;
  --danger-bg: rgba(239, 68, 68, 0.14);
  --danger: #ef4444;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: 'Plus Jakarta Sans', 'Noto Sans Bengali', system-ui, -apple-system, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}
svg.ico { width: 16px; height: 16px; stroke-width: 2.2; flex-shrink: 0; vertical-align: middle; }
svg.ico-lg { width: 21px; height: 21px; stroke-width: 2.1; flex-shrink: 0; }

/* Clean Login Layout (No Glowing Effects) */
.c { display: grid; place-items: center; min-height: 100vh; padding: 16px; background: var(--bg); }
.box {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 28px 24px;
  width: 100%;
  max-width: 390px;
}
.login-head { display: flex; align-items: center; gap: 12px; margin-bottom: 6px; }
.login-ico {
  width: 40px; height: 40px; border-radius: 10px;
  background: #261e18; border: 1px solid #3d3025; color: var(--accent);
  display: grid; place-items: center; flex-shrink: 0;
}
h1 { font-size: 1.25rem; font-weight: 700; margin: 0; letter-spacing: -0.01em; }
h2 { font-size: 1.02rem; font-weight: 600; margin: 0 0 14px; display: flex; align-items: center; gap: 8px; color: #fff; }
.m { color: var(--muted); font-size: 0.88rem; margin: 4px 0 16px; }
label { display: block; font-size: 0.82rem; font-weight: 500; color: var(--muted); margin: 12px 0 5px; }

input, select {
  width: 100%; padding: 0.6rem 0.75rem; border-radius: 9px;
  border: 1px solid var(--border); background: var(--bg); color: var(--text);
  font: inherit; font-size: 0.92rem; transition: border-color 0.15s;
}
input:focus, select:focus { outline: none; border-color: var(--accent); }

/* Buttons */
button, .btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 7px;
  background: var(--accent); color: #fff; border: 0; border-radius: 9px;
  padding: 0.58rem 0.95rem; font: inherit; font-size: 0.88rem; font-weight: 600;
  cursor: pointer; text-decoration: none; transition: background 0.15s;
}
button:hover, .btn:hover { background: var(--accent-hover); }
.box button { width: 100%; margin-top: 18px; padding: 0.68rem; font-size: 0.94rem; }

.b2 { background: #261e18; color: var(--text); border: 1px solid #3b2f24; }
.b2:hover { background: #30261e; color: #fff; }

.be { background: var(--emerald); color: #052e16; }
.be:hover { background: var(--emerald-hover); color: #fff; }

.bd { background: var(--danger-bg); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.35); }
.bd:hover { background: var(--danger); color: #fff; border-color: var(--danger); }

.btn-sm { padding: 0.38rem 0.68rem; font-size: 0.8rem; border-radius: 8px; }

/* Alerts & Footer */
.err, .msg {
  display: flex; align-items: center; gap: 8px; padding: 0.6rem 0.8rem;
  border-radius: 9px; margin: 10px 0; font-size: 0.86rem; font-weight: 500;
}
.err { background: var(--danger-bg); border: 1px solid rgba(239, 68, 68, 0.3); color: #fca5a5; }
.msg { background: rgba(16, 185, 129, 0.14); border: 1px solid rgba(16, 185, 129, 0.3); color: #86efac; }
footer { text-align: center; margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--border); font-size: 0.82rem; }
footer a { color: var(--muted); text-decoration: none; display: inline-flex; align-items: center; gap: 6px; font-weight: 500; }
footer a:hover { color: var(--text); }

/* Topbar & Admin Layout */
.w { max-width: 1260px; margin: 0 auto; padding: 16px; }
.top {
  display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;
  background: var(--accent); padding: 0.75rem 1.25rem; color: #fff;
}
.top-brand { display: flex; align-items: center; gap: 9px; font-weight: 700; font-size: 1.08rem; }
.top-info { font-size: 0.88rem; background: rgba(0, 0, 0, 0.18); padding: 0.3rem 0.75rem; border-radius: 99px; }
.top-btn { background: rgba(255, 255, 255, 0.16); color: #fff; border: 0; }
.top-btn:hover { background: rgba(255, 255, 255, 0.25); }

.card { background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px; margin-bottom: 16px; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
th { text-align: left; color: var(--muted); font-weight: 600; font-size: 0.8rem; padding: 7px 8px; white-space: nowrap; }
td { padding: 8px; border-top: 1px solid var(--border); vertical-align: middle; }
.g { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr)); align-items: end; }
.act-group { display: flex; flex-wrap: wrap; gap: 5px; align-items: center; }
form.i { display: inline-flex; gap: 4px; align-items: center; }
form.i input { width: 8rem; padding: 0.35rem 0.55rem; font-size: 0.82rem; border-radius: 8px; }
.tag { display: inline-block; padding: 2px 9px; border-radius: 99px; background: #261e18; border: 1px solid #3b2f24; font-size: 0.76rem; font-weight: 600; }
.off { opacity: 0.5; }
"""

@app.context_processor
def _ctx(): return dict(css=CSS, csrf=session.get('csrf', ''))

@app.after_request
def _hdr(r):
    r.headers.update({'X-Content-Type-Options': 'nosniff', 'X-Frame-Options': 'DENY', 'Referrer-Policy': 'same-origin', 'Cache-Control': 'no-store',
        'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'"})
    return r

def ip(): return (request.headers.get('X-Forwarded-For') or request.remote_addr or '').split(',')[0].strip()
def log(ev, uid=None, emp=None, detail=None):
    db().execute('INSERT INTO activity(user_id,emp_id,event,ip,detail) VALUES(?,?,?,?,?)', (uid, emp, ev, ip(), detail)); db().commit()
def me():
    if 'uid' not in session: return None
    if 'me' not in g: g.me = db().execute('SELECT * FROM users WHERE id=? AND active=1', (session['uid'],)).fetchone()
    return g.me

def need(*roles, api=False):
    def deco(f):
        @functools.wraps(f)
        def w(*a, **k):
            u = me()
            if not u:
                session.clear()
                return (jsonify(error='login required'), 401) if api else redirect('/admin/login' if request.path.startswith('/admin') else '/login')
            if roles and u['role'] not in roles: return (jsonify(error='forbidden'), 403) if api else abort(403)
            if request.method == 'POST':
                t = request.headers.get('X-CSRF-Token') or request.form.get('csrf') or ''
                if not secrets.compare_digest(t, session.get('csrf', '')): return (jsonify(error='bad csrf'), 400) if api else abort(400)
            return f(*a, **k)
        return w
    return deco

def locked(emp):
    q = "SELECT COUNT(*) c FROM activity WHERE event='login_failed' AND ts>datetime('now','-10 minutes') AND "
    return db().execute(q + 'emp_id=?', (emp,)).fetchone()['c'] >= 5 or db().execute(q + 'ip=?', (ip(),)).fetchone()['c'] >= 20

def do_login(admin_page):
    emp = (request.form.get('emp_id') or '').strip()[:40]; pw = request.form.get('password') or ''
    if locked(emp): return 'অনেকবার ভুল হয়েছে, ১০ মিনিট পরে চেষ্টা করুন / Too many attempts, try again in 10 minutes'
    u = db().execute('SELECT * FROM users WHERE emp_id=?', (emp,)).fetchone()
    ok = u and u['active'] and check_password_hash(u['pw_hash'], pw) and ((u['role'] == 'admin') == admin_page)
    if not ok:
        log('login_failed', u['id'] if u else None, emp); return 'আইডি বা পাসওয়ার্ড ভুল / Wrong ID or password'
    session.clear(); session.permanent = True; session['uid'] = u['id']; session['csrf'] = secrets.token_hex(16)
    db().execute("UPDATE users SET last_login=datetime('now') WHERE id=?", (u['id'],)); log('login', u['id'], emp)

def has_admin(): return db().execute("SELECT 1 FROM users WHERE role='admin'").fetchone() is not None

def setup_key():
    k = os.environ.get('SETUP_KEY', '').strip()
    if not k:
        try: k = open(os.path.join(BASE, 'setup_key.txt'), encoding='utf-8').read().strip()
        except OSError: k = ''
    return k if len(k) >= 8 else ''

@app.route('/setup', methods=['GET', 'POST'])
def setup():
    """First admin from the browser. Only while NO admin exists, and only with a secret key that sits on the server."""
    if has_admin(): return redirect('/admin/login')
    key = setup_key(); err = None; f = request.form
    if key and request.method == 'POST':
        blocked = db().execute("SELECT COUNT(*) c FROM activity WHERE event='setup_failed' AND ts>datetime('now','-10 minutes') AND ip=?", (ip(),)).fetchone()['c'] >= 5
        eid = (f.get('emp_id') or '').strip()[:30]; name = (f.get('name') or '').strip()[:80] or 'Admin'; pw = f.get('password') or ''
        if blocked: err = 'অনেকবার ভুল হয়েছে, ১০ মিনিট পরে চেষ্টা করুন / Too many attempts, try again in 10 minutes'
        elif not secrets.compare_digest(f.get('csrf', ''), session.get('setup_csrf', 'x')) or not secrets.compare_digest(f.get('key', ''), key):
            log('setup_failed', None, eid, 'bad setup key'); err = 'সেটআপ কী মেলেনি / Setup key does not match'
        elif not eid: err = 'অ্যাডমিন আইডি দিন / Enter an admin ID'
        elif len(pw) < 10: err = 'পাসওয়ার্ড কমপক্ষে ১০ অক্ষর / Password needs at least 10 characters'
        elif pw != f.get('password2'): err = 'পাসওয়ার্ড মেলেনি / Passwords do not match'
        else:
            try:
                db().execute("INSERT INTO users(emp_id,name,role,pw_hash) VALUES(?,?,'admin',?)", (eid, name, generate_password_hash(pw))); db().commit()
                log('admin_created', None, eid, 'first admin via /setup'); session.pop('setup_csrf', None)
                return redirect('/admin/login')
            except sqlite3.IntegrityError: err = 'এই আইডি আছে / That ID already exists'
    session['setup_csrf'] = secrets.token_hex(16)
    return render_template('setup.html', has_key=bool(key), err=err, csrf=session['setup_csrf'])

@app.route('/login', methods=['GET', 'POST'])
def login():
    if not has_admin(): return redirect('/setup')
    err = do_login(False) if request.method == 'POST' else None
    if request.method == 'POST' and not err: return redirect('/')
    return render_template('login.html', admin=False, err=err)
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if not has_admin(): return redirect('/setup')
    err = do_login(True) if request.method == 'POST' else None
    if request.method == 'POST' and not err: return redirect('/admin')
    return render_template('login.html', admin=True, err=err)
@app.post('/logout')
@need()
def logout():
    u = me(); log('logout', u['id'], u['emp_id']); adm = u['role'] == 'admin'; session.clear()
    return redirect('/admin/login' if adm else '/login')

# ---------- main calculator ----------
SHELL = open(os.path.join(BASE, 'templates', 'app_shell.html'), encoding='utf-8').read()
@app.route('/')
@need()
def index():
    u = me(); d = db()
    if u['role'] == 'kitchen': return redirect('/kitchen')
    kv = {r['key']: json.loads(r['value']) for r in d.execute('SELECT * FROM kv')}
    emp = u['role'] == 'employee'
    rows = d.execute('SELECT data,user_label FROM bills' + (' WHERE user_id=?' if emp else '') + ' ORDER BY id DESC LIMIT 5000', (u['id'],) if emp else ()).fetchall()
    bills = []
    for r in rows:
        b = json.loads(r['data']); b['by'] = r['user_label']; bills.append(b)
    data = {'settings': kv.get('rc_settings'), 'menu': kv.get('rc_menu'), 'bills': bills, 'cnt': d.execute('SELECT COALESCE(MAX(no),0) m FROM bills').fetchone()['m']}
    js = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
    flr = ('<a href="/floor" class="flr" aria-label="Floor" title="Floor / Kitchen / Pay" style="flex:none;display:inline-flex;align-items:center;gap:.4em;background:rgba(255,255,255,.18);color:#fff;border-radius:9px;padding:.45rem .75rem;font-weight:700;text-decoration:none;min-height:44px">'
           '<svg class="i"><use href="#i-store"/></svg><span>Floor</span></a>'
           '<a href="/accounts" class="flr" aria-label="Accounts" title="Expenses / Daily closing / Profit" style="flex:none;display:inline-flex;align-items:center;gap:.4em;background:rgba(255,255,255,.18);color:#fff;border-radius:9px;padding:.45rem .75rem;font-weight:700;text-decoration:none">'
           '<svg class="i"><use href="#i-chart"/></svg><span>Accounts</span></a><style>@media(max-width:700px){.flr span{display:none}.flr{padding:.45rem .6rem!important}}</style>') if u['role'] in ('admin', 'manager') else ''
    bar = (flr +
           '<span class="ub" style="font-size:.8rem;white-space:nowrap">%s (%s)</span><form method="post" action="/logout" style="display:inline;flex:none">'
           '<input type="hidden" name="csrf" value="%s"><button style="background:rgba(255,255,255,.18);color:#fff;border:0;border-radius:9px;padding:.45rem .75rem;font-weight:700;cursor:pointer">Logout</button></form>'
           % (escape(u['name']), escape(u['emp_id']), session['csrf']))
    link = '<a href="/admin" style="color:inherit">Admin Panel</a>' if u['role'] == 'admin' else ''
    h = (SHELL.replace('__DATA__', js).replace('__CSRF__', session['csrf']).replace('__ROLE__', u['role'])
         .replace('__USERBAR__', bar).replace('__ADMINLINK__', link))
    return Response(h, mimetype='text/html')

@app.post('/api/kv')
@need('admin', 'manager', api=True)
def api_kv():
    j = request.get_json(silent=True) or {}
    if j.get('key') not in ('rc_settings', 'rc_menu'): return jsonify(error='bad key'), 400
    db().execute('INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (j['key'], json.dumps(j.get('value')))); db().commit()
    return jsonify(ok=1)

def num(x, lo=0, hi=1e9):
    try: return min(max(float(x), lo), hi)
    except (TypeError, ValueError): return lo

@app.post('/api/bills')
@need('admin', 'manager', 'employee', api=True)
def api_bill():
    u = me(); j = request.get_json(silent=True) or {}
    items = j.get('items')
    if not isinstance(items, list) or not items or len(items) > 200 or j.get('cur') not in CURS or not isinstance(j.get('id'), str): return jsonify(error='bad bill'), 400
    its = [{'id': str(i.get('id', ''))[:30], 'name': str(i.get('name', ''))[:100], 'price': num(i.get('price')), 'qty': int(num(i.get('qty'), 1, 999))} for i in items if isinstance(i, dict)]
    sub = sum(i['price'] * i['qty'] for i in its)
    dv = num(j.get('dval')); d = sub * dv / 100 if j.get('dtype') == 'pct' else dv; d = min(max(d, 0), sub)
    sp, vp = num(j.get('svcP'), 0, 100), num(j.get('vatP'), 0, 100)
    after = sub - d; svc = after * sp / 100; vat = (after + svc) * vp / 100; total = round(after + svc + vat, 2); paid = num(j.get('paid'))
    b = {'id': j['id'][:40], 'date': j.get('date') or '', 'table': str(j.get('table', ''))[:40], 'cust': str(j.get('cust', ''))[:80], 'items': its, 'cur': j['cur'],
         'dtype': 'pct' if j.get('dtype') == 'pct' else 'amt', 'dval': dv, 'svcP': sp, 'vatP': vp, 'sub': round(sub, 2), 'disc': round(d, 2), 'svc': round(svc, 2), 'vat': round(vat, 2),
         'total': total, 'pay': str(j.get('pay', 'cash'))[:12], 'paid': paid, 'change': round(paid - total, 2) if paid > total else 0,
         'coupon': str(j.get('coupon') or '')[:30], 'redeem': int(num(j.get('redeem'), 0, 100000))}
    if (b['coupon'] or b['redeem']) and app.config.get('SETTLE_BILL'):
        err = app.config['SETTLE_BILL'](b)
        if err: return jsonify(error=err), 400
    dbc = db(); no = dbc.execute('SELECT COALESCE(MAX(no),0)+1 n FROM bills').fetchone()['n']; b['no'] = no
    label = '%s (%s) — %s' % (u['name'], u['emp_id'], u['role'])
    try:
        dbc.execute('INSERT INTO bills(cid,no,user_id,user_label,total,cur,pay,tbl,data) VALUES(?,?,?,?,?,?,?,?,?)', (b['id'], no, u['id'], label, total, b['cur'], b['pay'], b['table'], json.dumps(b)))
        dbc.commit()
    except sqlite3.IntegrityError: return jsonify(error='duplicate bill'), 409
    if b['coupon'] and app.config.get('COUNT_COUPON'): app.config['COUNT_COUPON'](b['coupon'])
    if j.get('kids') and app.config.get('LINK_STAFF_ORDERS'): app.config['LINK_STAFF_ORDERS'](dbc, j.get('kids'), b['id'], b['cust'])  # orders already sent to the kitchen
    log('bill', u['id'], u['emp_id'], 'bill #%d, %s %.2f' % (no, b['cur'], total))
    return jsonify(no=no, by=label)

@app.post('/api/bills/delete')
@need('admin', 'manager', api=True)
def api_bill_del():
    u = me(); cid = (request.get_json(silent=True) or {}).get('id', '')
    r = db().execute('SELECT no,total,cur FROM bills WHERE cid=?', (cid,)).fetchone()
    if r:
        db().execute('DELETE FROM bills WHERE cid=?', (cid,)); db().commit()
        log('bill_deleted', u['id'], u['emp_id'], 'bill #%d, %s %.2f' % (r['no'], r['cur'], r['total']))
    return jsonify(ok=1)

# ---------- admin ----------
@app.route('/admin')
@need('admin')
def admin():
    d = db(); uid = request.args.get('u', type=int); day = request.args.get('d', '')
    users = d.execute("SELECT u.*, m.name mname, m.emp_id memp FROM users u LEFT JOIN users m ON m.id=u.manager_id ORDER BY CASE u.role WHEN 'admin' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, u.id").fetchall()
    w, a = [], []
    if uid: w.append('user_id=?'); a.append(uid)
    if day: w.append('date(created_at)=?'); a.append(day)
    bills = d.execute('SELECT * FROM bills' + (' WHERE ' + ' AND '.join(w) if w else '') + ' ORDER BY id DESC LIMIT 300', a).fetchall()
    summ = d.execute('SELECT user_label, COUNT(*) n, cur, SUM(total) s FROM bills GROUP BY user_id, user_label, cur ORDER BY s DESC').fetchall()
    acts = d.execute('SELECT a.*, u.name FROM activity a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 300').fetchall()
    return render_template('admin.html', me=me(), users=users, bills=bills, summ=summ, acts=acts, uid=uid, day=day, msg=request.args.get('msg'))

def back(m): return redirect('/admin?msg=' + m)
@app.post('/admin/users/create')
@need('admin')
def u_create():
    f = request.form; role = f.get('role'); name = f.get('name', '').strip()[:80]; pw = f.get('password', '')
    if role not in ('admin', 'manager', 'employee', 'kitchen') or not name or len(pw) < 8: return back('Invalid input (password min 8 chars)')
    eid = (f.get('emp_id') or '').strip()[:30]
    if not eid:
        pre = {'admin': 'ADM', 'manager': 'MGR', 'kitchen': 'KIT'}.get(role, 'EMP'); n = db().execute('SELECT COUNT(*) c FROM users WHERE role=?', (role,)).fetchone()['c'] + 1
        while db().execute('SELECT 1 FROM users WHERE emp_id=?', ('%s-%03d' % (pre, n),)).fetchone(): n += 1
        eid = '%s-%03d' % (pre, n)
    mid = f.get('manager_id', type=int) if role == 'employee' else None
    try:
        db().execute('INSERT INTO users(emp_id,name,role,manager_id,pw_hash) VALUES(?,?,?,?,?)', (eid, name, role, mid, generate_password_hash(pw))); db().commit()
    except sqlite3.IntegrityError: return back('That ID already exists')
    log('user_created', me()['id'], me()['emp_id'], eid); return back('Created ' + eid)

@app.route('/admin/backup/download')
@need('admin')
def backup_download():
    return send_file(DB, as_attachment=True, download_name='restaurant_backup.db')

@app.post('/admin/backup/import')
@need('admin')
def backup_import():
    f = request.files.get('file')
    if not f or not f.filename: return back('No file selected')
    try:
        if 'db' in g: g.db.close(); g.pop('db')
        f.save(DB); init_db()
        log('backup_imported', me()['id'], me()['emp_id'], 'Database restored from backup')
        return back('Backup imported successfully!')
    except Exception as e:
        return back('Failed to import backup: ' + str(e))

@app.post('/admin/users/<int:i>/<act>')
@need('admin')
def u_act(i, act):
    u = db().execute('SELECT * FROM users WHERE id=?', (i,)).fetchone()
    if not u: return back('Not allowed')
    if act == 'password':
        pw = request.form.get('password', '')
        if len(pw) < 8: return back('Password min 8 chars')
        db().execute('UPDATE users SET pw_hash=? WHERE id=?', (generate_password_hash(pw), i))
    elif act == 'emp_id':
        nid = (request.form.get('emp_id') or '').strip()[:30]
        if not nid: return back('ID cannot be empty')
        try:
            db().execute('UPDATE users SET emp_id=? WHERE id=?', (nid, i))
        except sqlite3.IntegrityError:
            return back('That ID already exists')
        db().commit(); log('user_id_changed', me()['id'], me()['emp_id'], u['emp_id'] + ' -> ' + nid)
        return back('Changed ID to ' + nid)
    elif u['id'] == me()['id']:
        return back('You cannot disable or delete your own account')
    elif act == 'toggle': db().execute('UPDATE users SET active=1-active WHERE id=?', (i,))
    elif act == 'delete': db().execute('DELETE FROM users WHERE id=?', (i,))
    else: abort(404)
    db().commit(); log('user_' + act, me()['id'], me()['emp_id'], u['emp_id']); return back('Done: ' + act + ' ' + u['emp_id'])

# ---------- tables / QR menu / kitchen / split pay (see hospitality.py) ----------
import hospitality
hospitality.init(app, db, need, me, log, CURS)
import ops
app.config['INIT_DB'] = init_db
ops.init(app, db, need, me, log, CURS, DB)

if __name__ == '__main__':
    app.run(debug=False, port=5000)
