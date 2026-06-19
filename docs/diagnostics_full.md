# Quantum Hardware Observatory — Diagnostics & Analysis Report

**Author:** Aditya Nepal · Constructor University, Bremen
**Course:** Leapfrog Connect Data Engineering — Batch 2
**Date:** 2026-06-19
**Scope:** One working session that took the v5 proposal from assumption to evidence — data validation, the correlation analysis, and the cross-processor replication that settled the project's central question.

---

## 0. TL;DR — what this session established

We set out to test the v5 proposal's central bet: that superconducting-qubit T1 drift contains **spatially localized** correlated-noise structure aligned to the chip's coupling map. Through a chain of probes and analyses on three IBM Heron r2 processors, we found:

1. **The data is far richer than assumed** — full device-lifetime retention (460–764 days), not 30. But `frequency` is unavailable, and `backend_version` is not a physical regime marker.
2. **T1 fluctuations are significantly correlated** — on all three chips, the top eigenvalue crushes a permutation null (p ≈ 0.002), robust to outlier handling and seed.
3. **The correlation is NOT spatially localized** — MST edges align with the coupling map at chance levels on all three chips (p_align 0.19–0.67). The proposal's headline hypothesis is **rejected**.
4. **The structure is device-specific** — the same qubits do not drive the mode across chips (cross-loading r = 0.03–0.14), ruling out a shared-architecture fingerprint.

**Final decision:** Reframe the project. The scientific claim becomes *structured but spatially delocalized, device-specific common-mode T1 drift* — and the **methodology + infrastructure** (a validated pipeline that discriminates localized structure from common-mode drift with a falsifiable verdict) becomes the contribution. The proposal is rewritten accordingly (separate document).

---

## 1. Starting assumptions (v5 proposal)

| # | Assumption |
|---|---|
| A1 | ~30 days of calibration history via `target_history()` |
| A2 | Data-starved regime: N≈29, γ = p/N ≈ 5.4, rank-deficient correlation matrix |
| A3 | `frequency` available; re-tunes detectable as frequency jumps |
| A4 | `measure_2_error` extractable |
| A5 | Hardware is piecewise-stationary (quiet stretches + discrete regime breaks) |
| A6 | Scientific payoff = **spatially localized** correlated noise, communities/MST aligned to coupling map |

---

## 2. Diagnostic chain (probe → finding)

| Probe | What it did | Result |
|---|---|---|
| **P1–P3** Retention / horizon search | Binary-searched how far `properties(datetime=)` reaches | Full device lifetime: **kingston 2025-03-15 (460d), marrakesh 2024-10-08 (619d), fez 2024-05-16 (764d)**. 404 = device birth, not a retention wall. A1 wrong. |
| **P4–P5** Frequency schema | Tried to pull a frequency panel; inspected the property schema | `frequency` is **`None`** on both sides of a Nov-2024 schema break. A3 dead. Real fields: `T1, T2, readout_error, prob_meas0_prep1, prob_meas1_prep0, readout_length`. **No `measure_2_error`** (A4 wrong). |
| **P6–P7** Regime markers | Tested `calibration_id` and `backend_version` as authoritative regime labels | `calibration_id` = None. `backend_version` changes sparsely but is **null as a physics marker**: T1 movement at version bumps 0.233 vs 0.183 within-version = **1.27×** (needed 3–5×), n=3. Administrative, not physical. A5 wrong. |
| **P8** Churn eyeball | Pulled raw T1 for 5 qubits × 20 days | Churn is **real** (n_distinct 16–19/20, full precision), ~**18% median \|Δln T1\| per snapshot** as the baseline state. Not piecewise-stationary — continuously noisy. Reframes the question to "**is the churn correlated?**" |

**Net:** nearly every load-bearing assumption changed on contact with data. The regime-hunt was abandoned in favor of directly asking whether the churn is correlated across qubits.

---

## 3. Correlation analysis (the spike)

Ran the core Section-5 pipeline on the cleanest single window first (marrakesh, `backend_version` 1.0.21, ~104 snapshots): T1 log-returns → robust winsorize → correlation matrix → global-mode deflation → top residual eigenvalue vs Marchenko–Pastur edge and a 1,000-shuffle permutation null.

**Result (marrakesh, spike):** γ ≈ 1.5, MP edge b ≈ 4.96. Top residual eigenvalue **5.94** vs permutation 99th-pct **4.77**, **p ≈ 0.002**. Stable across winsor (0/3/5) and seed.

![Raw and deflated eigenvalue spectra vs the Marchenko–Pastur edge and permutation null. Observed top eigenvalues (black) sit far right of both the MP limit (orange) and the permutation 99th percentile (red) in both panels — significant correlation structure.](figures/raw_vs_deflated_spectrum.png)

**Robustness grid** (the spike's stability check):

| Winsor (k) | Seed | Clipped | Raw λ1 | P99 raw | Res λ2 | P99 res | p |
|---|---|---|---|---|---|---|---|
| 0 (none) | 0 | 0 | 6.78 | 5.11 | 5.93 | 4.78 | 0.0020 |
| 3 (aggressive) | 0 | 689 | 6.41 | 5.14 | 5.96 | 4.77 | 0.0020 |
| 5 (baseline) | 0 | 165 | 6.60 | 5.13 | 5.94 | 4.77 | 0.0020 |
| 5 | 1 | 165 | 6.60 | 5.12 | 5.94 | 4.77 | 0.0020 |
| 5 | 2 | 165 | 6.60 | 5.19 | 5.94 | 4.76 | 0.0020 |

**Key correction discovered here:** the leading mode was **not** the expected uniform "market mode" — uniformity 0.10, participation ratio ≈ 50/155. So the structure is real but diffuse over ~a third of the chip; deflation could be removing real structure, not just drift. This forced the topology test (Section 4) rather than accepting deflation at face value.

---

## 4. Topology alignment — the decisive test

The spike proved correlation exists; it did not prove it is *spatially local*. An MST always forms a connected tree, and a spring layout always clusters correlated nodes — neither is evidence of physical locality. The only valid test is whether MST edges connect **physically adjacent** qubits (coupling-map edges) above chance.

The figure below is the **spring-layout MST** that initially looked like clustered hardware structure — and is exactly the kind of visualization that must NOT be trusted for a spatial claim, because it positions nodes *by correlation*, making clustering circular:

![Spring-layout MST of T1 correlations. Visually suggestive of clusters, but the layout is derived from correlation distance, so apparent clustering is circular and cannot demonstrate physical locality.](figures/mst_network_map.png)

**The real test (marrakesh):** coupling map has 176 undirected edges. Of 154 MST edges, only **4 are physical neighbors** vs ~2.2 expected by chance (hypergeometric p = 0.19; label-permutation p = 0.19). All four of the report's headline "ring/teleconnection" pairs (q67↔q78, q22↔q134, q3↔q117, q51↔q141) came back **NOT adjacent**.

**Verdict: no topology alignment.** The correlation is spatially delocalized. The localized-crosstalk hypothesis (A6) is rejected.

---

## 5. Cross-processor replication (the final result)

Ran the full pipeline on all three chips over a common ~120-day recent window. Quality gate dropped exactly one qubit per chip (marrakesh q130 zero-variance; kingston q146, fez q72 non-positive T1).

| Processor | N | p | γ | λ1 | p_raw | λ_res | p_res | PR | unif | MST align | exp | p_align |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| marrakesh | 105 | 155 | 1.48 | 6.60 | 0.0020 | 5.85 | 0.0020 | 52 | 0.12 | 2/154 | 2.2 | 0.671 |
| kingston | 86 | 155 | 1.80 | 19.54 | 0.0020 | 6.84 | 0.0020 | 108 | 0.85 | 2/154 | 2.2 | 0.647 |
| fez | 108 | 155 | 1.44 | 9.41 | 0.0020 | 5.67 | 0.0020 | 81 | 0.70 | 4/154 | 2.2 | 0.194 |

**Cross-processor leading-mode loading similarity** (Pearson r of v1² over common qubits; top-15 heavy-qubit overlap):

| Pair | r | top-15 shared | overlap p |
|---|---|---|---|
| marrakesh vs kingston | +0.033 | 3/15 | 0.166 |
| marrakesh vs fez | +0.075 | 2/15 | 0.444 |
| kingston vs fez | +0.140 | 3/15 | 0.166 |

**Reading:**
- **Structure replicates:** 3/3 chips significant (p_res = 0.002). Correlated T1 drift is a Heron-r2-wide phenomenon, not a marrakesh fluke.
- **Diffuseness replicates:** 0/3 topology-aligned. "Structured but not localized" holds across independent hardware.
- **Device-specific:** cross-loading r = 0.03–0.14 (none significant). The *same qubits do not* drive the mode across chips → rules out a shared control/readout-architecture fingerprint. Points to per-device environmental common-mode.
- **kingston is distinct:** λ1 = 19.54, uniformity 0.85, PR 108/155 — a near-global market mode, unlike marrakesh/fez's partial diffuse modes. Caveat: kingston has the smallest N (86, γ=1.8), so the magnitude is partly a small-sample effect.

---

## 6. Code inventory (this session)

| Script | Purpose |
|---|---|
| `probe_regimes.py` | (superseded) frequency-changepoint probe — revealed frequency unavailable |
| `pull_t1_panel.py` | Single-processor T1 panel pull (version-filtered), resumable |
| `analyze_correlation.py` | Spike: log-returns → correlation → deflation → MP + permutation null |
| `topology_alignment.py` | MST-vs-coupling-map overlap test (hypergeometric + label-permutation) |
| `pull_all_panels.py` | Three-processor panel pull over a common window |
| `cross_analysis.py` | Full pipeline ×3 + cross-processor loading comparison |

**Reusable engineering lessons banked:** (a) probes must fail loud, not swallow errors into silent NaNs; (b) the quality gate must screen **log-return variance**, not just raw T1 validity — a positive-but-constant qubit collapses the correlation denominator and crashes the eigensolver; (c) use a std-floored `safe_corr` as a backstop; (d) dedup must catch value-identical consecutive rows, not just date collisions.

---

## 7. Corrected reference facts

- **Retention:** full device lifetime to online date (not 30 days). 404 below that = device wasn't online.
- **Fields:** `T1, T2, readout_error, prob_meas0_prep1, prob_meas1_prep0, readout_length`. No `frequency`, no `measure_2_error`. Access via `props.qubit_property(q)["T1"][0]` (seconds).
- **Cadence:** ~daily, clean; rare gaps and carried-forward duplicates.
- **`backend_version`:** metadata only, not a physics regime boundary.
- **Coupling map:** 176 undirected physical edges (Heron r2).
- **Churn baseline:** ~18% median |Δln T1| per snapshot.

---

## 8. Final decision

The original scientific hook — localized, topology-aligned hardware noise — is **not supported by the data**, across three processors, with permutation-tested rigor. The decision is therefore:

1. **Keep** the engineering deliverable (pipeline + warehouse) unchanged in ambition — it is fully vindicated and remains the durable contribution.
2. **Reframe** the scientific claim to what the evidence shows: *T1 drift on Heron r2 processors is significantly correlated, spatially delocalized (not coupling-map-aligned), and device-specific; one device (kingston) is dominated by a near-global common mode.*
3. **Reposition novelty** as methodological: a reproducible, falsifiable pipeline that distinguishes localized structure from common-mode drift on routine public calibration data — and returns an informative verdict either way. The null on the spatial hypothesis is the method working, not failing.
4. **Rewrite the proposal** to match (separate document, `Quantum_Hardware_Observatory_Proposal_v6.docx`).

This is a normal, healthy research trajectory: a hypothesis was tested rigorously and rejected, and a real, reproducible finding plus a validated method remain.
