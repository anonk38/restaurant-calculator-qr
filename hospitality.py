"""Tables, QR menu, self-order, kitchen display, waiter call, split & pay, guest zone and reviews.

Plugged into app.py with two lines at the bottom:
    import hospitality; hospitality.init(app, db, need, me, log, CURS)
Everything lives here so app.py stays small. Tables are created in schema.sql (init_db() makes them on start).
"""
import json, re, os, secrets, sqlite3, time
from flask import request, jsonify, render_template, redirect, abort
from markupsafe import Markup
from hospitality_defaults import DEFAULT_MENU, EN_NAMES

BASE = os.path.dirname(os.path.abspath(__file__))
DEF_SET = {'name': 'আমার রেস্টুরেন্ট', 'vat': 0, 'svc': 0, 'cur': 'BDT', 'lang': 'bn', 'num': 'auto', 'theme': 'dark'}
DEF_GUEST = {'wifi_name': '', 'wifi_pass': '', 'welcome': '', 'goal': 500, 'reward': 'Free dessert',
             'pts_order': 20, 'pts_review': 50, 'pts_win': 10, 'games': 1}
ACTIVE = "status!='cancelled' AND NOT (paid=1 AND status='served')"   # an order stays on the floor until it is served, even when already paid at the counter
STATUS_NEXT = {'new': ('cooking', 'cancelled'), 'cooking': ('ready', 'cancelled'), 'ready': ('served', 'cancelled')}
METHODS = {'BDT': ('cash', 'bkash', 'nagad', 'card'), 'USD': ('cash', 'card', 'wallet'), 'GBP': ('cash', 'card', 'wallet')}
_hits = {}
AUTO_MINS = (1, 2, 3, 5, 10, 15)


def r2(x): return round(float(x) + 0.0, 2)


def init(app, db, need, me, log, CURS):
    def ensure():
        """Older backups do not have the new tables: create them on demand."""
        if db().execute("SELECT 1 FROM sqlite_master WHERE name='dtables'").fetchone() is None:
            db().executescript(open(os.path.join(BASE, 'schema.sql')).read()); db().commit()
        cols = {r[1] for r in db().execute('PRAGMA table_info(orders)')}
        for col, ddl in (('dev', 'TEXT'), ('hold', 'INTEGER NOT NULL DEFAULT 0'), ('cust', 'TEXT')):
            if col not in cols:
                try: db().execute('ALTER TABLE orders ADD COLUMN %s %s' % (col, ddl)); db().commit()
                except sqlite3.OperationalError: pass  # another worker added it first
        if 'meta' not in {r[1] for r in db().execute('PRAGMA table_info(calls)')}:
            try: db().execute('ALTER TABLE calls ADD COLUMN meta TEXT'); db().commit()
            except sqlite3.OperationalError: pass

    def kv(key, default):
        r = db().execute('SELECT value FROM kv WHERE key=?', (key,)).fetchone()
        try: return json.loads(r['value']) if r else default
        except ValueError: return default

    def settings():
        s = dict(DEF_SET); v = kv('rc_settings', None)
        if isinstance(v, dict): s.update({k: v[k] for k in DEF_SET if k in v})
        if s['cur'] not in CURS: s['cur'] = 'BDT'
        return s

    def gsettings():
        g = dict(DEF_GUEST); v = kv('rc_guest', None)
        if isinstance(v, dict): g.update({k: v[k] for k in DEF_GUEST if k in v})
        return g

    def menu():
        m = kv('rc_menu', None)
        return m if isinstance(m, list) and m else DEFAULT_MENU

    def ratelimit(key, n, sec):
        now = time.time(); q = [t for t in _hits.get(key, []) if now - t < sec]
        if len(q) >= n: _hits[key] = q; return False
        q.append(now); _hits[key] = q
        if len(_hits) > 5000: _hits.clear()
        return True

    def ip():
        return (request.headers.get('X-Forwarded-For') or request.remote_addr or '').split(',')[0].strip()

    def table_by_token(tok):
        ensure()
        return db().execute('SELECT * FROM dtables WHERE token=? AND active=1', (tok[:40],)).fetchone()

    def order_json(r):
        return {'id': r['id'], 'tid': r['tid'], 'status': r['status'], 'items': json.loads(r['items']), 'total': r['total'],
                'note': r['note'] or '', 'paid': r['paid'], 'hold': r['hold'], 'cust': (r['cust'] if 'cust' in r.keys() else '') or '', 'ago': r['ago'], 'uago': r['uago']}

    AGO = "CAST(strftime('%s','now') AS INTEGER)-CAST(strftime('%s',{c}) AS INTEGER)"
    ORD_SEL = 'SELECT *, ' + AGO.format(c='created_at') + ' ago, ' + AGO.format(c='updated_at') + ' uago FROM orders '

    # ------------------------------------------------------------------ auto-send timer
    def auto_settings():
        a = kv('rc_auto', None) or {}
        try: mins = int(a.get('min', 5))
        except (TypeError, ValueError): mins = 5
        return {'on': bool(a.get('on')), 'min': mins if mins in AUTO_MINS else 5}

    def auto_confirm():
        """If the manager turned the timer on: orders nobody confirmed in time go to the kitchen by themselves.
        Runs whenever any page polls (guests, floor, kitchen), so no background job is needed."""
        a = auto_settings()
        if not a['on']: return
        ensure(); cut = '-%d minutes' % a['min']
        rows = db().execute("SELECT o.id, t.label FROM orders o JOIN dtables t ON t.id=o.tid WHERE o.status='new' AND o.hold=0 AND o.created_at<=datetime('now',?)", (cut,)).fetchall()
        for r in rows:
            n = db().execute("UPDATE orders SET status='cooking',updated_at=datetime('now') WHERE id=? AND status='new'", (r['id'],)).rowcount
            if n: db().commit(); log('order_auto', None, None, '%s order #%d sent to kitchen automatically' % (r['label'], r['id']))

    @app.post('/api/floor/auto')
    @need('admin', 'manager', api=True)
    def floor_auto():
        j = request.get_json(silent=True) or {}
        try: mins = int(j.get('min'))
        except (TypeError, ValueError): mins = 5
        a = {'on': bool(j.get('on')), 'min': mins if mins in AUTO_MINS else 5}
        db().execute('INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('rc_auto', json.dumps(a))); db().commit()
        u = me(); log('auto_timer', u['id'], u['emp_id'], 'on, %d min' % a['min'] if a['on'] else 'off')
        return jsonify(ok=1, auto=a)

    # ------------------------------------------------------------------ kitchen portal (kitchen staff only see this)
    @app.route('/kitchen')
    @need('kitchen', 'manager', 'admin')
    def kitchen_page():
        ensure(); return render_template('kitchen.html', me=me(), name=settings()['name'])

    @app.get('/api/kitchen/state')
    @need('kitchen', 'manager', 'admin', api=True)
    def kitchen_state():
        ensure(); auto_confirm()
        if me()['role'] == 'kitchen':   # lets the billing screen tell staff whether a kitchen screen is really watching
            try:
                now = int(time.time()); seen = kv('rc_kseen', None) or {}
                if now - int(seen.get('t', 0)) >= 5 or bool(seen.get('snd')) != (request.args.get('snd') == '1'):
                    db().execute('INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('rc_kseen', json.dumps({'t': now, 'snd': request.args.get('snd') == '1'}))); db().commit()
            except Exception: pass
        rows = db().execute(ORD_SEL.replace('FROM orders', 'FROM orders') + "WHERE status IN('cooking','ready') ORDER BY updated_at, id").fetchall()
        lab = {t['id']: t['label'] for t in db().execute('SELECT id,label FROM dtables')}
        return jsonify(orders=[dict(order_json(o), tlabel=lab.get(o['tid'], '?')) for o in rows])

    @app.post('/api/kitchen/order/<int:oid>/ready')
    @need('kitchen', 'manager', 'admin', api=True)
    def kitchen_ready(oid):
        ensure(); u = me()
        n = db().execute("UPDATE orders SET status='ready',updated_at=datetime('now') WHERE id=? AND status='cooking'", (oid,)).rowcount; db().commit()
        if not n: return jsonify(error='not allowed'), 400
        log('order_ready', u['id'], u['emp_id'], 'order #%d' % oid)
        return jsonify(ok=1)

    # ------------------------------------------------------------------ guest (public, no login)
    @app.route('/t/<tok>')
    def guest_page(tok):
        t = table_by_token(tok)
        if not t: abort(404)
        s = settings(); g = gsettings()
        data = {'token': tok, 'table': t['label'], 'set': s, 'menu': menu(), 'en': EN_NAMES, 'g': g}
        js = json.dumps(data, ensure_ascii=False).replace('</', '<\\/')
        return render_template('guest.html', data=Markup(js), name=s['name'], label=t['label'], lang=s['lang'], theme=s['theme'])

    @app.get('/api/g/<tok>/state')
    def guest_state(tok):
        t = table_by_token(tok)
        if not t: return jsonify(error='unknown table'), 404
        auto_confirm()
        dev = clean_dev(request.args.get('dev'))
        # each phone only sees its own orders; paid orders disappear 60 minutes after the bill
        rows = db().execute(ORD_SEL + 'WHERE tid=? AND dev=? AND status!=\'cancelled\' AND '
                            '(paid=0 OR updated_at>datetime(\'now\',\'-60 minutes\')) ORDER BY id', (t['id'], dev or '-')).fetchall()
        tt = db().execute("SELECT COALESCE(SUM(total),0) s, COUNT(*) n FROM orders WHERE tid=? AND paid=0 AND status!='cancelled'", (t['id'],)).fetchone()
        calls = {r['kind'] for r in db().execute('SELECT kind FROM calls WHERE tid=? AND done=0', (t['id'],))}
        return jsonify(orders=[order_json(r) for r in rows], table_sub=r2(tt['s']), table_n=tt['n'], waiter='waiter' in calls, bill='bill' in calls)

    def clean_dev(v):
        v = str(v or '')
        return v if 8 <= len(v) <= 64 and all(c.isalnum() or c in '-_' for c in v) else ''

    def json_body():
        if not request.is_json: abort(415)
        return request.get_json(silent=True) or {}

    @app.post('/api/g/<tok>/order')
    def guest_order(tok):
        t = table_by_token(tok); j = json_body()
        if not t: return jsonify(error='unknown table'), 404
        if not ratelimit('o:' + ip(), 12, 600): return jsonify(error='too many requests'), 429
        dev = clean_dev(j.get('dev'))
        if not dev: return jsonify(error='please reload the page'), 400
        raw = j.get('items')
        if not isinstance(raw, list) or not raw or len(raw) > 40: return jsonify(error='empty order'), 400
        by_id = {m.get('id'): m for m in menu() if isinstance(m, dict)}
        items, total = [], 0.0
        for x in raw:
            if not isinstance(x, dict): continue
            m = by_id.get(x.get('id'))
            try: q = int(x.get('qty'))
            except (TypeError, ValueError): q = 0
            if not m or not 1 <= q <= 20: return jsonify(error='bad item'), 400
            p = float(m.get('price') or 0)
            items.append({'id': m['id'], 'n': str(m.get('name', ''))[:100], 'c': str(m.get('cat', ''))[:60], 'p': p, 'q': q}); total += p * q
        if db().execute("SELECT COUNT(*) c FROM orders WHERE tid=? AND status='new'", (t['id'],)).fetchone()['c'] >= 5:
            return jsonify(error='please wait: the staff must confirm your earlier orders first'), 429
        # an empty table (nothing confirmed and unpaid) must always be confirmed by a person: the auto-send timer skips such orders
        hold = 0 if db().execute("SELECT 1 FROM orders WHERE tid=? AND paid=0 AND status IN('cooking','ready','served')", (t['id'],)).fetchone() else 1
        cur = db().execute('INSERT INTO orders(tid,items,total,note,dev,hold) VALUES(?,?,?,?,?,?)', (t['id'], json.dumps(items, ensure_ascii=False), r2(total), str(j.get('note') or '')[:200], dev, hold))
        db().commit(); log('guest_order', None, None, '%s order #%d %.2f' % (t['label'], cur.lastrowid, total))
        return jsonify(ok=1, id=cur.lastrowid, total=r2(total))

    @app.post('/api/g/<tok>/order/<int:oid>/cancel')
    def guest_order_cancel(tok, oid):
        t = table_by_token(tok); j = json_body()
        if not t: return jsonify(error='unknown table'), 404
        n = db().execute("UPDATE orders SET status='cancelled',updated_at=datetime('now') WHERE id=? AND tid=? AND dev=? AND status='new'", (oid, t['id'], clean_dev(j.get('dev')) or '-')).rowcount
        db().commit()
        return jsonify(ok=1) if n else (jsonify(error='already confirmed: ask the staff'), 409)

    @app.post('/api/g/<tok>/coupon')
    def guest_coupon(tok):
        t = table_by_token(tok); j = json_body()
        if not t: return jsonify(error='unknown table'), 404
        if not ratelimit('cpn:%s' % ip(), 12, 300): return jsonify(error='too many tries, wait a few minutes'), 429
        app.config['OPS_ENSURE']()
        sub = db().execute("SELECT COALESCE(SUM(total),0) s FROM orders WHERE tid=? AND paid=0 AND status!='cancelled'", (t['id'],)).fetchone()['s']
        r, msg = app.config['COUPON_CHECK'](j.get('code'), sub)
        if not r: return jsonify(ok=0, msg=msg)
        return jsonify(ok=1, code=r['code'], kind=r['kind'], value=r['value'])

    @app.post('/api/g/<tok>/points')
    def guest_points(tok):
        """Only a points number comes back (no name, no history), and only for a phone the guest typed."""
        t = table_by_token(tok); j = json_body()
        if not t: return jsonify(error='unknown table'), 404
        if not ratelimit('pts:%s' % ip(), 12, 300): return jsonify(error='too many tries, wait a few minutes'), 429
        app.config['OPS_ENSURE'](); c = app.config['LOY_CFG']()
        ph = norm_phone(str(j.get('phone') or ''))
        e = app.config['CUST_ROWS']().get(ph) if (c['on'] and ph) else None
        if not e: return jsonify(on=bool(c['on']), found=0)
        p = app.config['LOY_POINTS'](e, c)
        return jsonify(on=True, found=1, points=p, redeem_pts=c['redeem_pts'], kind=c['kind'], value=c['value'], can=1 if p >= c['redeem_pts'] else 0)

    @app.post('/api/g/<tok>/call')
    def guest_call(tok):
        t = table_by_token(tok); j = json_body()
        if not t: return jsonify(error='unknown table'), 404
        kind = j.get('kind')
        if kind not in ('waiter', 'bill'): return jsonify(error='bad kind'), 400
        if j.get('cancel'):
            db().execute("UPDATE calls SET done=1,done_at=datetime('now') WHERE tid=? AND kind=? AND done=0", (t['id'], kind)); db().commit(); return jsonify(ok=1)
        if not ratelimit('c:%s:%s' % (t['id'], ip()), 6, 300): return jsonify(error='too many requests'), 429
        meta = None
        if kind == 'bill':   # what the guest chose on the phone: staff do not have to ask again
            try: n = max(1, min(30, int(j.get('split') or 1))); tp = max(0, min(50, float(j.get('tip_pct') or 0)))
            except (TypeError, ValueError): n, tp = 1, 0
            cp = re.sub(r'[^A-Za-z0-9_-]', '', str(j.get('coupon') or ''))[:30].upper()
            meta = json.dumps({'split': n, 'tip_pct': tp, 'coupon': cp, 'redeem': bool(j.get('redeem')) and not cp, 'name': re.sub(r'[<>]', '', str(j.get('name') or ''))[:60].strip(),
                               'phone': re.sub(r'[^0-9+ -]', '', str(j.get('phone') or ''))[:20].strip()}, ensure_ascii=False)
        if not db().execute('SELECT 1 FROM calls WHERE tid=? AND kind=? AND done=0', (t['id'], kind)).fetchone():
            db().execute('INSERT INTO calls(tid,kind,meta) VALUES(?,?,?)', (t['id'], kind, meta)); db().commit()
        elif meta:
            db().execute('UPDATE calls SET meta=? WHERE tid=? AND kind=? AND done=0', (meta, t['id'], kind)); db().commit()
        return jsonify(ok=1)

    @app.post('/api/g/<tok>/review')
    def guest_review(tok):
        t = table_by_token(tok); j = json_body()
        if not t: return jsonify(error='unknown table'), 404
        try: rating = int(j.get('rating'))
        except (TypeError, ValueError): rating = 0
        if not 1 <= rating <= 5: return jsonify(error='bad rating'), 400
        if db().execute("SELECT COUNT(*) c FROM reviews WHERE tid=? AND created_at>datetime('now','-1 hour')", (t['id'],)).fetchone()['c'] >= 3:
            return jsonify(error='thank you, you already reviewed'), 429
        db().execute('INSERT INTO reviews(tid,tlabel,rating,comment) VALUES(?,?,?,?)', (t['id'], t['label'], rating, str(j.get('comment') or '').strip()[:300])); db().commit()
        return jsonify(ok=1)

    # ------------------------------------------------------------------ staff: floor / kitchen / pay
    @app.route('/floor')
    @need('admin', 'manager')
    def floor_page():
        ensure(); u = me()
        return render_template('floor.html', me=u)

    def table_status(open_orders, calls):
        if 'bill' in calls: return 'bill'
        if 'waiter' in calls: return 'call'
        st = {o['status'] for o in open_orders}
        for k in ('new', 'ready', 'cooking', 'served'):
            if k in st: return k
        return 'free'

    @app.get('/api/floor/state')
    @need('admin', 'manager', api=True)
    def floor_state():
        ensure(); auto_confirm(); d = db(); s = settings()
        tabs = d.execute('SELECT * FROM dtables WHERE active=1 ORDER BY length(label), label').fetchall()
        orders = d.execute(ORD_SEL + "WHERE %s ORDER BY id" % ACTIVE).fetchall()
        calls = d.execute('SELECT *, ' + AGO.format(c='created_at') + ' ago FROM calls WHERE done=0 ORDER BY id').fetchall()
        lab = {t['id']: t['label'] for t in tabs}
        out_t = []
        for t in tabs:
            oo = [o for o in orders if o['tid'] == t['id']]; cc = [c for c in calls if c['tid'] == t['id']]
            out_t.append({'id': t['id'], 'label': t['label'], 'seats': t['seats'], 'status': table_status(oo, {c['kind'] for c in cc}),
                          'due': r2(sum(o['total'] for o in oo if o['status'] != 'new' and not o['paid'])), 'n': len(oo),
                          'paid_all': bool(oo) and all(o['paid'] for o in oo), 'cust': next((o['cust'] for o in reversed(oo) if o['cust']), '')})
        return jsonify(tables=out_t, settings=s, methods=METHODS[s['cur']], cur=s['cur'], auto=auto_settings(), role=me()['role'],
                       orders=[dict(order_json(o), tlabel=lab.get(o['tid'], '?')) for o in orders if o['tid'] in lab],
                       calls=[{'id': c['id'], 'tid': c['tid'], 'tlabel': lab.get(c['tid'], '?'), 'kind': c['kind'], 'ago': c['ago'], 'meta': json.loads(c['meta']) if c['meta'] else None} for c in calls if c['tid'] in lab])

    @app.post('/api/floor/order/<int:oid>/status')
    @need('admin', 'manager', api=True)
    def floor_order_status(oid):
        ensure(); u = me(); new = (request.get_json(silent=True) or {}).get('status')
        o = db().execute('SELECT o.*, t.label FROM orders o JOIN dtables t ON t.id=o.tid WHERE o.id=?', (oid,)).fetchone()
        if not o or new not in STATUS_NEXT.get(o['status'], ()): return jsonify(error='not allowed'), 400
        if new == 'cancelled' and o['paid']: return jsonify(error='this order is already paid: delete the bill first'), 400
        if new == 'cancelled' and o['status'] != 'new' and u['role'] == 'employee': return jsonify(error='only a manager can cancel after cooking started'), 403
        db().execute("UPDATE orders SET status=?,updated_at=datetime('now') WHERE id=?", (new, oid)); db().commit()
        log('order_' + new, u['id'], u['emp_id'], '%s order #%d' % (o['label'], oid))
        return jsonify(ok=1)

    @app.post('/api/floor/call/<int:cid>/done')
    @need('admin', 'manager', api=True)
    def floor_call_done(cid):
        ensure(); db().execute("UPDATE calls SET done=1,done_at=datetime('now') WHERE id=?", (cid,)); db().commit()
        return jsonify(ok=1)

    def shares(total, n):
        cents = int(round(total * 100)); base, rem = divmod(cents, n)
        return [(base + (1 if i < rem else 0)) / 100 for i in range(n)]

    @app.post('/api/floor/pay')
    @need('admin', 'manager', api=True)
    def floor_pay():
        ensure(); u = me(); j = request.get_json(silent=True) or {}; d = db(); s = settings()
        t = d.execute('SELECT * FROM dtables WHERE id=?', (j.get('tid'),)).fetchone()
        if not t: return jsonify(error='unknown table'), 404
        try: n = int(j.get('split') or 1); tip_pct = float(j.get('tip_pct') or 0)
        except (TypeError, ValueError): return jsonify(error='bad input'), 400
        method = j.get('method')
        cust = re.sub(r'[<>]', '', str(j.get('cust') or ''))[:80].strip()
        if not 1 <= n <= 30 or not 0 <= tip_pct <= 50 or method not in METHODS[s['cur']]: return jsonify(error='bad input'), 400
        orders = d.execute("SELECT * FROM orders WHERE tid=? AND paid=0 AND status!='cancelled'", (t['id'],)).fetchall()
        if any(o['status'] == 'new' for o in orders): return jsonify(error='Confirm or reject the new orders first'), 409
        if not orders: return jsonify(error='nothing to pay'), 409
        agg = {}
        for o in orders:
            for i in json.loads(o['items']):
                a = agg.setdefault(i['id'], {'id': i['id'], 'name': i['n'], 'price': i['p'], 'qty': 0}); a['qty'] += i['q']
        its = list(agg.values()); sub = sum(i['price'] * i['qty'] for i in its)
        sp, vp = float(s.get('svc') or 0), float(s.get('vat') or 0)
        pr = {'disc': 0.0, 'dtype': 'amt', 'dval': 0.0, 'coupon': '', 'redeem': 0, 'err': ''}
        if (j.get('coupon') or j.get('redeem')) and app.config.get('PRICE'):
            pr = app.config['PRICE'](sub, j.get('coupon'), bool(j.get('redeem')), cust)
            if pr['err']: return jsonify(error=pr['err']), 409
        after = sub - pr['disc']; svc = after * sp / 100; vat = (after + svc) * vp / 100; total = r2(after + svc + vat)
        tip = r2(after * tip_pct / 100); grand = r2(total + tip)
        cid = 'tbl%d-%s' % (t['id'], secrets.token_hex(5))
        no = d.execute('SELECT COALESCE(MAX(no),0)+1 n FROM bills').fetchone()['n']
        b = {'id': cid, 'no': no, 'date': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()), 'table': t['label'], 'cust': cust or 'QR order', 'items': its,
             'cur': s['cur'], 'dtype': pr['dtype'], 'dval': pr['dval'], 'svcP': sp, 'vatP': vp, 'sub': r2(sub), 'disc': pr['disc'], 'coupon': pr['coupon'], 'redeem': pr['redeem'], 'svc': r2(svc), 'vat': r2(vat), 'total': total,
             'pay': method, 'paid': total, 'change': 0}
        label = '%s (%s) — %s' % (u['name'], u['emp_id'], u['role'])
        try:
            d.execute('INSERT INTO bills(cid,no,user_id,user_label,total,cur,pay,tbl,data) VALUES(?,?,?,?,?,?,?,?,?)', (cid, no, u['id'], label, total, s['cur'], method, t['label'], json.dumps(b)))
            d.execute('UPDATE orders SET paid=1,bill_cid=?,updated_at=datetime(\'now\') WHERE tid=? AND paid=0 AND status!=\'cancelled\'', (cid, t['id']))
            d.execute("UPDATE calls SET done=1,done_at=datetime('now') WHERE tid=? AND kind='bill' AND done=0", (t['id'],))
            d.execute('INSERT INTO payments(bill_cid,tid,tlabel,method,split_n,tip,tip_pct,total,cur,user_id) VALUES(?,?,?,?,?,?,?,?,?,?)', (cid, t['id'], t['label'], method, n, tip, tip_pct, grand, s['cur'], u['id']))
            d.commit()
        except sqlite3.IntegrityError:
            return jsonify(error='duplicate bill'), 409
        if pr['coupon'] and app.config.get('COUNT_COUPON'): app.config['COUNT_COUPON'](pr['coupon'])
        log('bill', u['id'], u['emp_id'], 'bill #%d, %s %.2f (table %s, tip %.2f)' % (no, s['cur'], total, t['label'], tip))
        return jsonify(no=no, total=total, tip=tip, grand=grand, disc=pr['disc'], shares=shares(grand, n), cur=s['cur'])

    # ------------------------------------------------------------------ billing screen: table list + send to kitchen
    @app.get('/api/tables')
    @need('admin', 'manager', 'employee', api=True)
    def api_tables():
        ensure()
        rows = db().execute('SELECT id,label FROM dtables WHERE active=1 ORDER BY length(label), label').fetchall()
        busy = {r['tid'] for r in db().execute("SELECT DISTINCT tid FROM orders WHERE %s" % ACTIVE)}
        return jsonify(tables=[{'label': r['label'], 'busy': r['id'] in busy} for r in rows])

    @app.post('/api/staff/order')
    @need('admin', 'manager', 'employee', api=True)
    def staff_order():
        """An employee typed the order on the billing screen: it goes straight to the kitchen (no guest, no confirmation needed)."""
        ensure(); u = me(); j = request.get_json(silent=True) or {}
        t = db().execute('SELECT * FROM dtables WHERE label=? AND active=1', (str(j.get('table') or '').strip()[:40],)).fetchone()
        if not t: return jsonify(error='pick a table from the list'), 400
        raw = j.get('items')
        if not isinstance(raw, list) or not raw or len(raw) > 60: return jsonify(error='empty order'), 400
        by_id = {m.get('id'): m for m in menu() if isinstance(m, dict)}
        items, total = [], 0.0
        for x in raw:
            if not isinstance(x, dict): continue
            try: q = int(x.get('qty')); p = float(x.get('price') or 0)
            except (TypeError, ValueError): return jsonify(error='bad item'), 400
            if not 1 <= q <= 99 or p < 0: return jsonify(error='bad item'), 400
            m = by_id.get(x.get('id')) or {}
            items.append({'id': str(x.get('id', ''))[:30], 'n': str(x.get('name', ''))[:100], 'c': str(m.get('cat') or x.get('cat') or '')[:60], 'p': p, 'q': q}); total += p * q
        if not items: return jsonify(error='empty order'), 400
        cur = db().execute("INSERT INTO orders(tid,status,items,total,note,dev,hold,cust) VALUES(?,'cooking',?,?,?,'staff',0,?)", (t['id'], json.dumps(items, ensure_ascii=False), r2(total), str(j.get('note') or '')[:200], re.sub(r'[<>]', '', str(j.get('cust') or ''))[:80].strip()))
        db().commit(); log('staff_order', u['id'], u['emp_id'], '%s order #%d %.2f' % (t['label'], cur.lastrowid, total))
        seen = kv('rc_kseen', None) or {}; online = time.time() - int(seen.get('t', 0)) <= 20
        return jsonify(ok=1, id=cur.lastrowid, kitchen=bool(online), sound=bool(online and seen.get('snd')))

    def link_staff_orders(dbc, ids, cid, cust=''):
        """The bill saved on the billing screen already covers the orders sent to the kitchen: mark them paid so Floor does not bill twice."""
        ok = [int(i) for i in ids if isinstance(i, int)][:50] if isinstance(ids, list) else []
        for i in ok: dbc.execute("UPDATE orders SET paid=1,bill_cid=?,cust=COALESCE(NULLIF(?,''),cust),updated_at=datetime('now') WHERE id=? AND dev='staff' AND paid=0", (cid, str(cust or '')[:80], i))
        dbc.commit()
    app.config['LINK_STAFF_ORDERS'] = link_staff_orders

    # ------------------------------------------------------------------ admin: customers (repeat guests)
    def norm_phone(txt):
        m = re.search(r'\+?\d[\d\s-]{6,}\d', txt or '')
        if not m: return ''
        d = re.sub(r'\D', '', m.group(0))
        if d.startswith('880') and len(d) >= 12: d = '0' + d[3:]
        return d

    def cust_rows():
        ensure(); out = {}
        for r in db().execute("SELECT data, cur, total, created_at FROM bills ORDER BY id DESC LIMIT 20000"):
            try: b = json.loads(r['data'])
            except ValueError: continue
            c = str(b.get('cust') or '').strip()
            if not c or c == 'QR order': continue
            ph = norm_phone(c); name = re.sub(r'\+?\d[\d\s-]{6,}\d', '', c).strip(' ·-,:')
            key = ph or name.lower()
            if not key: continue
            e = out.setdefault(key, {'key': key, 'phone': ph, 'name': '', 'visits': 0, 'spent': {}, 'last': r['created_at'], 'items': {}, 'bills': [], 'amt': 0.0, 'redeemed': 0})
            if name and not e['name']: e['name'] = name
            if ph and not e['phone']: e['phone'] = ph
            e['amt'] += float(r['total']); e['redeemed'] += int(b.get('redeem') or 0)
            e['visits'] += 1; e['spent'][r['cur']] = round(e['spent'].get(r['cur'], 0) + float(r['total']), 2)
            for i in b.get('items', []):
                nm = str(i.get('name', '')); e['items'][nm] = e['items'].get(nm, 0) + int(i.get('qty', 0) or 0)
            e['bills'].append({'no': b.get('no'), 'at': r['created_at'], 'table': b.get('table', ''), 'total': r['total'], 'cur': r['cur']})
        return out

    app.config['CUST_ROWS'] = cust_rows; app.config['NORM_PHONE'] = norm_phone

    @app.get('/api/customers/search')
    @need('admin', 'manager', 'employee', api=True)
    def api_cust_search():
        """Billing screen: type a name or phone, pick a returning customer."""
        q = (request.args.get('q') or '').strip()[:60]; qd = re.sub(r'\D', '', q); ql = q.lower()
        if len(q) < 2 or (qd and len(qd) == len(re.sub(r'[\s+-]', '', q)) and len(qd) < 3): return jsonify(rows=[])
        pf = app.config.get('LOY_POINTS'); out = []
        for e in cust_rows().values():
            hit = (qd and len(qd) >= 3 and qd in e['phone']) or (ql and ql in (e['name'] or '').lower())
            if hit: out.append(e)
        out.sort(key=lambda e: (-e['visits'], e['name']))
        return jsonify(rows=[{'name': e['name'], 'phone': e['phone'], 'visits': e['visits'], 'last': e['last'][:10], 'points': pf(e) if pf else None,
                              'spent': e['spent']} for e in out[:6]])

    @app.route('/admin/customers')
    @need('admin')
    def customers_page():
        q = (request.args.get('q') or '').strip().lower(); k = request.args.get('k') or ''
        rows = cust_rows(); qd = re.sub(r'\D', '', q)
        lst = [e for e in rows.values() if not q or q in (e['name'] or '').lower() or (qd and qd in e['phone'])]
        lst.sort(key=lambda e: (-e['visits'], e['name']))
        one = rows.get(k)
        if one: one = dict(one, top=sorted(one['items'].items(), key=lambda x: -x[1])[:40])
        pf = app.config.get('LOY_POINTS')
        for e in lst[:300] + ([one] if one else []): e['pts'] = pf(e) if pf else None
        return render_template('customers.html', me=me(), rows=lst[:300], q=request.args.get('q') or '', one=one, total=len(rows))

    # ------------------------------------------------------------------ admin: tables, QR, guest zone, reviews
    def back(m): return redirect('/admin?msg=' + m + '#tables')

    @app.post('/admin/tables/create')
    @need('admin')
    def tables_create():
        ensure(); f = request.form; pre = (f.get('prefix') or 'T').strip()[:8]
        try: cnt = max(1, min(int(f.get('count') or 1), 60)); seats = max(1, min(int(f.get('seats') or 4), 50))
        except ValueError: return back('Invalid input')
        n = db().execute('SELECT COUNT(*) c FROM dtables').fetchone()['c'] + 1; made = 0
        while made < cnt:
            lab = '%s%d' % (pre, n); n += 1
            try:
                db().execute('INSERT INTO dtables(label,token,seats) VALUES(?,?,?)', (lab, secrets.token_urlsafe(9), seats)); made += 1
            except sqlite3.IntegrityError: continue
        db().commit(); log('tables_created', me()['id'], me()['emp_id'], str(made))
        return back('Created %d table(s)' % made)

    @app.post('/admin/tables/<int:i>/<act>')
    @need('admin')
    def tables_act(i, act):
        ensure(); t = db().execute('SELECT * FROM dtables WHERE id=?', (i,)).fetchone()
        if not t: return back('Not allowed')
        if act == 'rename':
            lab = (request.form.get('label') or '').strip()[:20]
            if not lab: return back('Invalid input')
            try: db().execute('UPDATE dtables SET label=?, seats=? WHERE id=?', (lab, max(1, min(int(request.form.get('seats') or t['seats']), 50)), i))
            except (sqlite3.IntegrityError, ValueError): return back('That ID already exists')
        elif act == 'toggle': db().execute('UPDATE dtables SET active=1-active WHERE id=?', (i,))
        elif act == 'rotate': db().execute('UPDATE dtables SET token=? WHERE id=?', (secrets.token_urlsafe(9), i))
        elif act == 'delete': db().execute('DELETE FROM dtables WHERE id=?', (i,))
        else: abort(404)
        db().commit(); log('table_' + act, me()['id'], me()['emp_id'], t['label'])
        return back('Done: %s %s' % (act, t['label']))

    @app.post('/admin/guest/save')
    @need('admin')
    def guest_save():
        ensure(); f = request.form; g = dict(DEF_GUEST)
        for k in ('wifi_name', 'wifi_pass', 'welcome', 'reward'): g[k] = (f.get(k) or '').strip()[:120]
        for k, hi in (('goal', 100000), ('pts_order', 1000), ('pts_review', 1000), ('pts_win', 1000)):
            try: g[k] = max(0, min(int(f.get(k) or 0), hi))
            except ValueError: g[k] = DEF_GUEST[k]
        g['goal'] = g['goal'] or DEF_GUEST['goal']; g['games'] = 1 if f.get('games') else 0
        db().execute('INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('rc_guest', json.dumps(g, ensure_ascii=False))); db().commit()
        log('guest_settings', me()['id'], me()['emp_id'], 'saved')
        return back('Guest zone saved')

    @app.route('/admin/tables/qr')
    @need('admin')
    def tables_qr():
        ensure(); s = settings(); g = gsettings()
        rows = db().execute('SELECT * FROM dtables WHERE active=1 ORDER BY length(label), label').fetchall()
        return render_template('qr_print.html', tables=rows, name=s['name'], g=g)

    @app.context_processor
    def _fx():
        def fx():
            ensure(); d = db()
            tabs = d.execute("SELECT t.*, (SELECT COUNT(*) FROM orders o WHERE o.tid=t.id AND o.paid=0 AND o.status!='cancelled') open_n FROM dtables t ORDER BY length(label), label").fetchall()
            rev = d.execute('SELECT * FROM reviews ORDER BY id DESC LIMIT 100').fetchall()
            st = d.execute('SELECT COUNT(*) n, COALESCE(AVG(rating),0) a FROM reviews').fetchone()
            pay = d.execute('SELECT COALESCE(SUM(tip),0) tip, COUNT(*) n, cur FROM payments GROUP BY cur').fetchall()
            return {'tables': tabs, 'reviews': rev, 'rev_n': st['n'], 'rev_avg': round(st['a'], 1), 'g': gsettings(), 'pay': pay}
        return {'fx': fx}
