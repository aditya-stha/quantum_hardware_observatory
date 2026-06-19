#!/usr/bin/env python3
"""
Quantum Hardware Observatory — Calibration Extraction
=====================================================

Pulls daily calibration snapshots for three IBM Quantum Heron r2 processors
over a configurable historical window and writes three clean CSVs:

    calibrations.csv       per-qubit measurements   (7 columns + meta)
    gate_calibrations.csv  per-pair CZ measurements  (2 columns + meta)
    coupling_map.csv       static topology (pulled once per processor)

Accessing calibration metadata consumes ZERO quantum runtime — this only
reads BackendProperties, never submits a circuit.

Usage:
    python extract_calibrations.py --days 30 --out ./data

Requires:
    pip install qiskit-ibm-runtime pandas
    A saved account:  QiskitRuntimeService.save_account(channel=..., token=...)
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

try:
    from qiskit_ibm_runtime import QiskitRuntimeService
except ImportError:
    sys.exit("qiskit-ibm-runtime not installed. Run: pip install qiskit-ibm-runtime")


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

PROCESSORS = ["ibm_kingston", "ibm_fez", "ibm_marrakesh"]

# Seconds -> microseconds for coherence times; seconds -> nanoseconds for gates.
S_TO_US = 1e6
S_TO_NS = 1e9

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("extract")


# --------------------------------------------------------------------------- #
# Defensive single-field readers
#
# IBM properties are mostly well-behaved, but across 468 qubits x 30 days a
# handful of cells will be missing or malformed. Each reader returns None on
# failure and lets the row continue, so one bad value never kills the pull.
# --------------------------------------------------------------------------- #

def safe(fn, *args):
    """Call fn(*args); return None on any exception."""
    try:
        return fn(*args)
    except Exception:  # noqa: BLE001 - intentionally broad for robustness
        return None


def read_qubit_row(props, q: int) -> dict:
    """Extract the 7 per-qubit measurements for a single qubit index."""
    t1_s = safe(props.t1, q)
    t2_s = safe(props.t2, q)

    # measure_2_error is not a first-class BackendProperties accessor.
    # It lives in qubit_property under various names depending on backend
    # firmware. Try the common keys; fall back to None and flag in the warehouse.
    measure_2 = None
    for key in ("measure_2_error", "readout_error_2", "prob_meas_2_prep_1"):
        val = safe(lambda k=key: props.qubit_property(q, k)[0])
        if val is not None:
            measure_2 = val
            break

    return {
        "qubit_index": q,
        "T1": t1_s * S_TO_US if t1_s is not None else None,           # us
        "T2": t2_s * S_TO_US if t2_s is not None else None,           # us
        "sx_error": safe(props.gate_error, "sx", q),                  # rate
        "sx_duration": _ns(safe(props.gate_length, "sx", q)),         # ns
        "measure_error": safe(props.readout_error, q),                # rate
        "measure_duration": _us(safe(props.readout_length, q)),       # us
        "measure_2_error": measure_2,                                 # rate (may be None)
    }


def read_pair_rows(props, edges: list[tuple[int, int]]) -> list[dict]:
    """Extract CZ error + duration for every directed coupling edge."""
    rows = []
    for q1, q2 in edges:
        rows.append({
            "qubit_1": q1,
            "qubit_2": q2,
            "cz_error": safe(props.gate_error, "cz", [q1, q2]),        # rate
            "cz_duration": _ns(safe(props.gate_length, "cz", [q1, q2])),  # ns
        })
    return rows


def _ns(seconds):
    return seconds * S_TO_NS if seconds is not None else None


def _us(seconds):
    return seconds * S_TO_US if seconds is not None else None


# --------------------------------------------------------------------------- #
# Per-processor extraction
# --------------------------------------------------------------------------- #

def extract_processor(service, name: str, days: int):
    """Return (qubit_rows, gate_rows, coupling_rows) for one processor."""
    log.info("Connecting to %s", name)
    backend = service.backend(name)
    num_qubits = backend.num_qubits

    # --- static coupling map: pulled once -------------------------------- #
    edges = sorted(set(map(tuple, backend.coupling_map.get_edges())))
    coupling_rows = [
        {"processor": name, "qubit_1": q1, "qubit_2": q2} for q1, q2 in edges
    ]
    log.info("  %s: %d qubits, %d directed edges", name, num_qubits, len(edges))

    qubit_rows: list[dict] = []
    gate_rows: list[dict] = []
    seen_cal_dates: set[str] = set()

    # Sample once per calendar day, working backward from "now".
    now = datetime.now(timezone.utc)
    for d in range(days):
        query_dt = now - timedelta(days=d)
        props = safe(backend.properties, False, query_dt)
        if props is None:
            log.warning("  %s @ %s: no properties returned", name, query_dt.date())
            continue

        # Dedupe on the ACTUAL recalibration timestamp, not the query date.
        # If a day had no recalibration, IBM returns the prior snapshot;
        # we skip it so we don't double-count identical calibrations.
        cal_date = (
            props.last_update_date.date().isoformat()
            if props.last_update_date else query_dt.date().isoformat()
        )
        if cal_date in seen_cal_dates:
            continue
        seen_cal_dates.add(cal_date)

        for q in range(num_qubits):
            row = read_qubit_row(props, q)
            row.update(processor=name, calibration_date=cal_date)
            qubit_rows.append(row)

        for row in read_pair_rows(props, edges):
            row.update(processor=name, calibration_date=cal_date)
            gate_rows.append(row)

        log.info("  %s: captured snapshot for %s", name, cal_date)

    log.info("  %s: %d unique calibration dates", name, len(seen_cal_dates))
    return qubit_rows, gate_rows, coupling_rows


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main():
    parser = argparse.ArgumentParser(description="IBM Quantum calibration extractor")
    parser.add_argument("--days", type=int, default=30,
                        help="Historical window in days (default: 30, the API limit)")
    parser.add_argument("--out", type=Path, default=Path("./data"),
                        help="Output directory for CSVs")
    parser.add_argument("--processors", nargs="*", default=PROCESSORS,
                        help="Override the processor list")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    service = QiskitRuntimeService()

    all_qubits, all_gates, all_coupling = [], [], []
    for name in args.processors:
        try:
            q, g, c = extract_processor(service, name, args.days)
            all_qubits += q
            all_gates += g
            all_coupling += c
        except Exception as exc:  # noqa: BLE001
            log.error("FAILED on %s: %s — continuing with remaining processors", name, exc)

    # Column order matches the OLTP schema in Section 8.1 of the proposal.
    qubit_cols = ["processor", "qubit_index", "calibration_date",
                  "T1", "T2", "sx_error", "sx_duration",
                  "measure_error", "measure_duration", "measure_2_error"]
    gate_cols = ["processor", "qubit_1", "qubit_2", "calibration_date",
                 "cz_error", "cz_duration"]
    coupling_cols = ["processor", "qubit_1", "qubit_2"]

    pd.DataFrame(all_qubits, columns=qubit_cols).to_csv(
        args.out / "calibrations.csv", index=False)
    pd.DataFrame(all_gates, columns=gate_cols).to_csv(
        args.out / "gate_calibrations.csv", index=False)
    pd.DataFrame(all_coupling, columns=coupling_cols).to_csv(
        args.out / "coupling_map.csv", index=False)

    log.info("Done. %d qubit-rows, %d gate-rows, %d coupling-rows -> %s",
             len(all_qubits), len(all_gates), len(all_coupling), args.out.resolve())

    # Quick null-rate sanity check so you know immediately if a field came back empty.
    df = pd.DataFrame(all_qubits, columns=qubit_cols)
    if not df.empty:
        nulls = df[["T1", "T2", "sx_error", "measure_error", "measure_2_error"]].isna().mean()
        log.info("Null rates: %s", {k: f"{v:.1%}" for k, v in nulls.items()})


if __name__ == "__main__":
    main()
