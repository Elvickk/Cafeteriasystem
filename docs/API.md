# Campus Cafeteria API: reference for the frontend

Everything the HTML/CSS/JS frontend needs. All paths start with `http://127.0.0.1:8000/api` while developing.
A ready-made client is in `frontend/api-client.js`: it handles login tokens, token refresh and errors for you.

## 1. The basics

| Topic | Rule |
|---|---|
| Format | Send and receive JSON. Send `Content-Type: application/json`. (Meal images are the one exception: `multipart/form-data`.) |
| Login | `POST /auth/login/` returns `access` and `refresh` tokens. Send `Authorization: Bearer <access>` on every other call, except the public ones marked **Public**. |
| Token life | `access` lasts 30 minutes, `refresh` lasts 1 day. When a call returns **401**, get a new pair from `POST /auth/token/refresh/` and repeat the call. Each refresh token works **once**: it is replaced by the new one in the reply. Never refresh from two places at the same time (the client file already prevents this). |
| Roles | `STUDENT`, `STAFF`, `MANAGER`. The login reply says which, so the frontend can choose the screen. The server enforces roles; hiding a button is only for looks. |
| Money | Always **text with two decimals**, for example `"350.00"`. Prices are whole shillings. Never send an amount when ordering or paying: the server works it out. |
| Dates and times | Dates are `YYYY-MM-DD`. Times are ISO 8601 with the Nairobi offset, for example `2026-12-02T12:30:00+03:00`. |
| Lists | Lists of orders, payments, users, meals and availability are paged: `{"count": 42, "next": "...", "previous": null, "results": [...]}`, 20 per page, `?page=2` for the next. The menu and the staff endpoints are not paged. |
| Images | A meal's `image` is a full address, or `null`. |

## 2. Errors

Every error is JSON. Show the person a message from it.

| Status | Meaning | Body |
|---|---|---|
| 400 | Something you sent is wrong | `{"detail": "..."}` or one entry per field: `{"phone_number": ["..."]}` |
| 401 | Not logged in, or the access token expired | `{"detail": "..."}` |
| 403 | Logged in, but this role may not do this | `{"detail": "..."}` |
| 404 | It does not exist, **or it belongs to someone else** (a student asking for another student's order gets 404) | `{"detail": "Not found."}` |
| 409 | A rule stopped it: sold out, an order that cannot move to that status, a payment already in progress | `{"detail": "..."}` |
| 502 | The payment provider refused the request | `{"detail": "..."}` |
| 503 | A payment method is not set up or not reachable right now | `{"detail": "..."}` |

## 3. Endpoints

### Accounts

| Method and path | Who | What it does |
|---|---|---|
| `POST /auth/register/` | Public | Create a student account and log in. Body: `email`, `password`, `first_name`, `last_name`, `phone_number` (`0712345678` or `254712345678`), optional `student_number`. Reply `201`: `{user, access, refresh}`. |
| `POST /auth/login/` | Public | Body: `email`, `password`. Reply: `{access, refresh, user}`. Wrong details give 401. |
| `POST /auth/token/refresh/` | Public | Body: `{refresh}`. Reply: `{access, refresh}` (save **both**). |
| `POST /auth/logout/` | Public | Body: `{refresh}`. Reply `204`. |
| `GET /auth/me/` | Any | The logged-in user: `id, email, first_name, last_name, full_name, phone_number, student_number, role`. |
| `PATCH /auth/me/` | Any | Change `first_name`, `last_name`, `phone_number`. |
| `GET /health/` | Public | `{"status": "ok"}`: use it to check the server is running. |

### Menu

| Method and path | Who | What it does |
|---|---|---|
| `GET /menu/?date=YYYY-MM-DD` | Public | The menu for a day (today if no date). Reply: `{date, items: [{meal_id, name, description, price, image, quantity_remaining, sold_out}]}`. `quantity_remaining` is `null` when stock is unlimited. Meals that are switched off for the day are not listed. |

### Orders

| Method and path | Who | What it does |
|---|---|---|
| `POST /orders/` | Student | Place an order. Body: `{"items": [{"meal": 3, "quantity": 2}], "for_date": "2026-12-02", "note": "no onions"}`. `for_date` and `note` are optional. Reply `201`: the order. |
| `GET /orders/` | Any | Students get their own orders; staff and managers get all. Filters: `?status=PAID`, `?date=2026-12-02`, `?page=2`. Newest first. |
| `GET /orders/<id>/` | Any | One order. **Poll this every 3 seconds** to show progress. |
| `POST /orders/<id>/status/` | Any (see rules) | Body: `{"status": "PREPARING", "note": "..."}`. Reply: the order. |

The order object:

```json
{
  "id": 12, "reference": "ORD-20261202-7KQ2MX",
  "status": "PAID", "status_label": "Paid",
  "total_amount": "850.00", "for_date": "2026-12-02", "note": "",
  "student_name": "Jane Wanjiru",
  "created_at": "2026-12-02T12:00:00+03:00", "paid_at": "2026-12-02T12:01:10+03:00",
  "items": [{"meal": 3, "meal_name": "Pilau", "unit_price": "350.00", "quantity": 2, "line_total": "700.00"}],
  "status_history": [{"from_status": "", "to_status": "PLACED", "changed_by_role": "STUDENT", "note": "Order placed", "changed_at": "..."},
                     {"from_status": "PLACED", "to_status": "PAID", "changed_by_role": "SYSTEM", "note": "M-Pesa receipt NLJ7RT61SV", "changed_at": "..."}]
}
```

**Who may change a status** (all other moves are refused):

| Move | Who |
|---|---|
| `PLACED` to `PAID` | Nobody through the API. Only a confirmed payment does it. |
| `PLACED` to `CANCELLED` | The student who owns it, staff, or a manager |
| `PAID` to `CANCELLED` | Staff or a manager (the manager then sees it in the refunds list) |
| `PAID` to `PREPARING` to `READY` to `COLLECTED` | Staff or a manager, one step at a time |

A cancel is refused (409) while a payment for that order is still in progress.

**Limits:** at most 3 unpaid orders per student, 10 different meals per order, quantity 1 to 10 per meal, orders for today up to 3 days ahead. An order that is not paid within **15 minutes** is cancelled automatically and its stock goes back on the menu.

### Payments

| Method and path | Who | What it does |
|---|---|---|
| `POST /orders/<id>/pay/` | Student | Start paying. Body: `{"method": "MPESA", "phone_number": "0712345678"}` (the number is optional, the profile number is used) or `{"method": "CARD"}`. Reply `202`: a payment (below). |
| `GET /payments/<id>/` | Student (own), Manager (all) | One payment. |
| `GET /payments/` | Student (own), Manager (all) | List. Filters: `?status=SUCCESS`, `?order=12`. |
| `POST /payments/<id>/verify/` | Student (own), Manager | Ask the server to check with the provider right now. Reply: the payment. |

The payment object:

```json
{"id": 7, "order": 12, "order_reference": "ORD-20261202-7KQ2MX", "method": "MPESA",
 "amount": "850.00", "status": "PENDING", "status_label": "Pending",
 "message": "Check your phone and enter your M-Pesa PIN to finish paying.",
 "phone_number": "254712345678", "checkout_url": null, "provider_receipt": null,
 "created_at": "...", "completed_at": null}
```

`status` is `PENDING`, `SUCCESS`, `FAILED`, `CANCELLED` or `TIMEOUT`. **Show `message` to the student as it is.** Managers also get a `failure_reason`.

### Staff (kitchen)

| Method and path | Who | What it does |
|---|---|---|
| `GET /staff/queue/?date=` | Staff, Manager | `{date, counts: {PLACED: n, PAID: n, ...}, orders: [...]}`. Orders are paid, preparing or ready, oldest payment first. |
| `GET /staff/prep-list/?date=` | Staff, Manager | `{date, meals: [{meal_id, meal_name, to_prepare, ready, awaiting_payment}]}`: portions to cook. |
| `GET /staff/lookup/?reference=ORD-...` | Staff, Manager | Find one order at the counter, in any letter case. |
| `POST /orders/<id>/status/` | Staff, Manager | Move an order: PREPARING, READY, COLLECTED. |

### Manager

| Method and path | What it does |
|---|---|
| `GET /manager/payments/attention/` | Payments needing a refund or a review. Each has `kind` (`REFUND_REQUIRED` or `REVIEW_NEEDED`), `reason`, the student's name, email and phone, the amount and the receipt. Paged. |
| `POST /manager/payments/<id>/resolve/` | Body: `{"note": "Reversed in M-Pesa, ref ABC123"}`. Removes it from the list and records who did it. |
| `GET /manager/reports/summary/?from=&to=` | Sales report (default last 7 days, at most 92). See below. |
| `GET /manager/users/` | Accounts. Filters: `?role=STAFF`, `?active=true`, `?q=jane`. Paged. |
| `POST /manager/users/` | Create a staff account: `email, first_name, last_name, phone_number (optional), password`. |
| `GET /manager/users/<id>/`, `PATCH /manager/users/<id>/` | Read; change `{"is_active": false}` or `{"role": "STAFF"}` (or `"STUDENT"`). Not for yourself or another manager. |
| `GET/POST /meals/`, `GET/PATCH /meals/<id>/` | Meals: `name, description, price, image, is_active`. There is no delete: hide a meal with `is_active: false`. |
| `GET/POST /availability/`, `GET/PATCH /availability/<id>/` | Put a meal on a day: `meal, date, daily_quantity` (`null` = unlimited), `is_available`. Filters `?date=`, `?meal=`. |

The report:

```json
{"period": {"from": "2026-11-26", "to": "2026-12-02"},
 "orders": {"total": 5, "by_status": {"PLACED": 2, "PAID": 2, "PREPARING": 0, "READY": 0, "COLLECTED": 0, "CANCELLED": 1}},
 "sales": {"paid_orders": 2, "revenue": "1200.00"},
 "payments": {"by_method": {"MPESA": {"PENDING": 0, "SUCCESS": 2, "FAILED": 1, "CANCELLED": 0, "TIMEOUT": 0}}, "success_rate": 75.0},
 "top_meals": [{"meal_id": 3, "meal_name": "Pilau", "quantity": 3, "revenue": "1050.00"}],
 "daily": [{"date": "2026-11-26", "orders": 0, "paid_orders": 0, "revenue": "0.00"}],
 "refunds_outstanding": 1}
```

## 4. Page recipes

### Student: ordering and paying with M-Pesa

1. `api.menu.get()` and show the items. Grey out any with `sold_out: true`.
2. Build the basket, then `api.orders.create({items: [{meal: id, quantity: n}]})`. Show `total_amount` from the **reply**, not your own sum.
3. `api.payments.start(order.id, "MPESA", phoneOrUndefined)`. Reply is `202` with `status: "PENDING"`. Show the payment's `message`: *Check your phone and enter your M-Pesa PIN*.
4. `api.payments.waitUntilDone(payment.id, {onUpdate})`: it checks every 3 seconds. When `status` is `SUCCESS`, show the order reference and "Payment received". For `FAILED`, `CANCELLED` or `TIMEOUT`, show `message` and offer "Try again" (call step 3 again; the order is still unpaid for 15 minutes).
5. Then poll `api.orders.get(order.id)` every 3 seconds on the "My order" page to show PAID, PREPARING, READY, COLLECTED. Tell the student to show the `reference` at the counter when READY.

### Student: paying by card

1. Same steps 1 and 2.
2. `const payment = await api.payments.start(order.id, "CARD")`. Save `payment.id` with `sessionStorage.setItem("payment", payment.id)`.
3. Send the browser to `payment.checkout_url` (`window.location.href = ...`). The student types their card on the provider's secure page. The cafeteria system never sees the card number.
4. The provider sends the student back to the return page (its address is set in the server's `.env`). On that page read the saved id, call `api.payments.verify(id)`, and show the result (`SUCCESS` means paid). If it is still `PENDING`, call `api.payments.waitUntilDone(id, {verifyEveryMs: 10000})`.

### Staff: kitchen screen

1. Every 5 to 10 seconds: `api.staff.queue()`. Show three columns from `orders` by `status`: PAID (new), PREPARING, READY. `counts.PLACED` is the number of orders still waiting for payment.
2. Buttons: PAID card, **Start** calls `api.orders.setStatus(id, "PREPARING")`. PREPARING card, **Ready** calls `setStatus(id, "READY")`. READY card, **Collected** calls `setStatus(id, "COLLECTED")`.
3. A search box at the counter: `api.staff.lookup(reference)`.
4. A "What to cook" panel from `api.staff.prepList()`: `to_prepare` is the number to cook now.

### Manager

* **Dashboard:** `api.manager.report()` for the numbers and charts (`daily`, `top_meals`, `by_status`). A red badge with `refunds_outstanding`.
* **Refunds:** `api.manager.attentionPayments()`. Show student name, phone, amount, receipt and `reason`. After the manager refunds the money in M-Pesa, `resolvePayment(id, note)`.
* **Menu:** `api.manager.meals` to add or hide meals, `api.manager.availability` to put meals on a day with a quantity.
* **People:** `api.manager.users.list({role: "STAFF"})`, `createStaff(...)`, `update(id, {is_active: false})`.

## 5. Running it together

| Item | Value |
|---|---|
| Start the API | `python manage.py runserver` (address `http://127.0.0.1:8000`) |
| Frontend origin | The address your pages open from must be listed in `CORS_ALLOWED_ORIGINS` in the backend `.env`, comma separated. Already allowed: `http://127.0.0.1:5500` and `http://localhost:5500` (VS Code Live Server). `127.0.0.1` and `localhost` count as **different** origins. |
| Background jobs | Run both while testing, each in its own terminal: `python manage.py expire_orders --loop 60` (cancels unpaid orders after 15 minutes) and `python manage.py expire_payments --loop 30` (settles payments whose provider message never arrived). |
