"""
Load test for the cafeteria API. Uses only what comes with Python.

Before you start (development database only):
    python manage.py seed_demo --students 100
    python -m waitress --threads=16 --port=8000 config.wsgi:application     (see docs/TESTING.md)

Then, in another terminal:
    python tools/loadtest.py --users 100

It checks the targets in the assignment:
    menu           95% of requests under 500 ms with 100 users at once
    placing orders 95% of requests under 1000 ms, and nobody is sold a portion that does not exist

Afterwards clean up with:  python manage.py seed_demo --remove-loadtest
"""
import argparse
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request

MENU_P95_MS = 500
ORDER_P95_MS = 1000
PASSWORD = "Demo-pass-12345"
LOAD_MEAL = "Load test meal"


def call(base, method, path, body=None, token=None, timeout=30):
    """Returns (status, data, milliseconds). Never raises for an HTTP error status."""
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


def summary(name, times, statuses):
    errors = sum(1 for s in statuses if s == 0 or s >= 500)
    print(f"  {name:<22} n={len(times):<5} median={statistics.median(times) if times else 0:7.0f} ms  "
          f"p95={percentile(times, 95):7.0f} ms  p99={percentile(times, 99):7.0f} ms  max={max(times) if times else 0:7.0f} ms  errors={errors}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Server address (default %(default)s)")
    parser.add_argument("--users", type=int, default=100, help="Users at the same time (default %(default)s)")
    parser.add_argument("--menu-requests", type=int, default=20, help="Menu requests per user (default %(default)s)")
    args = parser.parse_args()
    base = args.url.rstrip("/") + "/api"
    ok = True

    status, _, _ = call(base, "GET", "/health/")
    if status != 200:
        sys.exit(f"The server at {args.url} did not answer /api/health/ (status {status}). Is it running?")

    status, menu, _ = call(base, "GET", "/menu/")
    meal = next((i for i in (menu or {}).get("items", []) if i["name"] == LOAD_MEAL), None)
    if meal is None:
        sys.exit(f"'{LOAD_MEAL}' is not on today's menu. Run: python manage.py seed_demo --students {args.users}")
    stock = meal["quantity_remaining"]
    print(f"Server {args.url}   users: {args.users}   '{LOAD_MEAL}' stock: {stock}\n")

    # ---- 1. everyone reads the menu, repeatedly, at the same moment
    def read_menu(index, barrier):
        barrier.wait()
        out = []
        for _ in range(args.menu_requests):
            code, _, ms = call(base, "GET", "/menu/")
            out.append((code, ms))
        return out

    rows = [row for chunk in run_threads(args.users, read_menu) for row in chunk]
    print("Menu")
    errors = summary("GET /api/menu/", [ms for _, ms in rows], [c for c, _ in rows])
    menu_p95 = percentile([ms for _, ms in rows], 95)
    passed = menu_p95 < MENU_P95_MS and errors == 0
    ok &= passed
    print(f"  target: p95 under {MENU_P95_MS} ms ........ {'PASS' if passed else 'FAIL'}\n")

    # ---- 2. everyone logs in (a few at a time: password checking is slow on purpose)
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
    print(f"Logins: {logged_in}/{args.users} succeeded (median {statistics.median(login_times):.0f} ms each)\n")
    if logged_in == 0:
        sys.exit("No one could log in. Did you run seed_demo --students?")

    # ---- 3. everyone orders the same limited meal at the same moment
    def place(index, barrier):
        if not tokens[index]:
            return None
        barrier.wait()
        return call(base, "POST", "/orders/", {"items": [{"meal": meal["meal_id"], "quantity": 1}]}, token=tokens[index])

    results = [r for r in run_threads(args.users, place) if r]
    codes = [r[0] for r in results]
    created, refused = codes.count(201), codes.count(409)
    print("Placing orders (all at the same moment)")
    errors = summary("POST /api/orders/", [r[2] for r in results], codes)
    order_p95 = percentile([r[2] for r in results], 95)
    passed = order_p95 < ORDER_P95_MS and errors == 0
    ok &= passed
    print(f"  target: p95 under {ORDER_P95_MS} ms ....... {'PASS' if passed else 'FAIL'}")
    print(f"  orders created: {created}   refused as sold out (409): {refused}   other: {len(codes) - created - refused}")

    expected = min(stock, logged_in)
    _, after, _ = call(base, "GET", "/menu/")
    left = next(i for i in after["items"] if i["name"] == LOAD_MEAL)["quantity_remaining"]
    no_oversell = created <= stock and left == stock - created and left >= 0
    exact = created == expected
    ok &= no_oversell and exact
    print(f"  no oversell (created <= stock, stock left = {left}) ... {'PASS' if no_oversell else 'FAIL'}")
    print(f"  exactly {expected} orders succeeded ................. {'PASS' if exact else 'FAIL'}\n")

    print("RESULT:", "ALL TARGETS MET" if ok else "SOMETHING FAILED (see above)")
    print("Clean up with: python manage.py seed_demo --remove-loadtest")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
