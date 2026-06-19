#!/usr/bin/env python3
"""
Regime / changepoint probe for the Quantum Hardware Observatory
===============================================================

Purpose
-------
Before committing to epoch-conditional correlation analysis, we need to know
how often each processor is RE-TUNED, because re-tunes replace the noise
structure rather than drift it. A re-tune shows up as a coordinated, multi-MHz
jump in many qubits' frequencies on a single date — distinct from the small
daily drift of routine recalibration.

This script does two phases:

  1. COLLECT  — walk each processor day-by-day from its online date to today,
                pull the per-qubit frequency vector, and append to a CSV.
                Crash-safe and resumable: re-running continues where it stopped.
                Reads only calibration metadata — ZERO quantum runtime.

  2. ANALYZE  — load each frequency panel, find dates where a large fraction of
                qubits jump simultaneously (regime boundaries), segment the
                timeline into stationary epochs, and report epoch lengths and
                how many epochs have enough snapshots for gamma < 1 (N > p=156).

Usage
-----
    python probe_regimes.py --out ./freq_panels
    python probe_regimes.py --out ./freq_panels --analyze-only   # skip pulling

Tune detection with --jump-sigma (per-qubit robustness) and --jump-frac
(fraction of qubits that must move together to call it a regime edge).
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

try:
    from qiskit_ibm_runtime import QiskitRuntimeService
    try:
        from qiskit_ibm_runtime.api.exceptions import RequestsApiError
    except ImportError:
        RequestsApiError = Exception
except ImportError:
    QiskitRuntimeService = None  # allows --analyze-only without the SDK

# Known online horizons from the binary-search probe (days back from "now").
# Used as a hard floor so COLLECT terminates even if a 404 is missed.
HORIZON_DAYS = {"ibm_kingston": 470, "ibm_marrakesh": 630, "ibm_fez": 775}
PROCESSORS = list(HORIZON_DAYS)
N_QUBITS = 156  # p, for the gamma<1 check

FLUSH_EVERY = 25  # save partial panel every N new snapshots


# --------------------------------------------------------------------------- #
# Phase 1: COLLECT
# --------------------------------------------------------------------------- #

def collect_panel(service, name: str, csv_path: Path):
    backend = service.backend(name)
    now = datetime.now(timezone.utc)

    # Resume: load whatever is already on disk and start past the oldest row.
    rows: dict[str, dict] = {}
    start_days_back = 0
    if csv_path.exists():
        existing = pd.read_csv(csv_path)
        for _, r in existing.iterrows():
            rows[r["calibration_date"]] = r.to_dict()
        if rows:
            oldest = min(datetime.fromisoformat(d).date() for d in rows)
            start_days_back = (now.date() - oldest).days + 1
            print(f"  [{name}] resuming: {len(rows)} snapshots on disk, "
                  f"continuing from -{start_days_back}d")

    horizon = HORIZON_DAYS[name]
    new_since_flush = 0

    for days_back in range(start_days_back, horizon + 5):
        dt = now - timedelta(days=days_back)
        try:
            props = backend.properties(datetime=dt)
        except RequestsApiError:
            print(f"  [{name}] -{days_back}d -> backend not found (online edge); stopping")
            break
        except Exception as exc:  # transient network/server error: skip this day
            print(f"  [{name}] -{days_back}d -> error ({type(exc).__name__}); skipping")
            continue
        if props is None:
            continue

        cal_date = props.last_update_date.date().isoformat()
        if cal_date in rows:          # daily cadence reused this snapshot: gap day
            continue

        freqs = {}
        for q in range(N_QUBITS):
            try:
                freqs[f"q{q}"] = props.frequency(q)   # Hz
            except Exception:
                freqs[f"q{q}"] = np.nan
        rows[cal_date] = {"calibration_date": cal_date, **freqs}
        new_since_flush += 1

        if len(rows) % 10 == 0:
            print(f"  [{name}] -{days_back:>4}d  collected {len(rows)} snapshots "
                  f"(oldest {cal_date})")
        if new_since_flush >= FLUSH_EVERY:
            _flush(rows, csv_path)
            new_since_flush = 0

    _flush(rows, csv_path)
    print(f"  [{name}] done: {len(rows)} unique snapshots -> {csv_path.name}")


def _flush(rows: dict, csv_path: Path):
    df = pd.DataFrame(sorted(rows.values(), key=lambda r: r["calibration_date"]))
    df.to_csv(csv_path, index=False)


# --------------------------------------------------------------------------- #
# Phase 2: ANALYZE
# --------------------------------------------------------------------------- #

def analyze_panel(name: str, csv_path: Path, jump_sigma: float, jump_frac: float):
    if not csv_path.exists():
        print(f"  [{name}] no panel at {csv_path}; skipping")
        return

    df = pd.read_csv(csv_path).sort_values("calibration_date").reset_index(drop=True)
    dates = pd.to_datetime(df["calibration_date"]).dt.date.tolist()
    F = df.drop(columns="calibration_date").to_numpy(dtype=float)  # (T, 156) Hz
    T = len(dates)
    if T < 3:
        print(f"  [{name}] only {T} snapshots; not enough to segment")
        return

    # Per-qubit day-to-day frequency change, and a robust per-qubit scale.
    dF = np.diff(F, axis=0)                                   # (T-1, 156)
    scale = 1.4826 * np.nanmedian(np.abs(dF - np.nanmedian(dF, axis=0)), axis=0)
    scale[scale == 0] = np.nan                               # avoid div-by-zero

    boundaries = []
    for t in range(dF.shape[0]):
        delta = np.abs(dF[t]) / scale                        # per-qubit z-like
        valid = np.isfinite(delta)
        if valid.sum() == 0:
            continue
        jumpers = (delta[valid] > jump_sigma).sum()
        frac = jumpers / valid.sum()
        if frac >= jump_frac:
            med_mhz = np.nanmedian(np.abs(dF[t])[np.isfinite(dF[t])]) / 1e6
            boundaries.append((t + 1, dates[t + 1], jumpers, frac, med_mhz))

    # Segment the timeline at boundaries into epochs.
    edges = [0] + [b[0] for b in boundaries] + [T]
    epochs = []
    for a, b in zip(edges[:-1], edges[1:]):
        span_days = (dates[b - 1] - dates[a]).days
        epochs.append((dates[a], dates[b - 1], b - a, span_days))

    print(f"\n=== {name} ===")
    print(f"  snapshots: {T}   span: {dates[0]} -> {dates[-1]} "
          f"({(dates[-1]-dates[0]).days} calendar days)")
    print(f"  regime boundaries detected: {len(boundaries)} "
          f"(jump>{jump_sigma}sigma on >={jump_frac:.0%} of qubits)")
    for t, d, j, fr, mhz in boundaries:
        print(f"    {d}: {j} qubits jumped ({fr:.0%}), median |df| ~ {mhz:.2f} MHz")

    lengths = [e[2] for e in epochs]
    usable = sum(1 for n in lengths if n > N_QUBITS)
    print(f"  epochs: {len(epochs)}   "
          f"snapshot counts min/median/max = "
          f"{min(lengths)}/{int(np.median(lengths))}/{max(lengths)}")
    print(f"  epochs with N > p=156 (gamma<1 holds WITHIN epoch): {usable}/{len(epochs)}")
    if usable == 0:
        print("  >> WARNING: no epoch is long enough for gamma<1. "
              "Epoch-conditional analysis would be data-starved.")
    print("  epoch table (start, end, snapshots, calendar days):")
    for s, e, n, cd in epochs:
        flag = "  <-- usable" if n > N_QUBITS else ""
        print(f"    {s} -> {e}   N={n:<4} ({cd}d){flag}")


# --------------------------------------------------------------------------- #

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("./freq_panels"))
    ap.add_argument("--analyze-only", action="store_true")
    ap.add_argument("--jump-sigma", type=float, default=6.0,
                    help="per-qubit robust-z threshold to count a qubit as 'jumped'")
    ap.add_argument("--jump-frac", type=float, default=0.15,
                    help="fraction of qubits that must jump together to mark a regime edge")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    if not args.analyze_only:
        if QiskitRuntimeService is None:
            sys.exit("qiskit-ibm-runtime not installed; use --analyze-only or install it")
        service = QiskitRuntimeService()
        for name in PROCESSORS:
            print(f"\nCOLLECT {name}")
            collect_panel(service, name, args.out / f"freq_panel_{name}.csv")

    print("\n" + "=" * 60 + "\nANALYSIS\n" + "=" * 60)
    for name in PROCESSORS:
        analyze_panel(name, args.out / f"freq_panel_{name}.csv",
                      args.jump_sigma, args.jump_frac)


if __name__ == "__main__":
    main()
