"""
Load test for the cafeteria API. Uses only what comes with Python.

Before you start (development database only):
    python manage.py seed_demo --students 100
    python -m waitress --threads=16 --port=8000 config.wsgi:application     (see docs/TESTING.md)

Then, in another terminal:
    python tools/loadtest.py --users 100

What it measures
  Typical lunch-hour use is GRADED against the assignment targets:
    menu           95% of requests under 500 ms with 100 users online (each pauses a couple of seconds between requests)
    placing orders 95% of requests under 1000 ms with 100 students ordering over a 10-second lunch queue
  Stress tests are REPORTED, not graded, because they are harsher than real life:
    menu           100 users sending requests back to back, with no pause at all (shows capacity in requests per second)
    same-instant   100 students all ordering the same limited meal in the same moment. This one is graded on
                   CORRECTNESS: exactly the available portions are sold and nobody is oversold.

Afterwards clean up with:  python manage.py seed_demo --remove-loadtest
"""
import argparse
import json
import random
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request

MENU_P95_MS = 500
ORDER_P95_MS = 1000
PASSWORD = "Demo-pass-12345"
MEAL_LIMITED = "Load test meal"
MEAL_PLENTY = "Load test meal B"


def call(base, method, path, body=None, token=None, timeout=60):
    """Returns (status, data, milliseconds). Never raises for an HTTP error status. Status 0 = no answer."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except Exception:
        return 0, None, (time.perf_counter() - started) * 1000
    elapsed = (time.perf_counter() - started) * 1000
    try:
        parsed = json.loads(raw) if raw else None
    except ValueError:
        parsed = None
    return status, parsed, elapsed


def percentile(values, pct):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(pct / 100 * len(ordered) + 0.5)) - 1))
    return ordered[index]


def run_threads(count, work):
    results = [None] * count
    barrier = threading.Barrier(count)

    def runner(index):
        results[index] = work(index, barrier)

    threads = [threading.Thread(target=runner, args=(i,)) for i in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def show(name, rows, seconds=None):
    """rows: list of (status, milliseconds). Prints a line, returns (p95, number of errors)."""
    times = [ms for _, ms in rows]
    errors = sum(1 for code, _ in rows if code == 0 or code >= 500)
    p95 = percentile(times, 95)
    rate = f"  {len(rows) / seconds:5.0f} req/s" if seconds else ""
    print(f"  {name:<24} n={len(rows):<5} median={statistics.median(times) if times else 0:6.0f} ms  p95={p95:6.0f} ms  "
          f"p99={percentile(times, 99):6.0f} ms  max={max(times) if times else 0:6.0f} ms  errors={errors}{rate}")
    return p95, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Server address (default %(default)s)")
    parser.add_argument("--users", type=int, default=100, help="Users online at the same time (default %(default)s)")
    parser.add_argument("--think-ms", type=int, default=2000, help="Average pause between a user's requests in the typical profile (default %(default)s)")
    parser.add_argument("--menu-requests", type=int, default=10, help="Menu requests per user in the typical profile (default %(default)s)")
    parser.add_argument("--spread-seconds", type=int, default=10, help="Seconds over which the lunch queue orders (default %(default)s)")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/api"
    graded = []  # (description, passed)

    status, _, _ = call(base, "GET", "/health/")
    if status != 200:
        sys.exit(f"The server at {args.url} did not answer /api/health/ (status {status}). Is it running?")
    _, menu, _ = call(base, "GET", "/menu/")
    items = {i["name"]: i for i in (menu or {}).get("items", [])}
    limited, plenty = items.get(MEAL_LIMITED), items.get(MEAL_PLENTY)
    if limited is None:
        sys.exit(f"'{MEAL_LIMITED}' is not on today's menu. Run: python manage.py seed_demo --students {args.users}")
    stock = limited["quantity_remaining"]
    print(f"Server {args.url}   users: {args.users}   limited meal stock: {stock}\n")

    # ---- 0. one user alone: how fast is a request when nothing else is happening?
    rows = [call(base, "GET", "/menu/")[::2] for _ in range(30)]
    print("1. One user alone")
    show("GET /api/menu/", rows)
    print()

    # ---- 1. typical use: 100 users online, each pausing between requests
    think = args.think_ms / 1000

    def browse(index, barrier):
        barrier.wait()
        time.sleep(random.uniform(0, think))  # people do not all start in the same millisecond
        out = []
        for _ in range(args.menu_requests):
            code, _, ms = call(base, "GET", "/menu/")
            out.append((code, ms))
            time.sleep(random.uniform(0.5 * think, 1.5 * think))
        return out

    started = time.perf_counter()
    rows = [row for chunk in run_threads(args.users, browse) for row in chunk]
    print(f"2. Typical use: {args.users} users online, about {args.think_ms} ms between a user's requests")
    p95, errors = show("GET /api/menu/", rows, time.perf_counter() - started)
    graded.append((f"menu p95 under {MENU_P95_MS} ms in typical use", p95 < MENU_P95_MS and errors == 0))
    print()

    # ---- 2. stress: no pauses at all
    def hammer(index, barrier):
        barrier.wait()
        return [call(base, "GET", "/menu/")[::2] for _ in range(20)]

    started = time.perf_counter()
    rows = [row for chunk in run_threads(args.users, hammer) for row in chunk]
    print(f"3. Stress (not graded): {args.users} users sending requests back to back")
    show("GET /api/menu/", rows, time.perf_counter() - started)
    print("  This shows capacity. Real students pause between requests.\n")

    # ---- 3. everyone logs in (a few at a time: checking a password is slow on purpose)
    tokens = [None] * args.users
    login_times = []
    lock = threading.Lock()
    pending = list(range(args.users))

    def login_worker():
        while True:
            with lock:
                if not pending:
                    return
                n = pending.pop()
            code, data, ms = call(base, "POST", "/auth/login/", {"email": f"load{n + 1}@loadtest.local", "password": PASSWORD})
            with lock:
                login_times.append(ms)
                if code == 200:
                    tokens[n] = data["access"]

    workers = [threading.Thread(target=login_worker) for _ in range(8)]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    logged_in = sum(1 for t in tokens if t)
    print(f"4. Logins: {logged_in}/{args.users} succeeded, median {statistics.median(login_times):.0f} ms each (8 at a time; hashing a password is slow on purpose)\n")
    if logged_in == 0:
        sys.exit("No one could log in. Did you run seed_demo --students?")

    # ---- 4. a lunch queue: orders spread over a few seconds
    if plenty is not None:
        def queue_up(index, barrier):
            if not tokens[index]:
                return None
            barrier.wait()
            time.sleep(random.uniform(0, args.spread_seconds))
            code, _, ms = call(base, "POST", "/orders/", {"items": [{"meal": plenty["meal_id"], "quantity": 1}]}, token=tokens[index])
            return code, ms

        rows = [r for r in run_threads(args.users, queue_up) if r]
        print(f"5. Lunch queue: {len(rows)} students placing an order over {args.spread_seconds} seconds")
        p95, errors = show("POST /api/orders/", rows)
        made = sum(1 for code, _ in rows if code == 201)
        graded.append((f"order p95 under {ORDER_P95_MS} ms in a lunch queue", p95 < ORDER_P95_MS and errors == 0))
        graded.append((f"every queued order succeeded ({made}/{len(rows)})", made == len(rows)))
        print()
    else:
        print(f"5. Lunch queue skipped: '{MEAL_PLENTY}' is not on the menu (run seed_demo --remove-loadtest, then seed_demo --students {args.users}).\n")

    # ---- 5. the worst case: everyone orders the same limited meal at the same instant
    def same_instant(index, barrier):
        if not tokens[index]:
            return None
        barrier.wait()
        return call(base, "POST", "/orders/", {"items": [{"meal": limited["meal_id"], "quantity": 1}]}, token=tokens[index])

    results = [r for r in run_threads(args.users, same_instant) if r]
    codes = [r[0] for r in results]
    created, refused = codes.count(201), codes.count(409)
    print(f"6. Stress (latency not graded): {len(results)} students order the same {stock}-portion meal in the same instant")
    _, errors = show("POST /api/orders/", [(r[0], r[2]) for r in results])
    print(f"  orders created: {created}   refused as sold out (409): {refused}   other: {len(codes) - created - refused}")
    expected = min(stock, logged_in)
    _, after, _ = call(base, "GET", "/menu/")
    left = next(i for i in after["items"] if i["name"] == MEAL_LIMITED)["quantity_remaining"]
    graded.append(("nobody is oversold (orders created never exceed the stock)", created <= stock and left == stock - created and left >= 0))
    graded.append((f"exactly {expected} orders succeeded and the rest were refused politely", created == expected and errors == 0))
    print()

    print("RESULTS")
    for text, passed in graded:
        print(f"  {'PASS' if passed else 'FAIL'}  {text}")
    ok = all(passed for _, passed in graded)
    print("\n" + ("ALL TARGETS MET" if ok else "SOMETHING FAILED (see above)"))
    print("Clean up with: python manage.py seed_demo --remove-loadtest")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
