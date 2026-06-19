#!/usr/bin/env python3
"""
Topology alignment test — the actual Claim-2 verification
=========================================================

Question: do the MST edges (from T1-correlation distance) connect
PHYSICALLY ADJACENT qubits on the coupling map more than chance?

This is the test the report set up (Section 5) but did not run. The
spring-layout picture cannot answer it (it positions nodes BY correlation,
so it's circular). This compares the MST edge set against the real coupling
map and gives a p-value two independent ways.

Run on your machine (needs IBM access for the coupling map):
    python topology_alignment.py --mst ./spike/mst_topology_backbone.txt
"""
from __future__ import annotations
import argparse, re
from math import comb
from pathlib import Path

import numpy as np
from qiskit_ibm_runtime import QiskitRuntimeService

NAMED = [("q67","q78"), ("q22","q134"), ("q3","q117"), ("q51","q141")]  # report's headline pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mst", type=Path, required=True)
    ap.add_argument("--backend", default="ibm_marrakesh")
    ap.add_argument("--nperm", type=int, default=20000)
    args = ap.parse_args()

    # --- real coupling map (undirected) ------------------------------------
    backend = QiskitRuntimeService().backend(args.backend)
    coupling = {frozenset((int(a), int(b)))
                for a, b in backend.coupling_map.get_edges() if a != b}
    print(f"coupling map: {len(coupling)} undirected physical edges")

    # --- MST edges from the uploaded file ----------------------------------
    pat = re.compile(r"q(\d+)\s*<-->\s*q(\d+)")
    mst = []
    for line in args.mst.read_text().splitlines():
        m = pat.search(line)
        if m:
            mst.append(frozenset((int(m.group(1)), int(m.group(2)))))
    nodes = sorted({q for e in mst for q in e})
    p = len(nodes)
    print(f"MST: {len(mst)} edges over {p} qubits")

    # coupling edges restricted to the qubits present in the MST
    coupling_in = {e for e in coupling if e <= set(nodes)}

    # --- observed overlap --------------------------------------------------
    aligned = [e for e in mst if e in coupling]
    k = len(aligned)
    print(f"\nMST edges that ARE physical neighbors: {k} / {len(mst)} "
          f"({k/len(mst):.1%})")

    # --- baseline + analytic hypergeometric test ---------------------------
    pool = comb(p, 2)                       # all possible qubit pairs
    K = len(coupling_in)                    # physical edges among these qubits
    expected = len(mst) * K / pool
    print(f"random baseline: {K} physical edges / {pool} possible pairs = "
          f"{K/pool:.2%}  ->  expected ~{expected:.1f} aligned by chance")
    try:
        from scipy.stats import hypergeom
        p_hyper = hypergeom.sf(k - 1, pool, K, len(mst))
        print(f"hypergeometric P(X >= {k}) = {p_hyper:.2e}")
    except ImportError:
        print("(scipy missing; skip analytic p — empirical below is enough)")

    # --- empirical label-permutation null (preserves MST shape exactly) ----
    rng = np.random.default_rng(0)
    null = np.empty(args.nperm, dtype=int)
    nodes_arr = np.array(nodes)
    edge_idx = np.array([[nodes.index(min(e)), nodes.index(max(e))] for e in mst])
    coupling_pairs = {tuple(sorted(e)) for e in coupling_in}
    for i in range(args.nperm):
        perm = rng.permutation(nodes_arr)
        relabeled = perm[edge_idx]                      # apply random relabeling
        cnt = sum((min(a, b), max(a, b)) in coupling_pairs for a, b in relabeled)
        null[i] = cnt
    p_emp = (np.sum(null >= k) + 1) / (args.nperm + 1)
    print(f"label-permutation null: mean {null.mean():.2f}, "
          f"99th pct {np.percentile(null,99):.0f}, P(>= {k}) = {p_emp:.4f}")

    # --- the named headline pairs -----------------------------------------
    print("\nReport's headline pairs — are they actually adjacent?")
    for a, b in NAMED:
        e = frozenset((int(a[1:]), int(b[1:])))
        print(f"  {a} <-> {b}: {'PHYSICAL NEIGHBOR' if e in coupling else 'NOT adjacent (long-range)'}")

    # --- verdict -----------------------------------------------------------
    print("\n" + "=" * 60)
    sig = (p_emp < 0.01)
    if sig and k > expected:
        print(f"RESULT: MST is topology-aligned ({k} vs ~{expected:.1f} expected, "
              f"p={p_emp:.4f}). Localized hardware structure SUPPORTED.")
    else:
        print(f"RESULT: MST is NOT topology-aligned ({k} vs ~{expected:.1f} expected, "
              f"p={p_emp:.4f}).")
        print("  -> Correlations are diffuse / control-path, not spatially local.")
        print("  -> The report's 'heavy-hex ring / vertical buses' claim is NOT supported.")
    print("=" * 60)


if __name__ == "__main__":
    main()
