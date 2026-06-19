#!/usr/bin/env python3
"""
Cross-processor analysis — does the marrakesh finding replicate, and is the
diffuse mode driven by the SAME qubits across chips?

Per processor: log-returns -> correlation -> spectrum vs MP edge & permutation
null (raw + deflated) -> MST topology alignment vs coupling map.

Cross: (1) does significant structure appear on all three?
       (2) is it diffuse (no topology alignment) on all three?
       (3) do the SAME qubits load the leading mode across chips?  <-- the new
           question. Heron r2 chips share an identical layout AND control
           architecture, so if the same qubits drive the diffuse mode on three
           independent devices, that points to a shared control/readout design,
           not a device-specific fluke.

    python cross_analysis.py --panels ./spike --nperm 500
"""
from __future__ import annotations
import argparse
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd
import networkx as nx
from qiskit_ibm_runtime import QiskitRuntimeService

PROCESSORS = ["ibm_marrakesh", "ibm_kingston", "ibm_fez"]
N_QUBITS = 156
ZERO_VAR = 1e-12          # floor below which a log-return column is "constant"


def safe_corr(R):
    """Correlation matrix that cannot produce NaN from zero-variance columns.

    np.corrcoef divides by the per-column std; a constant column -> /0 -> NaN ->
    the eigensolver throws LinAlgError. Here we floor any near-zero std to inf,
    which sends that column's correlations to 0 instead of NaN.
    """
    Z = R - R.mean(axis=0)
    sd = Z.std(axis=0)
    sd = np.where(sd < ZERO_VAR, np.inf, sd)
    Z = Z / sd
    C = (Z.T @ Z) / R.shape[0]
    np.fill_diagonal(C, 1.0)
    return C


def load_clean(path):
    """Load panel; drop dup rows, non-positive qubits, AND zero-variance qubits.

    Two failure modes are screened:
      (1) T1 non-finite or <= 0 anywhere  -> can't take log.
      (2) log-returns have ~zero variance -> a qubit can be all-positive yet hold
          repeated identical T1 values (stuck / carried-forward calibration),
          collapsing the correlation denominator and crashing the eigensolver.
    """
    df = pd.read_csv(path).sort_values("calibration_date").reset_index(drop=True)
    M = df[[f"q{i}" for i in range(N_QUBITS)]].to_numpy(float)

    # drop consecutive value-identical rows (stuck/carried-forward snapshots)
    keep = [0]
    for i in range(1, len(M)):
        if not np.allclose(M[i], M[keep[-1]], equal_nan=True):
            keep.append(i)
    M = M[keep]

    # stage 1: finite & positive everywhere (needed for log)
    pos = np.all(np.isfinite(M) & (M > 0), axis=0)

    # stage 2: log-returns must actually vary
    R_test = np.diff(np.log(np.where(pos, M, 1.0)), axis=0)
    var_ok = np.zeros(N_QUBITS, dtype=bool)
    var_ok[pos] = np.std(R_test[:, pos], axis=0) > ZERO_VAR

    good = pos & var_ok
    dropped = {
        "nonpositive": np.where(~pos)[0].tolist(),
        "zero_variance": np.where(pos & ~var_ok)[0].tolist(),
    }
    return M[:, good], np.where(good)[0], dropped, len(M)


def winsorize(R, k=5.0):
    med = np.median(R, axis=0)
    mad = 1.4826 * np.median(np.abs(R - med), axis=0)
    out = R.copy()
    for j in range(R.shape[1]):
        if mad[j] > 0 and np.isfinite(mad[j]):
            out[:, j] = np.clip(R[:, j], med[j] - k * mad[j], med[j] + k * mad[j])
    return out


def spectrum_null(R, nperm, seed):
    """observed (lam1, v1, lam1_res) + permutation-null p-values for both."""
    C = safe_corr(R)
    vals, vecs = np.linalg.eigh(C)
    lam1, v1 = vals[-1], vecs[:, -1]
    lam1_res = np.linalg.eigvalsh(C - lam1 * np.outer(v1, v1))[-1]

    rng = np.random.default_rng(seed)
    nr = np.empty(nperm); ns = np.empty(nperm)
    for i in range(nperm):
        Rs = np.empty_like(R)
        for j in range(R.shape[1]):
            Rs[:, j] = rng.permutation(R[:, j])
        Cs = safe_corr(Rs)
        vs, ve = np.linalg.eigh(Cs)
        nr[i] = vs[-1]
        ns[i] = np.linalg.eigvalsh(Cs - vs[-1] * np.outer(ve[:, -1], ve[:, -1]))[-1]
    p_raw = (np.sum(nr >= lam1) + 1) / (nperm + 1)
    p_res = (np.sum(ns >= lam1_res) + 1) / (nperm + 1)
    return lam1, v1, lam1_res, p_raw, p_res


def mst_alignment(C, qidx, coupling, nperm, seed):
    p = C.shape[0]
    D = np.sqrt(np.clip(2 * (1 - C), 0, None))
    G = nx.Graph()
    for a, b in zip(*np.triu_indices(p, 1)):
        G.add_edge(int(a), int(b), weight=D[a, b])
    T = nx.minimum_spanning_tree(G)
    mst = [(int(qidx[a]), int(qidx[b])) for a, b in T.edges()]
    kept = set(int(x) for x in qidx)
    coup = {tuple(sorted(e)) for e in coupling if e <= kept}
    aligned = sum(1 for a, b in mst if (min(a, b), max(a, b)) in coup)
    expected = len(mst) * len(coup) / comb(p, 2)

    nodes = list(qidx)
    eidx = np.array([[nodes.index(a), nodes.index(b)] for a, b in mst])
    rng = np.random.default_rng(seed)
    arr = np.array(nodes)
    na = np.empty(nperm, dtype=int)
    for i in range(nperm):
        rel = rng.permutation(arr)[eidx]
        na[i] = sum((min(x, y), max(x, y)) in coup for x, y in rel)
    p_align = (np.sum(na >= aligned) + 1) / (nperm + 1)
    return len(mst), aligned, expected, p_align


def analyze(name, path, coupling, nperm, seed):
    M, qidx, dropped, n_rows = load_clean(path)
    nd = N_QUBITS - len(qidx)
    print(f"  [{name}] {n_rows} snapshots, kept {len(qidx)}/{N_QUBITS} qubits "
          f"({nd} dropped)")
    if dropped["nonpositive"]:
        print(f"      non-positive T1: {dropped['nonpositive']}")
    if dropped["zero_variance"]:
        print(f"      zero-variance  : {dropped['zero_variance']}")
    if nd > 10:
        print(f"      !! {nd} drops is high -- possible stale-calibration issue "
              f"on this chip; read its result with that in mind.")

    R = winsorize(np.diff(np.log(M), axis=0))
    N, p = R.shape
    gamma = p / N
    b = (1 + np.sqrt(gamma)) ** 2
    lam1, v1, lam1_res, p_raw, p_res = spectrum_null(R, nperm, seed)
    C = safe_corr(R)
    n_mst, aligned, expected, p_align = mst_alignment(C, qidx, coupling, nperm, seed)

    load = np.zeros(N_QUBITS); load[qidx] = v1 ** 2
    return dict(name=name, N=N, p=p, gamma=gamma, b=b, lam1=lam1, lam1_res=lam1_res,
                p_raw=p_raw, p_res=p_res, pr=1.0 / np.sum(v1 ** 4),
                unif=(v1.sum()) ** 2 / p, n_mst=n_mst, aligned=aligned,
                expected=expected, p_align=p_align, load=load,
                qidx=set(int(x) for x in qidx),
                top=qidx[np.argsort(v1 ** 2)[::-1][:15]].tolist())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panels", type=Path, default=Path("./spike"))
    ap.add_argument("--nperm", type=int, default=500)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    service = QiskitRuntimeService()
    res = {}
    for name in PROCESSORS:
        cm = {frozenset((int(a), int(b)))
              for a, b in service.backend(name).coupling_map.get_edges() if a != b}
        print(f"analyzing {name} ...")
        res[name] = analyze(name, args.panels / f"t1_panel_{name}.csv", cm,
                            args.nperm, args.seed)

    # --- per-processor table ----------------------------------------------
    print("\n" + "=" * 96)
    print("PER-PROCESSOR RESULTS")
    print("=" * 96)
    print(f"{'proc':<14}{'N':>4}{'p':>5}{'gamma':>7}{'lam1':>7}{'p_raw':>8}"
          f"{'res':>7}{'p_res':>8}{'PR':>6}{'unif':>6}{'MSTalign':>11}{'exp':>6}{'p_align':>9}")
    for n in PROCESSORS:
        r = res[n]
        print(f"{n:<14}{r['N']:>4}{r['p']:>5}{r['gamma']:>7.2f}{r['lam1']:>7.2f}"
              f"{r['p_raw']:>8.4f}{r['lam1_res']:>7.2f}{r['p_res']:>8.4f}"
              f"{r['pr']:>6.0f}{r['unif']:>6.2f}{r['aligned']:>6}/{r['n_mst']:<4}"
              f"{r['expected']:>6.1f}{r['p_align']:>9.4f}")

    # --- cross: does the SAME spatial mode appear on all three? -----------
    print("\n" + "=" * 96)
    print("CROSS-PROCESSOR: leading-mode spatial loading similarity")
    print("=" * 96)
    try:
        from scipy.stats import hypergeom
    except ImportError:
        hypergeom = None
    pairs = [("ibm_marrakesh", "ibm_kingston"),
             ("ibm_marrakesh", "ibm_fez"),
             ("ibm_kingston", "ibm_fez")]
    print("Pearson r of v1^2 loadings over qubits valid on BOTH chips, "
          "+ top-15 heavy-qubit overlap:")
    for a, b in pairs:
        common = sorted(res[a]["qidx"] & res[b]["qidx"])
        la = res[a]["load"][common]; lb = res[b]["load"][common]
        r = np.corrcoef(la, lb)[0, 1]
        ov = len(set(res[a]["top"]) & set(res[b]["top"]))
        ptxt = ""
        if hypergeom is not None:
            ptxt = f"  overlap p={hypergeom.sf(ov - 1, len(common), 15, 15):.3f}"
        print(f"  {a.split('_')[1]:<10} vs {b.split('_')[1]:<10}: "
              f"r={r:+.3f}   top-15 shared={ov}/15{ptxt}")

    # --- synthesis ---------------------------------------------------------
    print("\n" + "=" * 96)
    structured = [n for n in PROCESSORS if res[n]["p_res"] < 0.01]
    aligned_chips = [n for n in PROCESSORS if res[n]["p_align"] < 0.01
                     and res[n]["aligned"] > res[n]["expected"]]
    print(f"Significant correlation structure (p_res<0.01): "
          f"{len(structured)}/3  {[s.split('_')[1] for s in structured]}")
    print(f"Topology-aligned (localized) chips: "
          f"{len(aligned_chips)}/3  {[s.split('_')[1] for s in aligned_chips] or 'NONE'}")
    if len(structured) == 3 and not aligned_chips:
        print("-> CONSISTENT: all three show structured but spatially DIFFUSE correlation.")
        print("   Replicates the marrakesh finding on independent hardware.")
        print("   Loading-similarity r above: high r => same qubits drive it on all")
        print("   chips => shared control/readout architecture (a named driver).")
        print("   Low r => diffuse but device-specific (environmental, per-fridge).")
    print("=" * 96)


if __name__ == "__main__":
    main()
