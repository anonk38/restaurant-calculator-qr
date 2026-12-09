"""Back-office module: automatic backups, expenses + daily closing + profit, coupons + loyalty.
Plugged in from app.py:  ops.init(app, db, need, me, log, CURS, DB)"""
import os, re, json, time, sqlite3, glob
from datetime import datetime, timedelta
from flask import request, redirect, render_template, jsonify, send_file, abort, g

EXP_CATS = (('ingredients', 'বাজার / Ingredients'), ('salary', 'বেতন / Salary'), ('rent', 'ভাড়া / Rent'), ('utilities', 'বিদ্যুৎ-গ্যাস-পানি / Utilities'),
            ('repair', 'মেরামত / Repairs'), ('marketing', 'প্রচার / Marketing'), ('other', 'অন্যান্য / Other'))
CAT_KEYS = {k for k, _ in EXP_CATS}
BK_RE = re.compile(r'^(auto|manual|pre)-\d{8}-\d{6}\.db$')
DEF_BK = {'on': True, 'hours': 24, 'keep': 14}
DEF_LOY = {'on': False, 'earn_per': 100.0, 'redeem_pts': 10, 'kind': 'amt', 'value': 50.0}

def init(app, db, need, me, log, CURS, DBPATH):
    BK_DIR = os.path.join(os.path.dirname(DBPATH), 'backups')

    def ensure():
        db().executescript("""
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, cur TEXT NOT NULL, category TEXT NOT NULL, note TEXT, amount REAL NOT NULL,
 drawer INTEGER NOT NULL DEFAULT 1, user_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS closings(id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT NOT NULL, cur TEXT NOT NULL, opening REAL, cash_sales REAL, tips REAL, expenses REAL,
 expected REAL, counted REAL, diff REAL, note TEXT, user_id INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')), UNIQUE(day,cur));
CREATE TABLE IF NOT EXISTS coupons(id INTEGER PRIMARY KEY AUTOINCREMENT, code TEXT UNIQUE NOT NULL, kind TEXT NOT NULL, value REAL NOT NULL, min_total REAL NOT NULL DEFAULT 0,
 max_uses INTEGER NOT NULL DEFAULT 0, used INTEGER NOT NULL DEFAULT 0, valid_to TEXT, active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX IF NOT EXISTS ix_exp_day ON expenses(day);""")
        db().commit()

    def kv(key, default):
        r = db().execute('SELECT value FROM kv WHERE key=?', (key,)).fetchone()
        try: return json.loads(r['value']) if r else default
        except ValueError: return default

    def kvset(key, v):
        db().execute('INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps(v))); db().commit()

    def fnum(x, lo=0, hi=1e9, d=0.0):
        try: v = float(x)
        except (TypeError, ValueError): return d
        return d if v != v else max(lo, min(hi, v))

    # ================================================================ backups
    def backups():
        out = []
        for p in glob.glob(os.path.join(BK_DIR, '*.db')):
            n = os.path.basename(p)
            if BK_RE.match(n): out.append({'name': n, 'size': os.path.getsize(p), 'mtime': os.path.getmtime(p), 'at': datetime.utcfromtimestamp(os.path.getmtime(p)).strftime('%Y-%m-%d %H:%M')})
        return sorted(out, key=lambda x: -x['mtime'])

    def make_backup(kind):
        os.makedirs(BK_DIR, exist_ok=True)
        name = '%s-%s.db' % (kind, datetime.utcnow().strftime('%Y%m%d-%H%M%S')); dst = os.path.join(BK_DIR, name)
        src = sqlite3.connect(DBPATH); out = sqlite3.connect(dst)
        try: src.backup(out)
        finally: out.close(); src.close()
        return name

    def prune(keep):
        autos = [b for b in backups() if b['name'].startswith('auto-')]
        for b in autos[keep:]:
            try: os.remove(os.path.join(BK_DIR, b['name']))
            except OSError: pass

    state = {'t': 0}
    @app.before_request
    def auto_backup():
        """No background thread on a small host: the first request after the interval makes the copy."""
        if time.time() - state['t'] < 60 or request.path.startswith('/static'): return
        state['t'] = time.time()
        try:
            c = dict(DEF_BK); v = kv('rc_backup', None)
            if isinstance(v, dict): c.update(v)
            if not c['on'] or not os.path.exists(DBPATH): return
            last = backups()
            last_auto = next((b for b in last if b['name'].startswith('auto-')), None)
            if not last_auto or time.time() - last_auto['mtime'] >= c['hours'] * 3600:
                make_backup('auto'); prune(int(c['keep']))
        except Exception: pass   # a failed backup must never break the page

    @app.route('/admin/backups')
    @need('admin')
    def backups_page():
        ensure(); c = dict(DEF_BK); v = kv('rc_backup', None)
        if isinstance(v, dict): c.update(v)
        return render_template('backups.html', me=me(), c=c, rows=backups(), msg=request.args.get('msg'))

    def bk_back(m): return redirect('/admin/backups?msg=' + m)

    @app.post('/admin/backups/save')
    @need('admin')
    def backups_save():
        f = request.form
        kvset('rc_backup', {'on': f.get('on') == '1', 'hours': int(fnum(f.get('hours'), 1, 168, 24)), 'keep': int(fnum(f.get('keep'), 1, 60, 14))})
        return bk_back('Saved')

    @app.post('/admin/backups/now')
    @need('admin')
    def backups_now():
        n = make_backup('manual'); log('backup_made', me()['id'], me()['emp_id'], n); return bk_back('Backup created: ' + n)

    @app.get('/admin/backups/<name>/download')
    @need('admin')
    def backups_dl(name):
        if not BK_RE.match(name) or not os.path.exists(os.path.join(BK_DIR, name)): abort(404)
        return send_file(os.path.join(BK_DIR, name), as_attachment=True, download_name=name)

    @app.post('/admin/backups/<name>/delete')
    @need('admin')
    def backups_del(name):
        if not BK_RE.match(name): abort(404)
        try: os.remove(os.path.join(BK_DIR, name))
        except OSError: pass
        return bk_back('Deleted ' + name)

    @app.post('/admin/backups/<name>/restore')
    @need('admin')
    def backups_restore(name):
        p = os.path.join(BK_DIR, name)
        if not BK_RE.match(name) or not os.path.exists(p): abort(404)
        u = me(); make_backup('pre')            # safety copy of what is there right now
        try:
            if 'db' in g: g.db.close(); g.pop('db')
            s = sqlite3.connect(p); d = sqlite3.connect(DBPATH)
            try: s.backup(d)
            finally: d.close(); s.close()
            app.config['INIT_DB']()
        except Exception as e: return bk_back('Restore failed: ' + str(e))
        try: log('backup_restored', None, u['emp_id'], name)
        except Exception: pass
        return bk_back('Restored ' + name + ' (a safety copy "pre-" was made first)')

    # ================================================================ accounts: expenses, closing, profit
    def utc_range(day, tz):
        a = datetime.strptime(day, '%Y-%m-%d') + timedelta(minutes=tz)
        return a.strftime('%Y-%m-%d %H:%M:%S'), (a + timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')

    def parse_day(s, default):
        try: datetime.strptime(s or '', '%Y-%m-%d'); return s
        except ValueError: return default

    def qs(**k): return '&'.join('%s=%s' % (a, b) for a, b in k.items() if b not in (None, ''))

    def sales_for(a, b, cur):
        rows = db().execute('SELECT pay, COUNT(*) n, SUM(total) s FROM bills WHERE created_at>=? AND created_at<? AND cur=? GROUP BY pay', (a, b, cur)).fetchall()
        return {(r['pay'] or 'cash'): (r['n'], round(r['s'] or 0, 2)) for r in rows}

    @app.route('/accounts')
    @need('admin', 'manager')
    def accounts():
        ensure(); today = datetime.utcnow().strftime('%Y-%m-%d')
        try: tz = int(request.args.get('tz', 0))
        except ValueError: tz = 0
        tz = max(-840, min(840, tz))
        local_today = (datetime.utcnow() - timedelta(minutes=tz)).strftime('%Y-%m-%d')
        day = parse_day(request.args.get('day'), local_today)
        cur = request.args.get('cur') if request.args.get('cur') in CURS else CURS[0]
        a, b = utc_range(day, tz); d = db()
        sales = sales_for(a, b, cur); total_sales = round(sum(v[1] for v in sales.values()), 2); bills_n = sum(v[0] for v in sales.values())
        cash_sales = sales.get('cash', (0, 0))[1]
        tips = d.execute("SELECT COALESCE(SUM(tip),0) t FROM payments WHERE created_at>=? AND created_at<? AND cur=? AND method='cash'", (a, b, cur)).fetchone()['t']
        tips_all = d.execute("SELECT COALESCE(SUM(tip),0) t FROM payments WHERE created_at>=? AND created_at<? AND cur=?", (a, b, cur)).fetchone()['t']
        exps = d.execute('SELECT e.*, u.name uname FROM expenses e LEFT JOIN users u ON u.id=e.user_id WHERE day=? AND cur=? ORDER BY e.id DESC', (day, cur)).fetchall()
        exp_total = round(sum(e['amount'] for e in exps), 2); exp_drawer = round(sum(e['amount'] for e in exps if e['drawer']), 2)
        cl = d.execute('SELECT * FROM closings WHERE day=? AND cur=?', (day, cur)).fetchone()
        hist = d.execute('SELECT * FROM closings WHERE cur=? ORDER BY day DESC LIMIT 31', (cur,)).fetchall()
        # profit range
        mfirst = (datetime.utcnow() - timedelta(minutes=tz)).replace(day=1).strftime('%Y-%m-%d')
        pf = parse_day(request.args.get('pf'), mfirst); pt = parse_day(request.args.get('pt'), local_today)
        if pt < pf: pf, pt = pt, pf
        if (datetime.strptime(pt, '%Y-%m-%d') - datetime.strptime(pf, '%Y-%m-%d')).days > 92: pf = (datetime.strptime(pt, '%Y-%m-%d') - timedelta(days=92)).strftime('%Y-%m-%d')
        ra, _ = utc_range(pf, tz); _, rb = utc_range(pt, tz)
        per = {}
        for r in d.execute('SELECT created_at, total FROM bills WHERE created_at>=? AND created_at<? AND cur=?', (ra, rb, cur)):
            k = (datetime.strptime(r['created_at'], '%Y-%m-%d %H:%M:%S') - timedelta(minutes=tz)).strftime('%Y-%m-%d'); e = per.setdefault(k, [0, 0.0, 0.0]); e[0] += 1; e[1] += r['total']
        bycat = {}
        for r in d.execute('SELECT day, category, amount FROM expenses WHERE day>=? AND day<=? AND cur=?', (pf, pt, cur)):
            e = per.setdefault(r['day'], [0, 0.0, 0.0]); e[2] += r['amount']; bycat[r['category']] = bycat.get(r['category'], 0) + r['amount']
        days = [{'day': k, 'n': v[0], 'sales': round(v[1], 2), 'exp': round(v[2], 2), 'profit': round(v[1] - v[2], 2)} for k, v in sorted(per.items(), reverse=True)]
        P = {'sales': round(sum(x['sales'] for x in days), 2), 'exp': round(sum(x['exp'] for x in days), 2), 'n': sum(x['n'] for x in days)}
        P['profit'] = round(P['sales'] - P['exp'], 2); P['avg'] = round(P['sales'] / P['n'], 2) if P['n'] else 0
        P['margin'] = round(P['profit'] * 100 / P['sales'], 1) if P['sales'] else 0
        cats = dict(EXP_CATS)
        return render_template('accounts.html', me=me(), day=day, tz=tz, cur=cur, curs=CURS, sales=sales, total_sales=total_sales, bills_n=bills_n, cash_sales=cash_sales,
                               tips=round(tips, 2), tips_all=round(tips_all, 2), exps=exps, exp_total=exp_total, exp_drawer=exp_drawer, cl=cl, hist=hist, cats=EXP_CATS, catname=cats,
                               pf=pf, pt=pt, P=P, days=days, bycat=sorted(bycat.items(), key=lambda x: -x[1]), msg=request.args.get('msg'), is_admin=me()['role'] == 'admin')

    def acc_back(f, msg=''):
        return redirect('/accounts?' + qs(day=f.get('day'), tz=f.get('tz'), cur=f.get('cur'), pf=f.get('pf'), pt=f.get('pt'), msg=msg))

    @app.post('/accounts/expense')
    @need('admin', 'manager')
    def exp_add():
        ensure(); f = request.form; cur = f.get('cur') if f.get('cur') in CURS else CURS[0]; day = parse_day(f.get('day'), '')
        amt = fnum(f.get('amount'), 0, 1e9); cat = f.get('category') if f.get('category') in CAT_KEYS else 'other'
        if not day or amt <= 0: return acc_back(f, 'Enter a valid amount')
        db().execute('INSERT INTO expenses(day,cur,category,note,amount,drawer,user_id) VALUES(?,?,?,?,?,?,?)', (day, cur, cat, (f.get('note') or '')[:120], round(amt, 2), 1 if f.get('drawer') == '1' else 0, me()['id']))
        db().commit(); log('expense_added', me()['id'], me()['emp_id'], '%s %s %.2f' % (cat, cur, amt)); return acc_back(f, 'Expense added')

    @app.post('/accounts/expense/<int:i>/delete')
    @need('admin')
    def exp_del(i):
        db().execute('DELETE FROM expenses WHERE id=?', (i,)); db().commit(); log('expense_deleted', me()['id'], me()['emp_id'], str(i)); return acc_back(request.form, 'Deleted')

    @app.post('/accounts/close')
    @need('admin', 'manager')
    def close_day():
        ensure(); f = request.form; cur = f.get('cur') if f.get('cur') in CURS else CURS[0]; day = parse_day(f.get('day'), '')
        try: tz = max(-840, min(840, int(f.get('tz', 0))))
        except ValueError: tz = 0
        if not day or f.get('counted', '').strip() == '': return acc_back(f, 'Enter the counted cash')
        a, b = utc_range(day, tz); d = db()
        cash_sales = sales_for(a, b, cur).get('cash', (0, 0))[1]
        tips = d.execute("SELECT COALESCE(SUM(tip),0) t FROM payments WHERE created_at>=? AND created_at<? AND cur=? AND method='cash'", (a, b, cur)).fetchone()['t']
        ex = d.execute('SELECT COALESCE(SUM(amount),0) s FROM expenses WHERE day=? AND cur=? AND drawer=1', (day, cur)).fetchone()['s']
        opening = fnum(f.get('opening'), 0, 1e9); counted = fnum(f.get('counted'), 0, 1e9)
        expected = round(opening + cash_sales + tips - ex, 2)
        d.execute("""INSERT INTO closings(day,cur,opening,cash_sales,tips,expenses,expected,counted,diff,note,user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(day,cur) DO UPDATE SET opening=excluded.opening,cash_sales=excluded.cash_sales,tips=excluded.tips,expenses=excluded.expenses,expected=excluded.expected,
                     counted=excluded.counted,diff=excluded.diff,note=excluded.note,user_id=excluded.user_id,created_at=datetime('now')""",
                  (day, cur, opening, cash_sales, round(tips, 2), round(ex, 2), expected, counted, round(counted - expected, 2), (f.get('note') or '')[:200], me()['id']))
        d.commit(); log('day_closed', me()['id'], me()['emp_id'], '%s %s diff %.2f' % (day, cur, counted - expected)); return acc_back(f, 'Day closed')

    # ================================================================ coupons + loyalty
    def loy_cfg():
        c = dict(DEF_LOY); v = kv('rc_loyalty', None)
        if isinstance(v, dict): c.update({k: v[k] for k in DEF_LOY if k in v})
        return c

    def points(e, c=None):
        c = c or loy_cfg()
        if not c['on'] or c['earn_per'] <= 0: return None
        return int(e.get('amt', 0) // c['earn_per']) - int(e.get('redeemed', 0))
    app.config['LOY_POINTS'] = points

    def coupon_check(code, sub):
        code = re.sub(r'[^A-Za-z0-9_-]', '', str(code or ''))[:30].upper()
        r = db().execute('SELECT * FROM coupons WHERE code=?', (code,)).fetchone()
        if not r or not r['active']: return None, 'Invalid code / কোড ঠিক নয়'
        if r['valid_to'] and r['valid_to'] < datetime.utcnow().strftime('%Y-%m-%d'): return None, 'Expired / মেয়াদ শেষ'
        if r['max_uses'] and r['used'] >= r['max_uses']: return None, 'Fully used / সীমা শেষ'
        if sub < r['min_total']: return None, 'Minimum bill %.0f / ন্যূনতম বিল %.0f' % (r['min_total'], r['min_total'])
        return r, ''

    @app.post('/api/coupon/check')
    @need('admin', 'manager', 'employee', api=True)
    def api_coupon():
        ensure(); j = request.get_json(silent=True) or {}
        r, msg = coupon_check(j.get('code'), fnum(j.get('sub')))
        if not r: return jsonify(ok=0, msg=msg)
        return jsonify(ok=1, code=r['code'], kind=r['kind'], value=r['value'])

    @app.get('/api/loyalty/lookup')
    @need('admin', 'manager', 'employee', api=True)
    def api_loy():
        ensure(); c = loy_cfg(); q = (request.args.get('q') or '').strip()[:80]
        if not c['on'] or len(q) < 4: return jsonify(on=bool(c['on']), found=0)
        rows = app.config['CUST_ROWS'](); np = app.config['NORM_PHONE']
        ph = np(q); key = ph or re.sub(r'\s+', ' ', q).lower()
        e = rows.get(key) or (rows.get(np(q)) if ph else None)
        if not e: return jsonify(on=True, found=0)
        p = points(e, c)
        return jsonify(on=True, found=1, name=e['name'] or e['phone'], visits=e['visits'], spent=e['spent'], points=p, redeem_pts=c['redeem_pts'], kind=c['kind'], value=c['value'], can=1 if p >= c['redeem_pts'] else 0)

    def find_cust(cust):
        rows = app.config['CUST_ROWS'](); np = app.config['NORM_PHONE']; cu = str(cust or '')
        ph = np(cu); name = re.sub(r'\+?\d[\d\s-]{6,}\d', '', cu).strip(' ·-,:')
        return rows.get(ph or name.lower())

    def price(sub, coupon='', redeem=False, cust=''):
        """One place that turns a coupon code or a points redemption into a discount (used by the Floor payment)."""
        ensure(); out = {'disc': 0.0, 'dtype': 'amt', 'dval': 0.0, 'coupon': '', 'redeem': 0, 'err': ''}
        code = re.sub(r'[^A-Za-z0-9_-]', '', str(coupon or ''))[:30].upper()
        if code and redeem: out['err'] = 'Use either a coupon or points, not both'; return out
        if code:
            r, msg = coupon_check(code, sub)
            if not r: out['err'] = 'Coupon: ' + msg; return out
            kind, val = r['kind'], r['value']; out['coupon'] = r['code']
        elif redeem:
            c = loy_cfg(); e = find_cust(cust)
            if not c['on'] or not e or points(e, c) < c['redeem_pts']: out['err'] = 'Not enough loyalty points'; return out
            kind, val = c['kind'], c['value']; out['redeem'] = int(c['redeem_pts'])
        else: return out
        d = sub * val / 100 if kind == 'pct' else val
        out.update(disc=round(min(max(d, 0), sub), 2), dtype=kind, dval=val); return out
    app.config['PRICE'] = price; app.config['COUPON_CHECK'] = coupon_check; app.config['OPS_ENSURE'] = ensure
    app.config['LOY_CFG'] = loy_cfg; app.config['FIND_CUST'] = find_cust

    def settle_bill(b, cust_balance_ok=True):
        """Called from api_bill before saving: checks the redemption / coupon. Returns an error string or ''."""
        ensure()
        red = int(fnum(b.get('redeem'), 0, 100000)); code = re.sub(r'[^A-Za-z0-9_-]', '', str(b.get('coupon') or ''))[:30].upper()
        if red:
            c = loy_cfg(); rows = app.config['CUST_ROWS'](); np = app.config['NORM_PHONE']; cu = str(b.get('cust') or '')
            ph = np(cu); name = re.sub(r'\+?\d[\d\s-]{6,}\d', '', cu).strip(' ·-,:'); e = rows.get(ph or name.lower())
            if not c['on'] or not e or points(e, c) < red: return 'not enough loyalty points'
        if code:
            r, msg = coupon_check(code, fnum(b.get('sub')))
            if not r: return 'coupon: ' + msg
        return ''
    app.config['SETTLE_BILL'] = settle_bill

    def count_coupon(code):
        code = re.sub(r'[^A-Za-z0-9_-]', '', str(code or ''))[:30].upper()
        if code: db().execute('UPDATE coupons SET used=used+1 WHERE code=?', (code,)); db().commit()
    app.config['COUNT_COUPON'] = count_coupon

    @app.route('/admin/coupons')
    @need('admin')
    def coupons_page():
        ensure()
        return render_template('coupons.html', me=me(), rows=db().execute('SELECT * FROM coupons ORDER BY id DESC').fetchall(), L=loy_cfg(), curs=CURS, msg=request.args.get('msg'))

    def cp_back(m): return redirect('/admin/coupons?msg=' + m)

    @app.post('/admin/coupons/create')
    @need('admin')
    def coupon_create():
        ensure(); f = request.form; code = re.sub(r'[^A-Za-z0-9_-]', '', f.get('code', ''))[:30].upper(); kind = 'pct' if f.get('kind') == 'pct' else 'amt'
        val = fnum(f.get('value'), 0, 1e9)
        if len(code) < 3 or val <= 0 or (kind == 'pct' and val > 100): return cp_back('Invalid input (code 3+ chars, value > 0, percent max 100)')
        vt = parse_day(f.get('valid_to'), '')
        try:
            db().execute('INSERT INTO coupons(code,kind,value,min_total,max_uses,valid_to) VALUES(?,?,?,?,?,?)', (code, kind, val, fnum(f.get('min_total'), 0, 1e9), int(fnum(f.get('max_uses'), 0, 1e7)), vt or None)); db().commit()
        except sqlite3.IntegrityError: return cp_back('That code already exists')
        log('coupon_created', me()['id'], me()['emp_id'], code); return cp_back('Created ' + code)

    @app.post('/admin/coupons/<int:i>/<act>')
    @need('admin')
    def coupon_act(i, act):
        if act == 'toggle': db().execute('UPDATE coupons SET active=1-active WHERE id=?', (i,))
        elif act == 'delete': db().execute('DELETE FROM coupons WHERE id=?', (i,))
        else: abort(404)
        db().commit(); return cp_back('Done')

    @app.post('/admin/loyalty/save')
    @need('admin')
    def loyalty_save():
        f = request.form
        kvset('rc_loyalty', {'on': f.get('on') == '1', 'earn_per': max(1.0, fnum(f.get('earn_per'), 0, 1e9, 100)), 'redeem_pts': int(fnum(f.get('redeem_pts'), 1, 1e6, 10)),
                             'kind': 'pct' if f.get('kind') == 'pct' else 'amt', 'value': min(fnum(f.get('value'), 0, 1e9, 50), 100) if f.get('kind') == 'pct' else fnum(f.get('value'), 0, 1e9, 50)})
        return cp_back('Loyalty settings saved')
