#!/usr/bin/env python3
"""
Probe 1 — retention / online-date horizon
=========================================
Finds how far back backend.properties(datetime=) reaches for each processor,
via exponential-then-binary search. A 404 ("backend not found") marks the
device's ONLINE date, not a retention wall. Metadata reads only (no runtime).

Finding (2026-06): kingston 2025-03-15 (~460d), marrakesh 2024-10-08 (~619d),
fez 2024-05-16 (~764d). The v5 assumption of ~30-day retention was wrong.
"""
from datetime import datetime, timedelta, timezone
from qiskit_ibm_runtime import QiskitRuntimeService
try:
    from qiskit_ibm_runtime.api.exceptions import RequestsApiError
except ImportError:
    RequestsApiError = Exception

service = QiskitRuntimeService()
now = datetime.now(timezone.utc)


def snap(backend, days_back):
    try:
        p = backend.properties(datetime=now - timedelta(days=days_back))
    except RequestsApiError:        # 404 => device didn't exist yet
        return None
    return p.last_update_date.date() if p else None


def find_horizon(name):
    backend = service.backend(name)
    print(f"\n=== {name} ===")
    lo, hi, d = 0, None, 30
    while True:                     # exponential search for first failure
        date = snap(backend, d)
        print(f"-{d:>4}d -> {date or 'not found (edge)'}")
        if date is None:
            hi = d; break
        lo = d
        if d > 2048: break
        d *= 2
    if hi is None:
        print(f"history exceeds {lo} days"); return
    while hi - lo > 1:              # binary search the exact edge
        mid = (lo + hi) // 2
        date = snap(backend, mid)
        print(f"-{mid:>4}d -> {date or 'not found (edge)'}")
        if date is None: hi = mid
        else: lo = mid
    print(f"oldest retrievable ~= {lo} days back ({snap(backend, lo)})")


if __name__ == "__main__":
    for n in ["ibm_kingston", "ibm_marrakesh", "ibm_fez"]:
        find_horizon(n)
