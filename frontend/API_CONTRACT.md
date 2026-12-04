# API Contract — Member 1 (Frontend) → Member 2 (Backend)

> **Status note (repository integration).** This document is the original
> interface *proposal* written before the backend was built. The backend has
> since been implemented and is now the source of truth: see
> [`../docs/API.md`](../docs/API.md) and the ready-made client
> [`api-client.js`](api-client.js). Where the two disagree, follow
> `docs/API.md`. The `prototype/` in this folder remains a standalone
> `localStorage` demo and does **not** call the live API.
>
> | Topic | This proposal | Implemented backend (authoritative) |
> | --- | --- | --- |
> | Base URL | `http://localhost:5000/api/v1` (assumed) | `http://127.0.0.1:8000/api` |
> | Login | `POST /auth/login` with `identifier` (reg no **or** email) | `POST /auth/login/` with `email` + `password`; JWT access/refresh pair |
> | Registration | `name`, `regNo`, `phone`, `studentNumber`, `confirmPassword` | `first_name`, `last_name`, `email`, `phone_number`, optional `student_number` |
> | Place order | `items: [{meal_id, quantity}]`, `pickup_slot`, `payment_method` | `items: [{meal: <int>, quantity}]`, optional `for_date`, `note`; payment is a **separate** call |
> | Payment | Part of the order request | `POST /orders/<id>/pay/` with `method: "MPESA" \| "CARD"` (no cash option) |
> | Status values | `Placed`, `Paid`, `Preparing`, `Ready`, `Collected`, `Cancelled` | `PLACED`, `PAID`, `PREPARING`, `READY`, `COLLECTED`, `CANCELLED` |
> | `PLACED → PAID` | Allowed by the state machine | Only by a **confirmed payment**, never a direct status call |
> | Order code | `CAF-YYMMDD-NNN` | `ORD-YYYYMMDD-XXXXXX` |
> | Admin routes | `/admin/...` | `/manager/...`, plus `/meals/` and `/availability/` |
> | Errors | `{ "error": { "code", "message", "fields" } }` | `{ "detail": "..." }` or per-field arrays |

**Project:** CCS 3201 Group 3 — Campus Cafeteria Pre-order & Mobile Payment System
**Module (Member 1):** Ordering and User Management (student-facing frontend)
**Status:** ✅ Complete — prototype built at `prototype/`, 12 unit test cases passing plus system checks ST-01..ST-03.

This document is the integration contract Member 2 needs to implement the backend/API. The student UI is finished and expects the formats below. The base URL is assumed; Member 2 to confirm before integration.

---

## 1. API address and CORS

| Item | Value |
| --- | --- |
| Backend base URL | `http://localhost:5000/api/v1` — Assumed base URL — Member 2 to confirm before integration |
| Frontend origin | `http://127.0.0.1:5500` (VS Code Live Server) |

**CORS configuration (backend must allow):**
- **Allowed origin:** `http://127.0.0.1:5500`
- **Allowed methods:** `GET, POST, PATCH, OPTIONS`
- **Allowed headers:** `Content-Type, Authorization`
- Credentials are not required — authentication uses a bearer token, not cookies.

---

## 2. Login method — token-based (JWT)

| Endpoint | Method | Request body | Response |
| --- | --- | --- | --- |
| `/auth/login` | `POST` | `{ "identifier": "CT202/128904/25", "password": "demo1234" }` | `{ "token": "<jwt>", "user": { ... } }` |
| `/auth/logout` | `POST` | — (token in header) | `{ "ok": true }` |
| `/auth/me` | `GET` | — (token in header) | `{ "user": { ... } }` |

- `identifier` may be either a **registration number** or an **email address**.
- All protected routes require: `Authorization: Bearer <token>`.
- Invalid credentials → `401 Unauthorized` with the standard error format (see §6).
- Demo account for testing: `CT202/128904/25` / `demo1234` (name: Amina Jelimo Kipchoge).

---

## 3. Registration fields

`POST /auth/register` accepts:

| Field | Type | Rules / format |
| --- | --- | --- |
| `name` | string | Full name, at least 3 characters |
| `email` | string | Valid email, e.g. `amina@student.must.ac.ke`; must be unique |
| `phone` | string | Kenyan format `07...` or `2547...` (also accepts `+254...`); frontend normalises to digits |
| `studentNumber` | string | Registration number, e.g. `CT202/128904/25`; must be unique |
| `password` | string | Minimum 8 characters |
| `confirmPassword` | string | Must match `password` |

- Duplicate registration number or email → `409 Conflict` with a field-level error.
- The server must hash passwords (Argon2id or bcrypt) — never store plain text.

---

## 4. Cart / order format

`POST /orders` sends only item references and quantities:

```json
{
  "items": [
    { "meal_id": "ugali-sukuma-beef", "quantity": 2 },
    { "meal_id": "passion-juice", "quantity": 1 }
  ],
  "pickup_slot": "13:00",
  "payment_method": "mpesa"
}
```

- **The frontend never sends prices or totals.** The server looks up each `meal_id`, calculates line totals and the order total, and returns them.
- `quantity` must be an integer between 1 and 20.
- `pickup_slot` is either `"asap"` or a 24-hour time string such as `"13:00"`.
- `payment_method` is one of `mpesa`, `card`, `cash` (see §7).
- Successful response returns the created order including `id`, `code`, `total`, `status`, `createdAt`, and `timeline`.

---

## 5. Payment screen behaviour

- After placing an order, the frontend polls **`GET /orders/{id}`** every **3 seconds** for up to **~2 minutes** (≈40 requests).
- The backend must return the current order `status` in each response.
- Statuses (see §7): `Placed → Paid → Preparing → Ready → Collected`, or `Cancelled`.
- The UI shows a clear message when:
  - a payment **fails** (e.g. `paymentStatus: "failed"`), or
  - the **polling times out** before a terminal status is reached.
- For `cash`, the order stays `Placed` with `paymentStatus: "pending"` until confirmed at the counter.

---

## 6. Standard formats

**Errors** — consistent shape with the appropriate HTTP status code (400 / 401 / 403 / 404 / 409 / 422 / 500):

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Some fields need attention.",
    "fields": {
      "phone": "Use a Kenyan number such as 0712 345 678."
    }
  }
}
```

**Money** — decimal **strings** with two decimal places, never floating-point numbers:

```json
{ "total": "350.00", "subtotal": "320.00" }
```

**Times** — ISO 8601 strings (UTC):

```json
{ "createdAt": "2026-11-30T09:30:00.000Z" }
```

---

## 7. Reference data (from Member 1's `core.js`)

**Order status flow:**

| From | Allowed next states |
| --- | --- |
| `Placed` | `Paid`, `Cancelled` |
| `Paid` | `Preparing`, `Cancelled` |
| `Preparing` | `Ready` |
| `Ready` | `Collected` |
| `Collected` | — (terminal) |
| `Cancelled` | — (terminal) |

An order may only be cancelled while it is `Placed` or `Paid`.

**Payment methods:** `mpesa` (M-Pesa STK push), `card` (Visa/Mastercard), `cash` (pay at counter).

**Order code format:** `CAF-YYMMDD-NNN`, e.g. `CAF-261130-001` (server-generated, sequence per day).

---

## 8. Catering manager (admin) API — added for the admin console

The prototype now includes a role-based admin console at `prototype/index.html`. Sign in with
the admin credentials `admin@must.ac.ke` / `admin1234` in the normal sign-in form; no admin
button or credential hint is shown on the login screen. Student accounts do not see this
console. Member 2 should mirror these endpoints.

| Endpoint | Method | Purpose |
| --- | --- | --- |
| `/admin/overview` | `GET` | Counts and totals: students, meals, orders, active orders, revenue |
| `/admin/users` | `GET` | List all registered users (role included) |
| `/admin/users` | `POST` | Create a user (includes `role: "student" \| "admin"`) |
| `/admin/users/{id}` | `PATCH` | Edit name, reg no, email, phone, role |
| `/admin/users/{id}` | `DELETE` | Remove a user (must reject deleting the signed-in admin) |
| `/admin/meals` | `GET` | List the full menu catalogue |
| `/admin/meals` | `POST` | Add a meal |
| `/admin/meals/{id}` | `PATCH` | Edit a meal or toggle `available` |
| `/admin/meals/{id}` | `DELETE` | Remove a meal |
| `/admin/orders` | `GET` | List **all** orders across students (support `?status=`) |
| `/admin/orders/{id}` | `PATCH` | Advance status or cancel an order |
| `/admin/orders/{id}` | `DELETE` | Remove an order record |

- All admin routes require a valid JWT **and** `user.role === "admin"`; return `403 Forbidden` otherwise.
- The `user` object returned by login/me must include the `role` field (`student` or `admin`).
- Meal shape: `{ id, name, category, price, prepMins, emoji, tone, description, tags, available, popular }`.
- Admin status transitions must use the same state machine as §7 (no skipping states).

---

## Notes

- The current prototype uses `localStorage` only; the payment gateways in `prototype/js/app.js` (`PaymentFacade`) are mocks. Member 2 replaces them with the real M-Pesa Daraja / card calls.
- The default menu lives in `prototype/js/data.js`; admin edits are persisted under `mustCafeteria.menu.v2` and override the defaults. The backend should expose the catalogue via `GET /meals` and `GET /admin/meals` with the shape in §8.
- Admin credentials are demo-only and seeded in the browser; production must create the first admin through a secure, server-side process, never a hard-coded account.
- Nothing in this contract requires changes to the finished frontend — please raise any conflict before changing a format.
