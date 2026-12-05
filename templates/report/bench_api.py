"""HTTP load client (stdlib): N threads, persistent connections, fixed duration per endpoint.
usage: bench_api.py HOST PORT CONCURRENCY SECONDS WARMUP_SECONDS  -> one JSON line"""
import http.client
import json
import statistics
import sys
import threading
import time

host, port, conc, secs, warm = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5])
PATHS = {"healthz": "/healthz", "items (50)": "/api/v1/items?limit=50", "search q=agent": "/api/v1/items?q=agent&limit=20",
         "topics": "/api/v1/topics", "rss feed (50)": "/feed.xml?limit=50"}


def worker(path, stop_at, record, lats, errs):
    c = http.client.HTTPConnection(host, port, timeout=10)
    while time.perf_counter() < stop_at:
        t = time.perf_counter()
        try:
            c.request("GET", path)
            r = c.getresponse()
            r.read()
            ok = r.status == 200
        except Exception:
            ok = False
            c.close()
            c = http.client.HTTPConnection(host, port, timeout=10)
        d = time.perf_counter() - t
        if record[0]:
            (lats if ok else errs).append(d)


res = {}
for name, path in PATHS.items():
    lats, errs, record = [], [], [False]
    stop = time.perf_counter() + warm + secs
    ths = [threading.Thread(target=worker, args=(path, stop, record, lats, errs)) for _ in range(conc)]
    for t in ths:
        t.start()
    time.sleep(warm)
    record[0] = True
    t0 = time.perf_counter()
    for t in ths:
        t.join()
    el = time.perf_counter() - t0
    lats.sort()
    q = lambda p: round(lats[min(len(lats) - 1, int(p * len(lats)))] * 1000, 3) if lats else None
    res[name] = {"rps": round(len(lats) / el, 1), "p50_ms": q(0.50), "p95_ms": q(0.95), "p99_ms": q(0.99),
                 "errors": len(errs), "n": len(lats)}
print(json.dumps(res))
