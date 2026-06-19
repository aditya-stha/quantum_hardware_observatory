# Quantum Hardware Observatory — Data Diagnostics Log

**Purpose:** internal tracking of the data-validation phase. What the v5 proposal *assumed*, what we *probed*, what the data *returned*, and what *changed* as a result. Not a publishing document — a record so we don't relitigate settled questions.

**Date of this pass:** 2026-06-19
**Backends probed:** ibm_marrakesh (primary), ibm_kingston, ibm_fez (Heron r2, 156 qubits each)
**Tooling:** qiskit-ibm-runtime, `backend.properties(datetime=...)`. Zero quantum runtime consumed (metadata reads only).

---

## TL;DR — where we landed

The v5 proposal was written for a data-starved 30-day window with detectable re-tune "regimes." Almost none of that survived contact with the data. Retention actually reaches each device's birth (460–764 days). `frequency` — the field the regime-detection plan was built on — isn't available at all. `backend_version` looked like an authoritative regime marker but tested as **null** (no physical shift across version bumps). And the chip turns out to be in **continuous high-amplitude churn (~18% T1 swing per snapshot)**, not piecewise-stationary with clean breaks. Net effect: the project pivots from "segment into regimes, analyze within each" to **"is the high-amplitude churn correlated across qubits?"** — which is exactly what the log-return correlation machinery (Section 5) was designed to answer. We are cleared to build the first real correlation matrix.

---

## 1. What we assumed (v5 proposal)

| # | Assumption | Source |
|---|---|---|
| A1 | Historical calibration retrievable for ~**30 days** via `target_history()` | §3 |
| A2 | N≈29 → **γ = p/N ≈ 5.4**, rank-deficient matrix, MP point mass at zero; "explicitly exploratory, limited power" | §5.2, §9.3 |
| A3 | **`frequency`** available per qubit; re-tunes detectable as frequency jumps | implied by regime plan |
| A4 | **`measure_2_error`** extractable (I later claimed `measure_2` in the instruction set confirmed this) | §4.1 |
| A5 | Hardware is **piecewise-stationary**: quiet stretches punctuated by discrete regime changes | §5.8, §9.4 |
| A6 | Row volumes sized for 30 days (~14k qubit-rows, ~31k gate-rows) | §8.1 |
| A7 | Some authoritative recalibration/regime marker might exist (`calibration_id`, etc.) | hypothesis this pass |

---

## 2. Probe log (what we ran → what came back)

| Probe | Goal | Result |
|---|---|---|
| **P1** Sparse days-back retention | How far back does `properties(datetime)` go? | Clean daily snapshots back to **≥180d**, all `lag 0`. A1 already wrong. |
| **P2** Day-by-day walk | Find exact back-edge + count snapshots | **Mis-shaped** (≤400 sequential calls, no progress print) → looked hung → Ctrl+C. My fault; replaced. |
| **P3** Exponential + binary search horizon | Find each device's back-edge cheaply | 404 `"backend not found"` = device **online date**, not retention limit. kingston **2025-03-15 (460d)**, marrakesh **2024-10-08 (619d)**, fez **2024-05-16 (764d)**. |
| **P4** Frequency-changepoint collector | Pull freq panel, detect coordinated jumps | **Garbage CSV**: all `0.0` (Oct 2024–Nov 20 2024), then all `NaN` (Nov 21 2024 →). My `try/except` swallowed the real error into silent NaNs — a probe should fail loud. |
| **P5** Schema inspection | Why did P4 fail? | `frequency` is **`None`** on both sides of a Nov-2024 schema break. Real qubit fields: `T1, T2, readout_error, prob_meas0_prep1, prob_meas1_prep0, readout_length`. |
| **P6** calibration_id / version cadence | Is there an authoritative regime label? | `calibration_id` = **None**. `backend_version` changes **sparsely** (~every 3 weeks): 1.0.18 → .19 → .20 → .21. Looked promising. |
| **P7** Version-vs-physics validation | Does a version bump = a noise-structure shift? | **Null.** med\|Δln T1\| at version changes **0.233** vs within-version **0.183** = **1.27×** (needed 3–5×); readout 0.0048 vs 0.0043. n=3. Version is administrative, not physical. |
| **P8** Raw T1 eyeball (5 qubits × 20 days) | Is the churn real or an artifact? | **Real.** `n_distinct` 16–19/20, full-precision raw values, smooth wandering. Found a duplicate row (06-08=06-09) and a real anomaly (q0 = 10.18 µs vs its 150–360 µs norm). |

---

## 3. Assumption → reality (what changed)

| Assumption | Verdict | Reality |
|---|---|---|
| A1 — 30-day retention | ❌ **Wrong** | Full device lifetime: 460 / 619 / 764 days. |
| A2 — γ ≈ 5.4, data-starved | ⚠️ **Reframed** | Over full span γ<1, but stationarity forbids using the full span as one block. Per short epoch γ>1 again. The "abundance" is in the *number* of stretches, not the depth of any one. |
| A3 — `frequency` available | ❌ **Wrong** | Not stored at all (`None`). Regime-via-frequency plan is dead. |
| A4 — `measure_2_error` | ❌ **Wrong (my error)** | Not present. Readout lives in `readout_error` + asymmetric `prob_meas0_prep1` / `prob_meas1_prep0`. |
| A5 — piecewise-stationary | ❌ **Wrong** | Continuous high-amplitude churn (~18% median \|Δln T1\| per snapshot) as the *baseline state*. No clean regime breaks detected by any signal tried. |
| A6 — row volumes | ⚠️ **Revise** | Multiply 30-day estimates by ~15–25× for full-span pulls (still <1M rows total; trivial for Postgres). |
| A7 — authoritative regime marker | ❌ **None found** | `calibration_id` null; `backend_version` is not physical (P7). No published re-tune/maintenance event log in the API. |

---

## 4. Corrected reference facts (use these going forward)

- **Coherence/readout fields actually available** (`props.qubit_property(q)` dict, value + timestamp each):
  `T1`, `T2`, `readout_error`, `prob_meas0_prep1`, `prob_meas1_prep0`, `readout_length`. **No** `frequency`, **no** `measure_2_error`.
- **Access path:** `BackendProperties.frequency()` → None; use `props.qubit_property(q)["T1"][0]` etc. `Target.qubit_properties[q]` also has `frequency=None` but gives `.t1/.t2`.
- **Units:** seconds (T1/T2 ~1e-4 → 100s of µs); convert ×1e6 for µs.
- **Retention back-edges:** kingston 2025-03-15, marrakesh 2024-10-08, fez 2024-05-16. 404 below that = device wasn't online (not a retention wall).
- **Cadence:** ~daily, clean. Gaps rare. **Dedup must check value-identical consecutive rows**, not just date collisions (caught a 06-08 = 06-09 byte-identical duplicate that slipped the date filter). Identical rows = fake perfect correlation if left in.
- **Common cross-processor window:** bounded by youngest device (kingston) → ~2025-03-15 to now (~455 days). Cross-processor comparisons must use this shared window; single-device longitudinal can use full span.
- **`backend_version`:** track it as metadata, but it is **not** a regime boundary.

---

## 5. Methodological consequences

1. **Regime hunt is closed as "churn, not regimes."** We tried two authoritative-ish signals (frequency jumps, version bumps) and one was unavailable, the other null. The data says the baseline is continuous correlated-or-not churn, not stationary blocks with breaks. Stop trying to segment.
2. **The pivot is favorable.** "Is the ~18% churn correlated across qubits?" is precisely what log-returns + correlation matrix + MP filtering measure (§5.1–5.3). High common-mode churn is the *raw material* for this analysis, not an obstacle.
3. **Robust stats & log-returns are now demonstrably necessary, not decorative.** The live q0 = 10.18 µs anomaly would, in raw differences, dominate that qubit's entire correlation signal (Δ ≈ −250 µs). In log-returns it's a bounded −3.2; MAD-based flagging (§6.7) catches it. We have a real example justifying §6.5–6.7 and the §7.2 quality gate.
4. **Per-qubit stability varies hugely** (q116: 1.28× range over 20d; q0: 35×). The CV stability score (§6.5) has real signal to capture; qubit selection by stability is viable.
5. **Stationarity still partially violated even without regimes.** T2 moved ~137 µs → ~32 µs between Oct 2024 and May 2026 — a large slow shift. So the first analysis stays within a recent contiguous stretch rather than the full 764 days. (See open item O1.)

---

## 6. Open items / next decisions

- **O1 — Window for the first matrix.** Default plan: the 1.0.21 stretch, ~2026-02-24 → now, ~115 daily snapshots, p=156 → **γ ≈ 1.35** (workable with Ledoit-Wolf shrinkage + permutation null). Alternative: a fixed-length recent window independent of version. Decide before building.
- **O2 — Dedup rule.** Add value-identical-consecutive-row check to the quality gate (not just date dedup).
- **O3 — Cross-processor scope.** Confirm we run the first matrix on marrakesh alone, then replicate on kingston/fez over the common window as a consistency check (recurrence-across-devices = stronger evidence than one matrix).
- **O4 — Readout fields.** Decide whether to carry both `prob_meas0_prep1`/`prob_meas1_prep0` or just `readout_error` into the warehouse (proposal §4.1 table needs updating to real field names regardless).

---

## 7. Immediate next step

Build the **first real T1 log-return correlation matrix** on the 1.0.21 stretch and inspect its eigenvalue spectrum against the Marchenko–Pastur floor (and the permutation null). Structure as two pieces: (a) full 156-qubit T1 panel pull → saved CSV (slow, run once); (b) correlation + eigenanalysis on the saved panel (fast, iterate freely). This is the first genuine result — whether structured common-mode noise is detectable at all.
