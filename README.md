# Restaurant Calculator

A bilingual (বাংলা / English) restaurant billing system with staff login, role-based access and an admin panel.
Built with **Flask** and **SQLite**. Runs on any Python host, including PythonAnywhere.

> রেস্টুরেন্টের জন্য বিলিং সফটওয়্যার: স্টাফ লগইন, অ্যাডমিন প্যানেল, কে কখন লগইন করল ও কে বিল করল, সব দেখা যায়।

## Features

- **Billing:** menu grid with search and categories, quantities, discount (amount or %), service charge, VAT, change calculation, printable receipts (80 mm, 58 mm, A4)
- **Languages:** বাংলা and English, switchable at any time, including receipts and default menu
- **Currencies:** BDT ৳, USD $, GBP £. Each bill stores its own currency
- **Two login pages:** staff login (`/login`) and a separate admin login (`/admin/login`)
- **Roles:**

  | Role | Can do |
  |---|---|
  | Employee | Create bills, view own bills |
  | Manager | Billing, edit menu and settings, view all reports, delete bills |
  | Admin | Everything above, plus user management and logs |

- **Admin panel:** all IDs (admin, managers, employees and who reports to whom), create / disable / delete users, reset passwords, sales per user, bill list with the creator of each bill, login / logout / failed-login log with IP
- **Reports:** date filters, top sellers, payment split, CSV export

## Security

- Passwords stored as salted hashes (Werkzeug)
- 30 minute idle session timeout; HttpOnly, SameSite and Secure cookies
- CSRF token on every state-changing request
- 5 wrong attempts lock the ID for 10 minutes
- Bill totals are recalculated on the server, so the browser cannot alter prices
- Security headers (CSP, X-Frame-Options, nosniff)
- No default password: the first admin is created by you on the command line

No software is perfectly secure. Use a strong admin password, keep HTTPS on, and back up the database.

## Project structure

```
app.py                 Flask app: routes, auth, API, admin
init_db.py             Creates the database and the first admin
schema.sql             SQLite tables (users, bills, activity, kv)
wsgi.py                WSGI entry for PythonAnywhere
requirements.txt
templates/
  app_shell.html       The restaurant calculator UI
  login.html           Staff and admin login
  admin.html           Admin panel
```

## Run locally

```bash
pip install -r requirements.txt
python init_db.py                      # create your admin account
INSECURE_COOKIES=1 python app.py       # local http only; open http://127.0.0.1:5000
```

On Windows PowerShell: `$env:INSECURE_COOKIES="1"; python app.py`

## Deploy on PythonAnywhere

1. Open a **Bash console** (Dashboard → Consoles → Bash) and run:
   ```bash
   git clone https://github.com/<your-username>/<your-repo>.git restaurant-calculator-app
   cd restaurant-calculator-app
   mkvirtualenv rc --python=python3.11
   pip install -r requirements.txt
   python init_db.py
   ```
2. **Web** tab → *Add a new web app* → *Manual configuration* → Python 3.11
3. Set the virtualenv path to `/home/<USERNAME>/.virtualenvs/rc`
4. Open the WSGI configuration file and replace its contents with `wsgi.py` (change `USERNAME` and the folder name if different)
5. Turn on **Force HTTPS**, then click **Reload**
6. Staff login: `https://<USERNAME>.pythonanywhere.com/login`
   Admin login: `https://<USERNAME>.pythonanywhere.com/admin/login`

To update later: `git pull`, then Reload on the Web tab.

## First use

1. Log in at `/admin/login` with the admin ID you created
2. Create managers, then employees (assign each employee a manager)
3. Managers log in at `/login`, set restaurant name, currency, VAT and the menu in Settings and Menu
4. Staff start billing

Forgot the admin password? Run `python init_db.py reset`.

## Backup

All data is in `data/restaurant.db` and is excluded from Git. Download it regularly from the PythonAnywhere **Files** tab. Never commit the `data/` folder.

## Roadmap

- More new features, added step by step
- Remaining Bengali-only texts (help section, some messages) to be translated

## License

MIT License 


# Restaurant Calculator (Flask + SQLite)

Staff login (`/login`) for employees & managers; separate admin login (`/admin/login`, small "Admin" link under the staff login).
Admin panel: all IDs (admin, managers, employees, who reports to whom), login/logout/failed-login log, and which user created each bill.
Roles: **employee** = billing + own bills only; **manager** = billing, menu, settings, all reports, delete bills; **admin** = everything + users + logs.
Totals are recalculated on the server, so the browser cannot change prices. Passwords are hashed; sessions expire after 30 min idle; 5 wrong tries = 10 min lock.

## Deploy on PythonAnywhere
1. Bash console: `git clone <your-repo> restaurant-calculator-app && cd restaurant-calculator-app`
2. `mkvirtualenv rc --python=python3.11 && pip install -r requirements.txt`
3. `python init_db.py` creates the database and your admin (you choose ID + password; forgot it? `python init_db.py reset`)
4. Web tab -> Add a new web app -> Manual configuration -> Python 3.11; virtualenv `/home/USERNAME/.virtualenvs/rc`
5. Replace the WSGI file contents with `wsgi.py` (change USERNAME), enable "Force HTTPS", Reload.
6. Point your portfolio's admin button to `https://USERNAME.pythonanywhere.com/admin/login`.

Local test: `pip install -r requirements.txt && python init_db.py && INSECURE_COOKIES=1 python app.py`

## Backup
Everything lives in `data/restaurant.db` (git-ignored). Download it regularly. Never commit `data/`.

## Tables, QR menu and kitchen (new)

Guests scan a QR code on their table and get the menu on their own phone, with no app and no login.

| Feature | Where |
|---|---|
| Tables and QR codes (create, rename, new QR link, print) | Admin Panel, Tables & QR |
| QR menu, self-order, order tracking, call waiter, request bill, split calculator | `/t/<table-code>` (public, for guests) |
| Guest zone (Wi-Fi, reward points, Tic-Tac-Toe) and reviews | `/t/<table-code>`, set up in Admin Panel, Guest zone |
| Floor map, confirm orders, waiter calls | `/floor` (admin and manager) |
| Kitchen display (by category) | `/floor` Kitchen tab |
| Split and pay (people, tip, method) | `/floor` Pay tab, saves a normal bill |

Flow: guest orders, staff confirms ("Send to kitchen"), kitchen taps Ready, staff taps Served, then Pay saves the bill into the normal Reports.
Tips are stored separately and are not counted as sales. Reward points live on the guest's phone, so staff should look at the screen before giving a reward.
Code: `hospitality.py` (backend), `templates/guest.html`, `floor.html`, `qr_print.html`, `_qr.js` (own QR generator, no libraries).

**Who sees what**

| Login | Sees |
|---|---|
| Guest (QR, no login) | menu, order, waiter call, Wi-Fi, rewards, game, review |
| Employee | normal billing only |
| Manager | normal billing + `/floor` (confirm orders, kitchen view, pay, auto-send timer) |
| Kitchen (new role) | only `/kitchen` (cooking tickets, "Ready" button, sound alert for new orders) |
| Admin | everything, including Tables & QR and guest-zone settings |

Create kitchen staff in Admin Panel, New user, role `kitchen`; they log in on the normal staff login page and land on the kitchen screen.
**Auto-send timer:** on the Floor page a manager (or admin) can turn it ON/OFF and pick 1-15 minutes. When ON, a guest order that nobody confirmed in time goes to the kitchen by itself (the kitchen screen beeps). When OFF, orders wait for "Send to kitchen".

**Privacy and safety of the permanent table QR**
- Each phone only sees the orders it placed itself (a random ID is kept in the phone, no login). The whole-table total is shown separately so friends can split the bill. Paid orders disappear from the guest's phone 60 minutes after the bill.
- On an empty table (nothing confirmed and unpaid) the first order is never sent by the auto-send timer: the manager sees "Empty table: please check and confirm by hand" and presses Send to kitchen or Reject.

**Alarm sound**
Floor (new order, waiter call, bill request) and Kitchen (new order to cook) play a loud siren for 10 seconds, with vibration on phones, and repeat every 45 seconds until someone taps "Stop alarm". Browsers need one tap on the page before they allow sound, so a yellow bar asks for it after opening the screen.

## V3 — fixes (guest choices, customer records, billing ↔ floor)
- **Guest bill request** now sends the chosen tip %, number of people and an optional name/phone. Floor shows them on the "Bill requested" alert and pre-fills the Pay tab (staff can still change them).
- **Customers** (admin only): `/admin/customers` — search by name or phone, see visits, total spent, items ordered and every bill. Data comes from the "Customer name / phone" on bills (billing screen, Floor Pay, QR bill request). No separate setup needed; old bills with a customer name appear too.
- **Billing screen**: the Floor's tables appear as tap-to-select buttons under "Table no." (typing a name still works).
- **Send to kitchen** button on the billing screen: needs a Floor table selected; the order goes straight to the kitchen (with alarm). Saving the bill afterwards marks those orders as paid, so Floor will not bill them twice. Items added later are sent as extra orders.
- Old databases upgrade themselves (`calls.meta` column is added automatically).

## V4 — first admin from the browser (no console)
- On a brand-new site (no admin yet) every page sends you to `/setup`.
- For safety you first create a secret **setup key**: a file `setup_key.txt` in the project folder (PythonAnywhere → Files) containing a secret word of 8+ characters, or the `SETUP_KEY` environment variable. Without it nobody can create an admin.
- Then open `/setup`, enter the key + admin ID + name + password (10+ chars). The page closes itself once an admin exists. `setup_key.txt` can be deleted afterwards.
- Admins can now create **more admins** in the admin panel (Role → admin) and can disable/delete other admins (never themselves).
- `python init_db.py` still works if you prefer the console.

## V5 — back-office
- **Auto backups** (Admin → Auto backups): a copy of the database is made automatically when someone uses the site after the chosen interval (default every 24 h, keeps the latest 14). Back up now, download, delete, or restore any copy (a safety copy `pre-…` is made first). Files are in `data/backups/`. They live on the same server — download one regularly and keep it elsewhere.
- **Accounts** (admin + manager, `/accounts`, also a button in the billing header): add expenses (ingredients, salary, rent, utilities, repairs, marketing, other; paid from drawer or elsewhere), **daily closing** (opening cash + cash sales + cash tips − drawer expenses = expected; enter counted cash to see short/over), and a **profit report** for any date range (sales − expenses, per day and per category). Days follow the browser's time zone.
- **Coupons** (Admin → Coupons & Loyalty): percent or fixed-amount codes with minimum bill, max uses and expiry. Staff type the code on the billing screen and press Apply.
- **Loyalty points**: switch on in the same page. Points come from the customer name/phone typed on bills (e.g. 1 point per 100 spent); when the staff types a known customer, the billing screen shows their visits/points and a "redeem" button that applies the reward as a discount. Points are checked on the server when the bill is saved.
- Old databases upgrade themselves (new tables are created on first use).

## V6 — coupons & points for QR guests
- **Guest page:** a coupon code box (shows the discount and the new total immediately) and, after typing a phone number, the guest's loyalty points with a "use points" button. The choice (coupon / points, tip, people, name, phone) is sent with "Request bill".
- **Floor → Pay:** the coupon is pre-filled and re-checked by the server; staff see the customer's points and can apply/remove the coupon or redeem points before saving. One of coupon / points per bill. Tip is calculated after the discount.
- Final amounts are always computed by the server when staff save the bill; the guest figure is an estimate. Coupon use is counted only when the bill is saved.
- Guests can only see a points number for a phone they type (no name or history), and coupon/points checks are rate-limited.

## V7 — billing screen: returning-customer search + kitchen delivery check
- **Customer search while billing:** type a name or part of a phone number in "Customer name / phone"; matching returning customers appear (visits, last visit, points). Tap one to fill name **and** phone into the bill.
- **Send to kitchen** now tells the employee whether a kitchen screen is actually watching: the kitchen page reports it is open (and whether its alarm sound is switched on). If the kitchen screen is closed, or its sound is off, the employee sees a warning to tell the kitchen. **Kitchen staff must tap once on the kitchen page after opening it** (browsers only allow sound after a tap).

## V8 — pay at the counter, keep tracking the table
- **Save / Save & Print on the billing screen now also sends any not-yet-sent items to the kitchen** when a Floor table is selected (no table = take-away, nothing goes to the kitchen).
- **A saved bill no longer makes the order disappear.** Orders stay on the kitchen screen until cooked and on the Floor until *served*, even if already paid at the counter. The table card shows the customer's name/phone and a "Paid" tag; the table becomes Free only when everything is served and paid. A paid order cannot be cancelled from the Floor (delete the bill first).
- The customer name/phone typed on the billing screen is stored with the kitchen order and shown on the Floor (table card, ready cards, Pay tab).
