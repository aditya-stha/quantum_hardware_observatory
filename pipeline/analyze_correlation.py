#!/usr/bin/env python3
"""
Correlation spike — does deflated T1-log-return structure beat chance?
======================================================================

Loads the 1.0.21 T1 panel and runs the core Section-5 question with the
crudest honest version of the pipeline:

  load -> drop value-identical dupes & bad qubits -> log-returns
       -> robust winsorize -> correlation matrix C
       -> inspect & DEFLATE the global mode (lambda1, v1)
       -> top residual eigenvalue vs (a) Marchenko-Pastur edge
                                      (b) permutation null [the real test]

This is a go/no-go probe, NOT the final analysis. It does not test topology
alignment (communities/MST vs coupling map) — that's the *interesting* part
and comes later only if this clears.

    python analyze_correlation.py --panel ./spike/t1_panel_ibm_marrakesh_1.0.21.csv
    python analyze_correlation.py --panel ... --nperm 2000 --winsor 5
"""
from __future__ import annotations
import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def load_panel(path: Path):
    df = pd.read_csv(path).sort_values("calibration_date").reset_index(drop=True)
    dates = pd.to_datetime(df["calibration_date"]).dt.date.to_numpy()
    qcols = [c for c in df.columns if c.startswith("q")]
    M = df[qcols].to_numpy(dtype=float)                 # (T, 156) seconds

    # Drop value-identical CONSECUTIVE rows (the 06-08/06-09 artifact).
    keep = [0]
    for i in range(1, len(M)):
        if np.allclose(M[i], M[keep[-1]], equal_nan=True):
            continue
        keep.append(i)
    dropped_dupes = len(M) - len(keep)
    M, dates = M[keep], dates[keep]

    # Drop qubits with any non-finite / non-positive T1 (can't log them).
    good_q = np.all(np.isfinite(M) & (M > 0), axis=0)
    dropped_q = np.where(~good_q)[0].tolist()
    M = M[:, good_q]
    qidx = [int(c[1:]) for c, g in zip(qcols, good_q) if g]   # original qubit indices
    return M, dates, qidx, dropped_dupes, dropped_q


def winsorize(R, k):
    """Per-qubit robust clip of log-returns at median +/- k*1.4826*MAD."""
    R = R.copy()
    med = np.median(R, axis=0)
    mad = 1.4826 * np.median(np.abs(R - med), axis=0)
    n_clip = 0
    for j in range(R.shape[1]):
        if mad[j] <= 0 or not np.isfinite(mad[j]):
            continue
        lo, hi = med[j] - k * mad[j], med[j] + k * mad[j]
        before = R[:, j].copy()
        R[:, j] = np.clip(R[:, j], lo, hi)
        n_clip += int(np.sum(before != R[:, j]))
    return R, n_clip


def top_residual_eig(R):
    """Correlation -> deflate leading mode -> return top residual eigenvalue."""
    C = np.corrcoef(R, rowvar=False)
    vals, vecs = np.linalg.eigh(C)                      # ascending
    lam1, v1 = vals[-1], vecs[:, -1]
    C_res = C - lam1 * np.outer(v1, v1)
    return np.linalg.eigvalsh(C_res)[-1], lam1, v1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path, required=True)
    ap.add_argument("--nperm", type=int, default=1000)
    ap.add_argument("--winsor", type=float, default=5.0,
                    help="per-qubit robust clip threshold (sigmas); 0 disables")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    M, dates, qidx, dropped_dupes, dropped_q = load_panel(args.panel)
    T, p_full = M.shape
    print(f"Panel: {T} snapshots ({dates[0]} -> {dates[-1]}), "
          f"{p_full} qubits after cleaning")
    print(f"  dropped {dropped_dupes} duplicate rows; "
          f"dropped {len(dropped_q)} qubits {dropped_q if dropped_q else ''}")

    # --- log-returns -------------------------------------------------------
    R = np.diff(np.log(M), axis=0)                       # (N, p)
    N, p = R.shape
    if args.winsor > 0:
        R, n_clip = winsorize(R, args.winsor)
        print(f"  log-returns: N={N} obs x p={p} qubits; "
              f"winsorized {n_clip} points at +/-{args.winsor} robust-sigma")
    else:
        print(f"  log-returns: N={N} obs x p={p} qubits; no winsorizing")

    # --- dimensional regime + MP reference ---------------------------------
    gamma = p / N
    a, b = (1 - np.sqrt(gamma)) ** 2, (1 + np.sqrt(gamma)) ** 2
    pointmass = max(0.0, 1 - 1 / gamma)
    print(f"\ngamma = p/N = {gamma:.3f}   MP edges [a,b] = [{a:.3f}, {b:.3f}]"
          + (f"   (point mass {pointmass:.0%} at 0, gamma>1)" if gamma > 1 else ""))

    # --- correlation, spectrum, global mode --------------------------------
    C = np.corrcoef(R, rowvar=False)
    vals, vecs = np.linalg.eigh(C)
    vals = vals[::-1]; vecs = vecs[:, ::-1]
    lam1, v1 = vals[0], vecs[:, 0]

    uniformity = (v1.sum()) ** 2 / p          # 1 if v1 ~ uniform, ~1/p if random
    pr = 1.0 / np.sum(v1 ** 4)                 # participation ratio
    same_sign = max(np.mean(v1 > 0), np.mean(v1 < 0))
    print("\nTop 8 raw eigenvalues:", np.round(vals[:8], 2).tolist())
    print(f"Leading mode: lambda1 = {lam1:.2f}  (MP edge b = {b:.2f})")
    print(f"  uniformity = {uniformity:.2f}, participation ratio = {pr:.0f}/{p}, "
          f"same-sign = {same_sign:.0%}  "
          f"-> {'looks GLOBAL (drift); deflating' if uniformity > 0.5 else 'NOT obviously global'}")

    # --- deflate global mode, measure residual -----------------------------
    lam1_res, _, _ = top_residual_eig(R)
    print(f"\nTop RESIDUAL eigenvalue (after global-mode removal): {lam1_res:.3f}")
    print(f"  vs MP edge b = {b:.3f}  -> "
          f"{'ABOVE noise floor' if lam1_res > b else 'below noise floor'}")

    # --- permutation null (the real test) ----------------------------------
    rng = np.random.default_rng(args.seed)
    null = np.empty(args.nperm)
    for i in range(args.nperm):
        Rs = np.empty_like(R)
        for j in range(p):
            Rs[:, j] = rng.permutation(R[:, j])         # destroy cross-corr, keep marginal
        null[i], _, _ = top_residual_eig(Rs)
    p99 = np.percentile(null, 99)
    pval = (np.sum(null >= lam1_res) + 1) / (args.nperm + 1)
    print(f"\nPermutation null ({args.nperm} shuffles): "
          f"mean {null.mean():.3f}, 99th pct {p99:.3f}")
    print(f"  observed residual {lam1_res:.3f}  vs 99th pct {p99:.3f}   p = {pval:.4f}")

    # --- verdict -----------------------------------------------------------
    print("\n" + "=" * 60)
    if lam1_res > p99:
        print("RESULT: residual structure EXCEEDS the permutation null at 1%.")
        print("  -> Structured common-mode noise beyond global drift is detectable.")
        print("  -> Worth building. Next: topology alignment (communities/MST vs coupling map).")
    else:
        print("RESULT: residual structure does NOT exceed the null.")
        print("  -> No detectable structure beyond global drift AT THIS N.")
        print("  -> Consistent with 'no structure' OR 'too weak to resolve at this power'.")
        print("  -> Per proposal: a null is informative; infrastructure value stands regardless.")
    print("=" * 60)

    # optional spectrum plot
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        C_res = C - lam1 * np.outer(v1, v1)
        res_vals = np.linalg.eigvalsh(C_res)
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.hist(res_vals, bins=40, alpha=0.7, label="residual eigenvalues")
        ax.axvline(b, ls="--", label=f"MP edge {b:.2f}")
        ax.axvline(p99, ls=":", color="red", label=f"perm 99th {p99:.2f}")
        ax.axvline(lam1_res, color="k", label=f"observed top {lam1_res:.2f}")
        ax.set_xlabel("eigenvalue"); ax.legend(); fig.tight_layout()
        out = args.panel.with_name("residual_spectrum.png")
        fig.savefig(out, dpi=120)
        print(f"\nspectrum plot -> {out}")
    except Exception as e:
        print(f"\n(plot skipped: {type(e).__name__})")


if __name__ == "__main__":
    main()
