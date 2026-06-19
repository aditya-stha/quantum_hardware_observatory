#!/usr/bin/env python3
"""
T1 panel pull — marrakesh, backend_version 1.0.21 window
========================================================

Pulls the per-qubit T1 vector for every daily snapshot whose backend_version
is 1.0.21, from now backward, and saves a (date x 156-qubit) panel to CSV.
Version is read per-snapshot and filtered explicitly — we do NOT assume the
boundary date. Walks newest->oldest and stops at the first older version
(versions are monotone going back).

Metadata reads only — ZERO quantum runtime. Resumable; flushes as it goes.

    python pull_t1_panel.py --out ./spike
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

BACKEND = "ibm_marrakesh"
TARGET_VERSION = "1.0.21"
N_QUBITS = 156
MAX_LOOKBACK = 130      # 1.0.21 began ~2026-02-24 (~115 days); pad for safety
FLUSH_EVERY = 15


def safe_t1(props, q):
    try:
        return props.qubit_property(q)["T1"][0]   # seconds
    except Exception:
        return np.nan


def save(rows: dict, path: Path):
    recs = [{"calibration_date": d, **{f"q{i}": vec[i] for i in range(N_QUBITS)}}
            for d, vec in sorted(rows.items())]
    pd.DataFrame(recs).to_csv(path, index=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("./spike"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"t1_panel_{BACKEND}_{TARGET_VERSION}.csv"

    service = QiskitRuntimeService()
    backend = service.backend(BACKEND)
    now = datetime.now(timezone.utc)

    rows: dict[str, np.ndarray] = {}
    if path.exists():                      # resume
        ex = pd.read_csv(path)
        for _, r in ex.iterrows():
            rows[r["calibration_date"]] = r[[f"q{i}" for i in range(N_QUBITS)]].to_numpy(float)
        print(f"resuming: {len(rows)} snapshots already on disk")

    collected_any = len(rows) > 0
    since_flush = 0
    for db in range(MAX_LOOKBACK):
        dt = now - timedelta(days=db)
        try:
            p = backend.properties(datetime=dt)
        except RequestsApiError:
            print(f"-{db}d: online edge reached; stopping")
            break
        except Exception as e:
            print(f"-{db}d: {type(e).__name__}; skipping")
            continue
        if p is None:
            continue

        ver = p.to_dict().get("backend_version")
        if ver != TARGET_VERSION:
            if collected_any:
                print(f"-{db}d: version {ver} (older config); stopping at 1.0.21 boundary")
                break
            continue

        cal = p.last_update_date.date().isoformat()
        if cal in rows:                    # gap day: reused snapshot
            continue

        rows[cal] = np.array([safe_t1(p, q) for q in range(N_QUBITS)])
        collected_any = True
        since_flush += 1
        if len(rows) % 5 == 0:
            print(f"-{db:>3}d  {cal}  collected {len(rows)}")
        if since_flush >= FLUSH_EVERY:
            save(rows, path); since_flush = 0

    save(rows, path)
    dates = sorted(rows)
    if dates:
        span = (datetime.fromisoformat(dates[-1]).date()
                - datetime.fromisoformat(dates[0]).date()).days
        print(f"\nDone. {len(rows)} snapshots, {dates[0]} -> {dates[-1]} "
              f"({span} calendar days) -> {path}")
    else:
        print("No 1.0.21 snapshots collected.")


if __name__ == "__main__":
    main()
