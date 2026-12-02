# Testing (Phase 13)

## 1. Run everything

```
python manage.py test
```
Expected: `Ran 282 tests ... OK` (about 90 seconds). No test contacts Safaricom or the card provider: payment providers are replaced by fakes that answer exactly like the real ones.

To run one area: `python manage.py test apps.orders`, `apps.payments`, `apps.backoffice`, `core`.

## 2. What is covered

| Area | Tests | What they prove |
|---|---|---|
| Accounts, menu, models (Phases 4-6) | 76 | Registration, login, roles, phone cleaning, meal and availability rules, database constraints |
| Orders (Phase 7) | 49 | Pricing on the server, stock reservation, the status state machine and who may move it, expiry, 20 parallel orders for the last portion |
| Payments (Phases 8-10) | 86 | The PaymentFacade rules, M-Pesa requests and callbacks, card requests and signed webhooks, duplicate callbacks, late payments, amount mismatches, the payment API |
| Staff and manager (Phase 11) | 34 | Kitchen queue, prep list, refund list and clearing it, sales report, account management |
| Security and speed (Phase 13) | 37 | Every route's access rules, token safety, hostile input, login/sign-up/payment limits, deadlock retry, constant query counts |
| **Total** | **282** | |

## 3. Load test: the performance targets

| Target | How it is measured |
|---|---|
| Menu: 95% of requests under 500 ms with 100 users online | `tools/loadtest.py`, typical-use profile |
| Placing an order under 1 second (95% of requests) | `tools/loadtest.py`, lunch-queue profile |
| Nobody is sold a portion that does not exist | `tools/loadtest.py` (100 students, 50 portions, same instant) and `test_concurrency.py` |
| An order is marked Paid within 10 seconds of the callback | The callback handler does one short database transaction. Check it in the live test (`docs/LIVE-TEST.md`, part 1.5). |
| No duplicate payments | Database rules plus `payments/tests/test_facade.py` |

### Two kinds of load, and why both are shown

* **Typical use (graded).** 100 students online, each pausing about 2 seconds between requests, and 100 orders arriving over a 10-second lunch queue. This is what "100 users at once" looks like in real life, and it is the profile the targets are checked against.
* **Stress (reported, not graded on speed).** 100 users sending requests back to back with no pause, and 100 students ordering the same limited meal in the same instant. This is much harsher than real use. The speed numbers show **capacity** (requests per second). The same-instant order test is graded on **correctness**: exactly the available portions are sold and nobody is oversold.

When 100 orders hit the same meal at the same moment, MariaDB must handle them one after another on that meal's stock row. That is the safety mechanism that stops overselling, so the last order in the queue waits for the ones before it. Spread over a lunch queue, each order takes a fraction of that.

Logins are slow on purpose: checking a password costs real CPU time, so that guessing passwords is expensive for an attacker. Students log in rarely, because the app keeps them signed in with a refresh token.

### How to run the load test (about 5 minutes, development database only)

Django's `runserver` can only queue a few connections at once, so it fails a 100-user test for reasons unrelated to our code. Use `waitress`, a server made for this. It is plain Python, so Windows will not block it. Run every command from the project folder, using the project's own Python (so it finds Django):

1. Install it once: `.\venv\Scripts\python.exe -m pip install waitress`
2. Create the test data: `.\venv\Scripts\python.exe manage.py seed_demo --students 100`
3. Start the server in one terminal (PowerShell):
   ```
   $env:DJANGO_SETTINGS_MODULE = "config.settings.development"
   .\venv\Scripts\python.exe -m waitress --threads=16 --port=8000 config.wsgi:application
   ```
4. In another terminal: `.\venv\Scripts\python.exe tools\loadtest.py --users 100`
5. Read the RESULTS block at the end. It lists PASS or FAIL per target.
6. Stop the server with Ctrl+C, then clean up: `.\venv\Scripts\python.exe manage.py seed_demo --remove-loadtest`

Your laptop runs MariaDB, the server **and** the 100 test users all at once, on one process, so real hosting will do better than these numbers. Report the figures honestly together with this note.

### Results (fill in after your run)

| Date | Alone | Typical menu p95 | Menu capacity (stress) | Lunch-queue order p95 | Same-instant: sold / refused | Result |
|---|---|---|---|---|---|---|
| 2026-12-02 (first run, before the typical profile existed) | n/a | n/a | 100 users back to back: median 421 ms, p95 754 ms | n/a | 50 / 50, no oversell | correctness passed |
| | | | | | | |

## 4. Manual check before the demo (10 minutes)

1. `python manage.py seed_demo` and start the server.
2. Student (`student@demo.test`, password in the seed output): see the menu, order two meals, pay with M-Pesa (sandbox) or card (test card), watch the order turn Paid.
3. Staff (`staff@demo.test`): the order appears in the queue; move it to Preparing, Ready, Collected.
4. Manager (`manager@demo.test`): the sales report shows the sale. Cancel a paid order as staff and see it appear in the manager's refund list; clear it with a note.
5. Try 6 wrong passwords for one email and see the lock message.
