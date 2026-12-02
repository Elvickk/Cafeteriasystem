# Campus Cafeteria Pre-order and Mobile Payment System (CCS 3201)

The backend (API) for a campus cafeteria where students browse the menu, pre-order a meal, pay with
M-Pesa or a card, and collect it when it is ready. Staff see the kitchen queue; the manager handles
problem payments, reports and accounts.

Built with Django 5.2, Django REST Framework, MariaDB, JWT sign-in, the Safaricom Daraja STK Push, and
Paystack hosted checkout for cards. The frontend (HTML/CSS/JS) lives with Member 1 and talks to this API.

## What is in the box

| Folder | What it does |
|---|---|
| `apps/users` | Sign-up, login (JWT), roles (student, staff, manager), login protection |
| `apps/menu` | Meals, daily availability and stock |
| `apps/orders` | Placing, cancelling and collecting orders; the order state machine |
| `apps/payments` | `PaymentFacade` hiding M-Pesa and card gateways behind one interface; callbacks and webhooks |
| `apps/backoffice` | Staff queue, manager payment resolution, sales reports, user management, `seed_demo` |
| `core` | Rate limiting and database retry helpers |
| `tools/loadtest.py` | Measures the performance targets |
| `deploy/` | systemd and nginx files for a Linux server |
| `docs/` | API, security, testing, deployment and presentation notes |

## Run it on your computer (Windows, PowerShell, from the project folder)

1. Start Apache and MariaDB in XAMPP. Create the database once (see the earlier setup steps).
2. `python -m venv venv` then `.\venv\Scripts\python.exe -m pip install -r requirements.txt`
3. Copy `.env.example` to `.env` and fill in `DJANGO_SECRET_KEY` and `DB_PASSWORD`.
4. `.\venv\Scripts\python.exe manage.py migrate`
5. `.\venv\Scripts\python.exe manage.py createsuperuser`
6. `.\venv\Scripts\python.exe manage.py seed_demo` (demo accounts and meals)
7. `.\venv\Scripts\python.exe manage.py runserver`

Check it works: open http://127.0.0.1:8000/api/health/

Demo accounts (password `Demo-pass-12345`): `student@demo.test`, `staff@demo.test`, `manager@demo.test`.
These exist only for demos. Never run `seed_demo` on the real server.

## Tests

`.\venv\Scripts\python.exe manage.py test` runs 282 tests (accounts, menu, orders, payments, back office,
security, performance). All must say OK. Details and measured results: `docs/TESTING.md`.

## Settings files

| File | Use |
|---|---|
| `config.settings.development` | your computer (default in `manage.py`) |
| `config.settings.production` | the real server, set `DJANGO_SETTINGS_MODULE=config.settings.production` |

All secrets come from `.env`. It is never committed.

## More documents

* `docs/API.md`: every endpoint (for the frontend)
* `docs/LIVE-TEST.md`: trying M-Pesa and card payments in their sandboxes
* `docs/SECURITY.md`: protections and known limits
* `docs/TESTING.md`: test plan and measured results
* `docs/DEPLOYMENT.md`: putting it on a server
* `docs/PRESENTATION.md`: how each graded part of the assignment maps to this project
