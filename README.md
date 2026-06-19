# Quantum Hardware Observatory

Observability infrastructure + a spectral-graph analysis for **correlated T1 drift** in IBM superconducting quantum processors. The pipeline ingests full-lifetime calibration history for three Heron r2 devices, validates it, and tests whether daily coherence-time fluctuations are correlated across qubits — and if so, whether that correlation is *spatially localized* (coupling-map-aligned) or *diffuse common-mode*.

**Headline result (3 processors, June 2026):** T1 drift is **significantly correlated** (permutation null p ≈ 0.002 on all three), but **spatially delocalized** (MST–coupling-map overlap at chance, p_align 0.19–0.67) and **device-specific** (cross-chip loading r = 0.03–0.14). The localized-crosstalk hypothesis is rejected; the contribution is the reproducible, falsifiable method.

> Author: Aditya Nepal · Constructor University, Bremen · Leapfrog Connect Data Engineering, Batch 2

---

## Repository layout

```
quantum-hardware-observatory/
├── README.md                      # this file (recap + how-to)
├── requirements.txt
├── .gitignore
├── pipeline/                      # the production analysis chain
│   ├── pull_t1_panel.py           # single-processor T1 panel pull (resumable)
│   ├── pull_all_panels.py         # three-processor pull over a common window
│   ├── analyze_correlation.py     # log-returns → correlation → deflation → MP + permutation null
│   ├── topology_alignment.py      # MST vs coupling-map overlap (hypergeometric + permutation)
│   └── cross_analysis.py          # full pipeline ×3 + cross-processor loading comparison
├── probes/                        # diagnostic probes (the validation chain)
│   ├── probe_horizon.py           # retention / online-date search
│   ├── probe_schema.py            # which calibration fields actually exist
│   ├── probe_version_vs_physics.py# is backend_version a regime boundary? (no)
│   ├── probe_regimes.py           # frequency-changepoint probe (SUPERSEDED — frequency unavailable)
│   └── extract_calibrations.py    # early generic extractor (SUPERSEDED)
├── docs/
│   ├── methodology_math.md        # the math behind every choice (study guide)
│   ├── diagnostics_full.md        # full session diagnostics report
│   ├── data_diagnostics_log.md    # condensed assumption→reality tracking log
│   └── Quantum_Hardware_Observatory_Proposal_v6.docx
└── figures/
    ├── raw_vs_deflated_spectrum.png
    └── mst_network_map.png        # NOTE: spring layout — illustrative only, NOT spatial evidence
```

---

## The journey: probes → findings

Almost every load-bearing assumption from the v5 proposal changed on contact with data. Each probe killed a hypothesis — which is the method working.

| Probe / step | Question | Finding |
|---|---|---|
| `probe_horizon.py` | How far back does calibration history go? | Full device lifetime — kingston **460d**, marrakesh **619d**, fez **764d**. Not 30 days. (404 = device birth, not a retention wall.) |
| `probe_schema.py` | What fields exist? | `frequency` is **None** (re-tune detection infeasible); no `measure_2_error`. Real fields: `T1, T2, readout_error, prob_meas0_prep1, prob_meas1_prep0, readout_length`. |
| `probe_version_vs_physics.py` | Is `backend_version` a regime boundary? | **No.** T1 movement at version bumps 1.27× the within-version baseline (needed 3–5×). Administrative, not physical. |
| (raw T1 eyeball) | Is the daily churn real? | Yes — ~**18% median \|Δln T1\| per snapshot** as the baseline state. Chip is continuously noisy, not piecewise-stationary. Reframes the question to *“is the churn correlated?”* |
| `analyze_correlation.py` | Is the churn correlated? (marrakesh) | **Yes.** Top residual eigenvalue 5.94 vs permutation 99th-pct 4.77, p ≈ 0.002, stable across winsor/seed. See `figures/raw_vs_deflated_spectrum.png`. |
| `topology_alignment.py` | Is the structure spatially localized? | **No.** 4/154 MST edges physically adjacent vs ~2.2 expected (p = 0.19). Headline "ring" pairs all non-adjacent. |
| `cross_analysis.py` | Does it replicate, and is it the same across chips? | Structure replicates 3/3; diffuseness replicates 3/3; loadings do **not** correlate across chips → device-specific. |

---

## Final results (three processors, common ~120-day window)

| Processor | N | γ | λ1 | λ_res | p_res | PR | unif | MST align | p_align |
|---|---|---|---|---|---|---|---|---|---|
| marrakesh | 105 | 1.48 | 6.60 | 5.85 | 0.002 | 52 | 0.12 | 2/154 | 0.67 |
| kingston  | 86  | 1.80 | 19.54| 6.84 | 0.002 | 108| 0.85 | 2/154 | 0.65 |
| fez       | 108 | 1.44 | 9.41 | 5.67 | 0.002 | 81 | 0.70 | 4/154 | 0.19 |

Cross-processor leading-mode loading similarity (Pearson r of v1², common qubits): marrakesh–kingston **+0.03**, marrakesh–fez **+0.08**, kingston–fez **+0.14** — none significant.

**Reading:** correlated (3/3), delocalized (0/3 aligned), device-specific (low r). kingston is dominated by a near-global mode (uniformity 0.85, PR 108) — caveat: smallest N (86), partly a small-sample effect.

---

## The math (summary; full detail in `docs/methodology_math.md`)

- **Signal:** log-returns `r_i(t) = ln X_i(t+1) − ln X_i(t)` (multiplicative TLS physics; variance-stabilizing), per-qubit robust winsorization (median ± k·1.4826·MAD).
- **Regime:** correlation matrix `C = corr(R)`, p=155, N≈85–110, so γ = p/N ≈ 1.4–1.8. A std-floored estimator prevents constant channels from producing NaNs.
- **Significance:** Marchenko–Pastur edge `b = (1+√γ)²` as a reference floor; **permutation null** (shuffle each qubit in time, 500–1000×) as the primary test — significant if observed eigenvalue > 99th percentile.
- **Global mode:** inspect leading eigenvector (uniformity, participation ratio); deflate `C_res = C − λ1 v1 v1ᵀ`, re-test residual. Reported alongside the raw spectrum.
- **Spatial test:** Mantegna distance `d = √(2(1−C))` → minimum spanning tree → fraction of MST edges that are real coupling-map edges, vs chance (hypergeometric survival + label-permutation null).

---

## How to run

**Environment** (use a clean venv with the Qiskit ≥1.0 stack only — never mix with `qiskit-ibm-provider`):

```bash
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -c "from qiskit_ibm_runtime import QiskitRuntimeService; \
  QiskitRuntimeService.save_account(channel='ibm_quantum_platform', token='YOUR_TOKEN', overwrite=True)"
```

**Reproduce the result:**

```bash
# 1. diagnostics (optional, documents the journey)
python probes/probe_horizon.py
python probes/probe_schema.py
python probes/probe_version_vs_physics.py

# 2. pull panels for all three processors (~360 metadata calls, resumable, zero quantum runtime)
python pipeline/pull_all_panels.py --out ./spike --days 120

# 3. full cross-processor analysis
python pipeline/cross_analysis.py --panels ./spike
```

Single-processor spike (faster, marrakesh only):

```bash
python pipeline/pull_t1_panel.py --out ./spike
python pipeline/analyze_correlation.py --panel ./spike/t1_panel_ibm_marrakesh_1.0.21.csv
python pipeline/topology_alignment.py --mst ./spike/mst_topology_backbone.txt
```

---

## Engineering notes (hard-won)

- Probes must **fail loud**, not swallow errors into silent NaNs.
- The quality gate screens **log-return variance**, not just raw T1 validity — a positive-but-constant qubit collapses the Pearson denominator and crashes the eigensolver. `cross_analysis.py` uses a std-floored `safe_corr` as a backstop.
- Dedup must catch **value-identical consecutive rows**, not just date collisions (carried-forward calibrations).
- Accessing calibration metadata consumes **zero quantum runtime**.

## Status

Diagnostics + three-processor analysis complete. Remaining build: Airflow DAGs, PostgreSQL warehouse load, longitudinal persistence of eigen/alignment statistics. Optional science extension: identify the diffuse driver (test whether heavy-loading qubits group by control-multiplexing / readout bus rather than coupling adjacency).
