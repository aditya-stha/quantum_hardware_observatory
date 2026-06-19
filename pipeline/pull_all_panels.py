#!/usr/bin/env python3
"""
Pull T1 panels for all three Heron r2 processors over a COMMON recent window.
Same calendar span for each so the structures are comparable. Resumable;
metadata reads only (zero quantum runtime).

    python pull_all_panels.py --out ./spike --days 120
"""
from __future__ import annotations
import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from qiskit_ibm_runtime import QiskitRuntimeService
try:
    from qiskit_ibm_runtime.api.exceptions import RequestsApiError
except ImportError:
    RequestsApiError = Exception

PROCESSORS = ["ibm_marrakesh", "ibm_kingston", "ibm_fez"]
N_QUBITS = 156
FLUSH_EVERY = 20


def safe_t1(p, q):
    try:
        return p.qubit_property(q)["T1"][0]
    except Exception:
        return np.nan


def save(rows, path):
    recs = [{"calibration_date": d, "backend_version": v,
             **{f"q{i}": vec[i] for i in range(N_QUBITS)}}
            for d, (v, vec) in sorted(rows.items())]
    pd.DataFrame(recs).to_csv(path, index=False)


def pull(service, name, window, out):
    path = out / f"t1_panel_{name}.csv"
    backend = service.backend(name)
    now = datetime.now(timezone.utc)

    rows = {}
    if path.exists():
        ex = pd.read_csv(path)
        for _, r in ex.iterrows():
            rows[r["calibration_date"]] = (
                r.get("backend_version"),
                r[[f"q{i}" for i in range(N_QUBITS)]].to_numpy(float))
        print(f"  [{name}] resume: {len(rows)} snapshots on disk")

    since = 0
    for db in range(window + 1):
        dt = now - timedelta(days=db)
        try:
            p = backend.properties(datetime=dt)
        except RequestsApiError:
            print(f"  [{name}] -{db}d online edge; stopping"); break
        except Exception as e:
            print(f"  [{name}] -{db}d {type(e).__name__}; skip"); continue
        if p is None:
            continue
        cal = p.last_update_date.date().isoformat()
        if cal in rows:
            continue
        ver = p.to_dict().get("backend_version")
        rows[cal] = (ver, np.array([safe_t1(p, q) for q in range(N_QUBITS)]))
        since += 1
        if len(rows) % 10 == 0:
            print(f"  [{name}] -{db:>3}d {cal} ({len(rows)})")
        if since >= FLUSH_EVERY:
            save(rows, path); since = 0
    save(rows, path)
    print(f"  [{name}] done: {len(rows)} snapshots -> {path}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("./spike"))
    ap.add_argument("--days", type=int, default=120)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    service = QiskitRuntimeService()
    for name in PROCESSORS:
        print(f"\nPULL {name}")
        pull(service, name, args.days, args.out)


if __name__ == "__main__":
    main()
