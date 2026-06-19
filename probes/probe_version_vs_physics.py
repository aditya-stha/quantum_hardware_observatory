#!/usr/bin/env python3
"""
Probe 3 — is backend_version a physical regime boundary?
========================================================
Samples T1 / readout-error vectors at fixed 5-day spacing across the
1.0.18 -> 1.0.21 version history and compares how much they move ACROSS a
version change vs WITHIN a version. Constant spacing keeps it fair.

Finding (marrakesh): med|dln T1| at version changes 0.233 vs within 0.183
= 1.27x (threshold for "physical" was 3-5x), n=3. backend_version is
ADMINISTRATIVE metadata, NOT a physics regime marker.
"""
import numpy as np
from datetime import datetime, timedelta, timezone
from qiskit_ibm_runtime import QiskitRuntimeService

service = QiskitRuntimeService()
now = datetime.now(timezone.utc)
backend = service.backend("ibm_marrakesh")
N = 156


def snapshot(days_back):
    p = backend.properties(datetime=now - timedelta(days=days_back))
    ver = p.to_dict().get("backend_version")
    t1 = np.full(N, np.nan); ro = np.full(N, np.nan)
    for q in range(N):
        try:
            qp = p.qubit_property(q)
            t1[q] = qp["T1"][0]; ro[q] = qp["readout_error"][0]
        except Exception:
            pass
    return p.last_update_date.date(), ver, t1, ro


rows = [snapshot(db) for db in range(190, -1, -5)]
chg_t1, same_t1 = [], []
for (d0, v0, t1a, _), (d1, v1, t1b, _) in zip(rows, rows[1:]):
    with np.errstate(invalid="ignore", divide="ignore"):
        dln = np.abs(np.log(t1b) - np.log(t1a))
    m = np.nanmedian(dln)
    (chg_t1 if v0 != v1 else same_t1).append(m)
    if v0 != v1:
        print(f"{d0}->{d1}  {v0}->{v1}  med|dln T1|={m:.3f}  <== VERSION CHANGE")

print(f"\nAT version changes : {np.median(chg_t1):.3f} (n={len(chg_t1)})")
print(f"WITHIN a version   : {np.median(same_t1):.3f} (n={len(same_t1)})")
print(f"ratio              : {np.median(chg_t1)/np.median(same_t1):.2f}x  "
      f"(need 3-5x to call it physical)")
