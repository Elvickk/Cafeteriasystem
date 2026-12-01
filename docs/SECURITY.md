# Security measures (Phase 13)

What can go wrong in a system that handles students' money, how each risk is handled, and which test proves it.
Run `python manage.py test` to re-check every row.

## 1. Threats and controls

| Risk | Control | Proof |
|---|---|---|
| Someone guesses a password | Passwords are stored as PBKDF2 hashes, never as text. Django's password rules apply at sign-up. After **5 wrong passwords** an email is locked for 15 minutes, whether or not the account exists, so the lock reveals nothing. | `core/tests/test_throttling.py` |
| A bot tries many accounts from one connection | An address is blocked only after **100** wrong passwords in 15 minutes. Students share campus Wi-Fi, so ordinary typing mistakes never reach it. | `test_a_shared_wifi_address_is_not_blocked_by_a_few_mistakes` |
| A stolen or altered login token | Access tokens last 30 minutes. Refresh tokens last 1 day, work **once**, and are retired on logout. A changed token fails its signature check. A deactivated account stops working immediately. | `test_security.py` (token tests) |
| A student reaches staff or manager screens | Every endpoint has a role rule. One test lists **every route in the project** and fails if a new endpoint has no decided access rule, then checks each role against each route. | `AccessControlTests` |
| A student reads or pays another student's order | Queries are limited to the caller's own rows, so someone else's order answers **404**, not 403 (it does not even reveal that it exists). | `orders` and `payments` API tests |
| A client sets its own price, total, status or role | The server takes only whitelisted fields. Prices, totals and amounts are always read from the database. Nobody can register as staff or manager. | `test_nobody_can_register_as_staff_or_manager`, order and payment tests |
| Two students get the last portion | Stock rows are locked in a fixed order, and the database itself refuses reserved above available. A test runs real parallel orders. | `orders/tests/test_concurrency.py`, `tools/loadtest.py` |
| A payment is counted twice or lost | One confirmed payment per order is enforced by a database rule. One receipt can confirm one payment. Repeated provider messages change nothing. Money that arrives for a cancelled order is recorded and flagged for refund. | `payments/tests/test_facade.py` |
| A fake "payment succeeded" message | M-Pesa: the callback address contains a long secret; a wrong secret gets a plain 404. Card: every message must carry a valid HMAC-SHA512 signature, and even then we ask the provider directly before believing it. In both cases the amount must match. | `test_mpesa.py`, `test_card.py` |
| Card numbers leak | Card details are typed on the provider's page and never reach our server, logs or database. | `test_card.py` (what we log) |
| Someone uses payments to spam phones with M-Pesa prompts | At most **10 payment starts per student per 10 minutes**. | `SignUpAndPaymentLimitTests` |
| Bulk fake sign-ups | 100 sign-up attempts per address per hour. | `SignUpAndPaymentLimitTests` |
| Hostile text in forms and filters (SQL, scripts) | All database access goes through Django's ORM (no hand-built SQL). Inputs are validated. The API only ever returns JSON, with content-sniffing disabled. | `test_hostile_text_in_filters...`, `test_markup_in_an_order_note...` |
| Technical details shown to students | Students see friendly messages; the technical reason is for managers only. Errors are JSON, and DEBUG is off in production. | `payments/tests/test_api.py` |
| Slow pages under lunch-hour load | Constant query counts are tested, so a longer list never means more queries. Load targets are checked with `tools/loadtest.py`. | `core/tests/test_performance.py` |
| Database deadlock cancels an order | Locks are always taken in the same order. If MariaDB still cancels one transaction, the operation runs again, up to 3 times. Payment provider calls are never repeated. | `DeadlockRetryTests` |
| Secrets in the code or in git | Every key comes from `.env`, which is listed in `.gitignore`. Logs and stored provider records leave out keys, passwords and the callback secret. | `test_mpesa.py`, `test_card.py` |
| A website on another address calls our API | CORS only allows the addresses listed in `CORS_ALLOWED_ORIGINS`. | `config/settings/base.py` |

## 2. How the limits behave

| Limit | Value | Counts what |
|---|---|---|
| Wrong passwords per email | 5 per 15 min | Failed logins only. A correct login clears the count. |
| Wrong passwords per address | 100 per 15 min | Failed logins only. |
| Sign-ups per address | 100 per hour | Every attempt. |
| Payment starts per student | 10 per 10 min | Every attempt. |

Blocked callers get HTTP **429** with a `Retry-After` header and a message such as *Too many failed login attempts. Try again in 15 minute(s).* The frontend should show that message.

While developing, restarting `runserver` clears every block, because the counters are kept in memory.

## 3. Known limits, stated honestly

* **Counters are per server process.** With several server processes a caller could get a few more attempts than the limit. Phase 14 switches production to a cache shared by all processes.
* **A locked email can be locked by someone else.** An attacker who knows a student's email can make 5 wrong guesses and lock that student out for 15 minutes. This is the usual trade-off; the lock lasts only 15 minutes and does not touch anyone else.
* **No email verification and no second login step.** Out of scope for this assignment.
* **Refunds are made by hand.** The system finds and lists every payment that needs one (the manager's "attention" list) and records who cleared it. It does not send money back by itself.
* **Only the sandboxes are tested live.** Real M-Pesa and card accounts need production keys (Phase 14).

## 4. Before the system is shown or used by real people

1. Change the password `onyii123` everywhere it was used: the admin account, the MariaDB user, and `DB_PASSWORD` in `.env`.
2. `.env` must never be committed. Check with `git status` before every commit.
3. Use new, production-only keys. Never reuse the sandbox ones.
4. Run `python manage.py check --deploy` with the production settings (Phase 14) and fix what it reports.
5. Set `TRUST_X_FORWARDED_FOR=true` only when the server really sits behind your own reverse proxy.
