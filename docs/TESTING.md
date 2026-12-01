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

| Target | Measured by |
|---|---|
| Menu: 95% of requests under 500 ms with 100 users at once | `tools/loadtest.py` |
| Placing an order under 1 second (95% of requests) | `tools/loadtest.py` |
| Nobody is sold a portion that does not exist | `tools/loadtest.py` and `test_concurrency.py` |
| An order is marked Paid within 10 seconds of the callback | The callback handler does one short database transaction (see `apps/payments/facade.py`). Check it in the live test (`docs/LIVE-TEST.md`, part 1.5). |
| No duplicate payments | Database rules plus `payments/tests/test_facade.py` |

### How to run the load test (about 5 minutes, development database only)

Django's `runserver` can only queue a few connections at once, so it fails a 100-user test for reasons unrelated to our code. Use `waitress`, a server made for this. It is plain Python, so Windows will not block it.

1. Install it once: `python -m pip install waitress`
2. Create the test data: `python manage.py seed_demo --students 100`
3. Start the server in one terminal (PowerShell):
   ```
   $env:DJANGO_SETTINGS_MODULE = "config.settings.development"
   python -m waitress --threads=16 --port=8000 config.wsgi:application
   ```
4. In another terminal: `python tools/loadtest.py --users 100`
5. Read the result. It prints each timing and PASS or FAIL per target.
6. Clean up: `python manage.py seed_demo --remove-loadtest`

Your computer also runs MariaDB and the test script, so real servers will do better than your numbers. If a target fails, send me the printed result and I will find the cause.

### Results (fill in after your run)

| Date | Menu p95 | Order p95 | Orders created / sold out | Result |
|---|---|---|---|---|
| | | | | |

## 4. Manual check before the demo (10 minutes)

1. `python manage.py seed_demo` and start the server.
2. Student (`student@demo.test`, password in the seed output): see the menu, order two meals, pay with M-Pesa (sandbox) or card (test card), watch the order turn Paid.
3. Staff (`staff@demo.test`): the order appears in the queue; move it to Preparing, Ready, Collected.
4. Manager (`manager@demo.test`): the sales report shows the sale. Cancel a paid order as staff and see it appear in the manager's refund list; clear it with a note.
5. Try 6 wrong passwords for one email and see the lock message.
