#!/usr/bin/env python3
"""
Probe 2 — property schema inspection
====================================
Inspects what per-qubit fields actually exist, on each side of the Nov-2024
schema break. No exception-swallowing on purpose: a traceback IS the answer.

Finding: `frequency` is None on both eras (the v5 re-tune-detection plan is
not feasible). Real fields are:
    T1, T2, readout_error, prob_meas0_prep1, prob_meas1_prep0, readout_length
There is NO `measure_2_error`.
"""
from datetime import datetime, timedelta, timezone
from qiskit_ibm_runtime import QiskitRuntimeService

service = QiskitRuntimeService()
now = datetime.now(timezone.utc)
backend = service.backend("ibm_marrakesh")

for label, days_back in [("recent", 30), ("old", 560)]:
    p = backend.properties(datetime=now - timedelta(days=days_back))
    print(f"\n===== {label}  snapshot {p.last_update_date.date()} =====")
    print("qubit_property(0) keys:", list(p.qubit_property(0).keys()))
    print("qubit_property(0) full:", p.qubit_property(0))
    qp = backend.target_history(datetime=now - timedelta(days=days_back)).qubit_properties[0]
    print("Target qubit_properties[0]:", qp)
    print("  .frequency =", getattr(qp, "frequency", "ATTR MISSING"))
    print("  .t1 =", getattr(qp, "t1", "MISSING"), " .t2 =", getattr(qp, "t2", "MISSING"))
