# Release checklist — CCS 3201 Group 3

**Project:** Campus Cafeteria Pre-order and Mobile Payment System
**Date:** 30 Nov 2026
**Build:** `prototype/` (browser prototype) and `testing/unit/order-core.test.js`

Verification method: an automated Chromium/Selenium replay of the browser flow against a temporary static server started from `prototype/`; the server was stopped after the run. The replay reproduced the three checks below. Supporting captures are the 19 numbered screenshots in `presentation/backup-screenshots/` (01–19).

---

## ST-01 — End-to-end student order

**Path checked:** sign in → browse menu → add to cart → checkout → M-Pesa mock payment → order confirmation and status.

- Signed in as `CT202/128904/25` / `demo1234`; the student dashboard opened.
- Opened the menu, added one item, opened the cart (count 1) and proceeded to checkout with M-Pesa selected.
- Placed the order; the M-Pesa mock confirmed it. Order `CAF-261130-003` was issued, the detail view showed status **Paid**, and the same code appeared in **My orders**.
- Browser console: no errors during the flow.

**Result: Pass** — 30 Nov 2026
**Evidence:** screenshots 01 (sign-in), 03 (dashboard), 04–06 (menu/search/filter), 07 (cart), 08 (checkout), 09 (payment processing), 10 (order success), 11 (order history), 12 (order detail), 13 (order advanced). Automated replay on 30 Nov 2026 produced order `CAF-261130-003` with status **Paid** and no console errors.

---

## ST-02 — Admin role enforcement and admin CRUD

**Path checked:** student blocked from admin route → catering manager sign-in → view users, menu and orders → toggle availability → advance an order.

- A signed-in student navigating to `#/admin/users` was returned to the sign-in screen; the admin view stayed hidden.
- Signed in as `admin@must.ac.ke` / `admin1234`; the catering manager console opened.
- **Registered users** listed both the manager and the demo student. **Menu catalogue** allowed a meal to be toggled from Available to Sold out. **All orders** allowed order `CAF-261130-002` to be advanced from **Preparing** to **Ready**.
- Browser console: no errors during the flow.

**Result: Pass** — 30 Nov 2026
**Evidence:** screenshots 16 (admin overview), 17 (admin users), 18 (admin menu), 19 (admin orders), with 01 (sign-in) for the role contrast. Automated replay on 30 Nov 2026 confirmed the student block, the three admin views, the availability toggle, the status advance and no console errors.

---

## ST-03 — Release smoke test

**Path checked:** fresh load → demo student login → 12 unit tests → no console errors.

- Cleared local data and loaded the prototype fresh; the sign-in screen rendered.
- Used the demo student account and reached the dashboard; the menu grid rendered.
- `node --test testing/unit/order-core.test.js` reported `tests 12`, `pass 12`, `fail 0`.
- Browser console: no errors on the fresh load or demo login.

**Result: Pass** — 30 Nov 2026
**Evidence:** the full screenshot set 01–19 in `presentation/backup-screenshots/` for the delivered flows, and the 12/12 unit test output from 30 Nov 2026 (12 checks passed, 0 failed). Automated replay on 30 Nov 2026 confirmed the fresh-load/demo-login path with no console errors.

---

*Scope note:* the payment gateway is a mock and the prototype stores data in `localStorage`; ST-01–ST-03 verify the delivered prototype only, not the backend integration described in `API_CONTRACT.md`.
