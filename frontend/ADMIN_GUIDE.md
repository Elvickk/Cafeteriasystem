# Catering Manager (Admin) Console — How to Access

**Project:** CCS 3201 Group 3 — Campus Cafeteria Pre-order & Mobile Payment System
**Applies to:** `prototype/` (the working browser prototype)  
**Works on:** desktop and mobile browsers.

---

## 1. Sign in

1. Start the prototype with VS Code **Live Server** (or any static server) so the address is
   `http://127.0.0.1:5500/index.html`.
2. Type the admin credentials in the normal sign-in box: `admin@must.ac.ke` /
   `admin1234`. There is deliberately **no admin button or credential hint on the
   login screen** so classmates cannot enter the console with one click — keep
   these credentials private.
3. The admin console opens on the **Database overview** page. A `Catering manager` badge
   appears in the top bar and the sidebar shows the admin account.

> The demo admin account exists only in this browser's `localStorage`. It is
> intentional for the assignment demo; a production system would create the first
> admin on the server, never in client code.

If the sign-in fails, first try **Profile → Reset prototype data** in the student
view and sign in again. If no student session is reachable, clear site data for
`127.0.0.1:5500`, reload, and then sign in again.

---

## 2. What you can do

| Tab | Capabilities |
| --- | --- |
| **Overview** | Live counts (students, menu items, orders, revenue), recent six orders, storage key list, **Export JSON** snapshot, **Reset all data** |
| **Registered users** | Search, view all accounts with role/order count/joined date, **Add user**, **Edit** (any user's role can be changed), **Delete** (only self-delete is blocked) |
| **Menu catalogue** | Search, view all meals with price/prep/availability, **Add meal**, **Edit**, toggle **Available / Sold out**, **Delete** |
| **All orders** | Filter by All / Active / Completed / Cancelled, search by code or student, **advance status**, **cancel**, **delete** |

The top-bar search filters the current admin tab. Changes are written to the same
`localStorage` keys the student app reads, so after an edit you can click
**Preview student site** and reload to see the new menu/user data in the student view.

---

## 3. Storage keys used

| Key | Contents |
| --- | --- |
| `mustCafeteria.users.v2` | Registered users, including the admin account and `role` field |
| `mustCafeteria.menu.v2` | Editable menu catalogue (overrides the defaults in `js/data.js`) |
| `mustCafeteria.orders.v2` | All orders across all students |
| `mustCafeteria.session.v2` | Signed-in user id (student or admin) |
| `mustCafeteria.cart.v2.<userId>` | Per-student cart |

Legacy `.v1` keys from the earlier demo identity are removed automatically on load.

---

## 4. Access control

- Access is based on `user.role === "admin"`, not on a hidden button or URL trick.
- Student accounts cannot open `#/admin/...`; they are returned to the login screen.
- Admin routes are specified as `403 Forbidden` in the API contract until a backend verifies the
  role server-side — see **API_CONTRACT.md §8** for the endpoints Member 2 must implement.
  This enforcement is pending in Member 2's backend; the prototype checks the role only in the browser.
- Any user's role can be changed in **Registered users**, including the seeded admin account.
  The only blocked action is self-delete: the signed-in admin cannot delete their own account.

---

## 5. Demo path for the presentation

1. Login screen → type `admin@must.ac.ke` / `admin1234` and submit.
2. Show **Overview** counts and recent orders.
3. Open **Registered users** → point out the new registration and role column.
4. Open **Menu catalogue** → mark one meal **Sold out**, then use
   **Preview student site** to show it greyed out / unavailable.
5. Return to admin via sign out → **Catering manager sign in**, then show
   **All orders** and advance an order from `Paid` to `Preparing`.

This demonstrates role-based access, live database monitoring, and controlled
record changes without needing the backend running.
