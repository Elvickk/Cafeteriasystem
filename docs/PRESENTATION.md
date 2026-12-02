# Presentation notes: where each graded part lives in the project

Use this as a script. Each section says what to show and where the evidence is.

## 1. Process and plan (Scrum)

* Why Scrum: the requirements were uncertain at first (payment providers, what staff need), the team is
  four students with short cycles, and each phase gave something that could be run and tested.
* Backend increments (the sprints): accounts and menu, orders and the state machine, payments (M-Pesa, then
  card), back office, security and performance, deployment.
* Each increment ended with passing tests and a commit. Show `git log`.
* Roles: Member 1 frontend, Member 2 backend (this repository), others per the group's plan.

## 2. Requirements (SRS)

Stakeholders: students, cafeteria staff (cashiers and cooks), the catering manager, the mobile-money provider.

Measurable non-functional requirements and the evidence for each:

| Requirement | Target | Evidence |
|---|---|---|
| Menu response | 95% under 500 ms with 100 concurrent users | `tools/loadtest.py`, results in `docs/TESTING.md` |
| Order creation | under 1 second | same load test |
| Order marked Paid after payment callback | within 10 seconds | `apps/payments/tests` (callback tests) and load test |
| Duplicate payments | zero | unique reference, locked callback handling, concurrency tests |
| No overselling of stock | zero | `apps/orders/tests/test_concurrency.py`, load test "nobody is oversold" |

## 3. Modelling and design

**State diagram of one order** (also drawn in `docs/order-state-diagram.mmd`):

```mermaid
stateDiagram-v2
    [*] --> Placed
    Placed --> Paid: payment confirmed
    Placed --> Cancelled: student cancels / unpaid too long
    Paid --> Preparing: staff starts cooking
    Paid --> Cancelled: staff cancels (refund by hand)
    Preparing --> Ready: staff marks ready
    Ready --> Collected: pickup code checked
    Collected --> [*]
    Cancelled --> [*]
```

Check the exact transition list against `can_move_to` in `apps/orders/models.py` (the Preparing and Ready cancel arrows are the ones to confirm) before presenting, and edit this diagram
if the code allows more or fewer moves.

**Facade pattern class diagram**: `docs/payment-facade-class-diagram.png`. `PaymentFacade` is the one
entry point the order views use. It hides `MpesaPaymentService` and `CardPaymentService`, so adding a third
gateway means adding one class, not changing the views. Sequence of a payment: `docs/payment-flow-sequence.png`.

Design points to say out loud:
* A payment is created first, then the gateway is called, then the result is saved (three steps), so a
  crash never loses a payment.
* Callbacks are idempotent: the same message twice changes nothing.
* Rows are locked in a fixed order, which prevents deadlocks and double payments.

## 4. Testing

* 282 automated tests, run with `manage.py test`.
* Unit tests (services, state machine), API tests (every endpoint and role), concurrency tests (stock,
  double payment), security tests (every endpoint requires the right role, rate limits), gateway tests with
  faked M-Pesa and Paystack responses.
* Load test for the performance requirements. Live sandbox tests in `docs/LIVE-TEST.md`.

## 5. Estimation, quality and configuration management

* Estimation: size each phase by the number of endpoints, models and tests it needed; compare estimate and
  actual in your group's table (fill in your real hours; do not invent them).
* Quality: tests, code review before each delivery (name clashes, locking), security notes in `docs/SECURITY.md`,
  known limits stated honestly.
* Configuration management: git with a commit per phase, `.env` for secrets (never committed),
  `requirements.txt` for exact dependencies, settings split into development and production,
  `deploy/` files so the server can be rebuilt.

## Demo order (about 5 minutes)

1. Login as student, view menu, place an order.
2. Pay by M-Pesa (sandbox) or card test mode; show the order become Paid.
3. Login as staff, see the queue, move the order to Preparing, Ready, Collected.
4. Login as manager, show a payment needing attention and the sales report.
5. Show the load test result: ALL TARGETS MET.
