# Quantum Hardware Observatory — The Math & Statistics Behind Every Decision

A study guide. Each section states **the decision we made**, **the concept it rests on**, **the key formula**, and **what to ask to go deeper**. Read top to bottom — later choices depend on earlier ones. The spine of the whole project is Part I (the dimensional regime); almost every other decision is downstream of it.

---

## Part I — The Dimensional Regime (the spine)

This is the single most important idea in the project. Everything about which methods are valid, and how much we can trust them, comes back to one ratio.

### 1.1 The ratio γ = p / N

- **p** = number of variables = 156 qubits (the things we correlate).
- **N** = number of observations = number of daily snapshots (minus 1 for log-returns).
- **γ = p / N** measures how data-starved the estimation is.

**The decision it drove:** the entire proposal was originally written for N = 29, giving γ ≈ 5.4 — a severely under-sampled regime. When the probes revealed 460–764 days of retrievable history, N jumped into the hundreds and γ fell below 1. That single change rewrites which methods are valid and how strong the claims can be.

**Why it matters:** a p×p correlation matrix estimated from N observations has **rank at most N − 1** (one degree of freedom is lost to demeaning). If N − 1 < p, the matrix is *rank-deficient* — it has p − (N − 1) eigenvalues that are *exactly zero by construction*, carrying no information. At N = 29, only 28 of 156 eigenvalues were even estimable. At N = 240, the matrix is full rank with margin to spare.

*Ask ChatGPT:* "Why does demeaning a data matrix cost one degree of freedom, and why does the sample covariance rank equal min(p, N−1)?"

### 1.2 Random Matrix Theory and the Marchenko–Pastur law

**The decision it supports:** how do we tell a *real* correlation from one that's just noise? RMT gives the answer by describing what the eigenvalue spectrum looks like when there is **no real correlation at all** (the null).

For a correlation matrix of p pure-noise variables with N observations, the non-zero eigenvalues don't scatter randomly — they fill a predictable band, the **Marchenko–Pastur distribution**, supported on:

  a = (1 − √γ)²  (lower edge)
  b = (1 + √γ)²  (upper edge)

Any eigenvalue **above b** is too large to be noise — it signals real shared structure.

- At γ = 5.4 (old): edges ≈ [1.74, 11.0], plus a point mass of weight (1 − 1/γ) ≈ 0.81 sitting at zero (the rank-deficient eigenvalues).
- At γ ≈ 0.65 (kingston, full span): edges ≈ [0.04, 3.26], **no** point mass at zero. The noise floor (b) dropped from 11 to ~3.3, so a signal eigenvalue has a much lower, sharper bar to clear. This is *why more data made the analysis stronger, not just longer.*

*Ask ChatGPT:* "Derive the Marchenko–Pastur distribution's edges and explain the point mass at zero when p > N. How is it used to clean financial correlation matrices (Laloux, Bouchaud, Potters)?"

---

## Part II — Constructing the Signal

Before correlating anything, we have to turn a raw T1 time series into a well-behaved signal. Two ideas govern this.

### 2.1 Stationarity (the assumption everything secretly depends on)

**The decision it forced:** correlation estimation assumes the thing you're estimating — the "true" correlation structure C — **does not change over the window**. A process is *(weakly) stationary* if its mean, variance, and autocovariance are constant in time. T1 time series are **not** stationary, and recognizing the *two distinct ways* they fail is what reshaped the whole plan:

1. **Drift within a regime** — between recalibrations, the same physical defects couple to the same qubits; the structure slowly wanders but keeps its identity. → handled by rolling windows.
2. **Regime change** — a re-tune or thermal cycle doesn't move the structure, it **replaces** it. Re-tune a qubit's frequency and a resonant defect can drop out entirely while a new one appears. The "community" doesn't drift, it dissolves. → this is why we added **changepoint detection** (Part VII) and why a single 764-day matrix is meaningless.

This distinction is the conceptual heart of the project's current direction.

*Ask ChatGPT:* "Explain weak vs strict stationarity, and the difference between a slowly drifting process and a regime-switching process. Why does correlation estimation break under each?"

### 2.2 Log-returns (why we don't correlate raw T1)

**The decision:** instead of raw values X_i(t) or raw differences, we correlate **log-returns**:

  r_i(t) = log X_i(t+1) − log X_i(t)

Two reasons:
- **Multiplicative physics:** a resonant defect cuts T1 by a *fraction*, not a fixed amount. Logs turn multiplicative effects into additive ones, matching the physics.
- **Stationarity & noise:** raw levels drift (non-stationary); differencing makes them closer to stationary. Logs also normalize fluctuations relative to each qubit's baseline, avoiding "correlation of noise-of-noise."

*Ask ChatGPT:* "Why are log-returns standard in time-series finance? How does the log transform stabilize variance for multiplicative noise, and why is differencing used to induce stationarity?"

---

## Part III — The Correlation Matrix and Its Decomposition

### 3.1 Correlation matrix basics

C_ij = Corr(r_i, r_j) is **symmetric** and **positive semi-definite** (PSD). PSD means all eigenvalues ≥ 0 — which is exactly why the MP "band of eigenvalues" picture even makes sense.

*Ask ChatGPT:* "Why is a correlation matrix always symmetric PSD, and what do its eigenvalues/eigenvectors represent geometrically (PCA)?"

### 3.2 Eigendecomposition / PCA / spectral methods

Decomposing C into eigenvalues λ and eigenvectors v is **Principal Component Analysis**. Each (λ, v) pair is a "mode": v says *which qubits move together*, λ says *how much* of the total variance that mode explains. Large λ with above-noise magnitude = a real collective mode.

### 3.3 The common-mode confound (the "market mode")

**The decision:** the largest eigenvalue is *expected* to be huge and **boring**. In finance it's the "market mode" — every stock moving together. Our analogue is **global drift**: a fridge thermal cycle or chip-wide calibration shift nudging all 156 qubits at once. It produces one giant eigenvalue with a **near-uniform eigenvector**, and it tells us nothing about *localized* structure.

So we **deflate** it: form the rank-1 global component and subtract it,

  C_global = λ₁ v₁ v₁ᵀ      C_residual = C − C_global

and run *all* downstream analysis on C_residual. The scientific claim rests entirely on what survives this removal.

*Ask ChatGPT:* "What is matrix deflation / removing the leading principal component, and why is the top eigenvector of a correlation matrix often a near-uniform 'market mode'?"

### 3.4 Participation ratio (telling global from local)

**The decision:** how do we *quantify* whether a mode is "global" (delocalized) or "local" (a few qubits)? The participation ratio of a normalized eigenvector:

  PR = 1 / Σ_i v_i⁴

PR ≈ p means the mode spreads across all qubits (global/uninteresting); PR small means it's concentrated on a few (local/interesting). It's also tracked over time in the dynamic analysis.

*Ask ChatGPT:* "Define the participation ratio / inverse participation ratio and explain how it measures eigenvector localization."

---

## Part IV — Is the Structure Real? (Significance Testing)

Two tests, one parametric and one not.

### 4.1 MP edge as a parametric reference

The MP upper edge b (Part I) is the *theoretical* noise ceiling. But it assumes idealized conditions — iid, stationary, light tails — that calibration data violates. So we treat it as a **guideline, not a verdict**.

### 4.2 The permutation null (our primary test)

**The decision:** we make the significance test assumption-free. The recipe:
1. For each qubit *independently*, randomly **shuffle its log-return time series in time**. This destroys all *cross-qubit* correlation while preserving each qubit's own marginal distribution exactly.
2. Recompute the correlation matrix and its top residual eigenvalue (after global-mode removal).
3. Repeat ~1,000 times → an **empirical null distribution** of "what the top eigenvalue looks like when there is provably no cross-correlation."
4. If the real top residual eigenvalue exceeds the 99th percentile of that null, it's significant at the 1% level.

**Why it beats the MP edge here:** it makes *no* distributional assumption, so it stays valid under non-stationarity, heavy tails, and finite samples. It converts the claim from "exceeds a theoretical threshold" to "exceeds what we actually observe under the explicit no-correlation hypothesis."

*Ask ChatGPT:* "Explain permutation / randomization tests and why shuffling each series in time preserves marginals but destroys cross-correlations. How does this compare to parametric significance thresholds?"

---

## Part V — Network / Graph Methods

Once we have C_residual, we treat qubits as nodes in a graph and look for structure.

### 5.1 From correlation matrix to graph + the Laplacian

Edges weighted by |C_residual,ij| above a threshold. The **graph Laplacian** L = D − A (D = degree matrix, A = adjacency) is the central operator; its eigenvalues/eigenvectors reveal cluster structure (this is **spectral clustering**).

*Ask ChatGPT:* "What is the graph Laplacian L = D − A, why do its small eigenvalues reveal community structure, and how does spectral clustering use them?"

### 5.2 Community detection (Louvain / modularity)

**The decision:** find groups of qubits more correlated with each other than with the rest. The **Louvain algorithm** greedily maximizes **modularity** (a score for how much denser within-group connections are than expected by chance). The key test: do the detected communities align with *spatially contiguous regions* of the chip's coupling map?

*Ask ChatGPT:* "Define modularity and explain how the Louvain algorithm maximizes it. How does it differ from spectral clustering?"

### 5.3 Minimum Spanning Tree + the Mantegna distance

**The decision:** to expose the *backbone* of dependency, convert correlation to a **distance** and find the tree connecting all qubits with minimum total distance.

  d_ij = √(2 (1 − C_residual,ij))

This is the **Mantegna distance** — a *proper metric* (satisfies the triangle inequality) on [0, 2]: perfectly correlated → 0, uncorrelated → √2, anti-correlated → 2. The **MST** picks 155 edges (for 156 nodes) with no cycles, the minimal hierarchical skeleton.

*Ask ChatGPT:* "Why is √(2(1−C)) a valid metric derived from correlation (Mantegna 1999)? What does a minimum spanning tree of a correlation matrix reveal in econophysics?"

---

## Part VI — The Central Hypothesis Test (Topology Alignment)

**The decision:** the *interesting* finding is whether residual structure aligns with the physical chip, not just that it exists. We measure **overlap**: what fraction of MST edges (or community boundaries) coincide with real coupling-map edges, compared to a **random baseline**:

  baseline ≈ 352 coupling edges / C(156, 2) = 352 / 12,090 ≈ 2.9%

If observed overlap ≫ 2.9%, the noise structure is spatially local (real hardware modes); if ≈ 2.9%, it's not topology-aligned.

*Ask ChatGPT:* "How do you test whether two edge sets overlap more than chance? What's the right random baseline / hypergeometric expectation for edge overlap on a graph?"

---

## Part VII — The Regime Layer (newest, and why we probe it first)

This is the layer the original proposal lacked. It exists because of the stationarity distinction in 2.1.

### 7.1 Changepoint detection

**The decision:** before *any* correlation work, segment each processor's timeline into **stationary epochs** and run everything *within* an epoch, never across one. Finding the boundaries is a **changepoint detection** problem — locating times where a series' statistical properties change abruptly.

Our boundary signal: a **coordinated jump** — many qubits' frequencies stepping at once on a single date (a re-tune signature), as opposed to one qubit drifting.

*Ask ChatGPT:* "Survey changepoint detection methods — CUSUM, binary segmentation, PELT, Bayesian changepoint — and when each is appropriate for multivariate panel data."

### 7.2 Robust statistics (MAD and the magic 1.4826)

**The decision:** detect jumps using **robust** scale, not mean/standard deviation, because outliers are exactly what we're hunting and they'd corrupt non-robust estimators.

  MAD = median( |x − median(x)| )
  robust σ̂ = 1.4826 × MAD

The factor **1.4826** makes MAD a consistent estimator of the standard deviation *for Gaussian data* (it's 1/Φ⁻¹(0.75)). A qubit "jumped" if |Δf_i| > k · σ̂_i (we used k = 6); a date is a regime boundary if a large fraction of qubits jumped together. The same MAD logic powers the anomaly flag in Part IX.

*Ask ChatGPT:* "Why is the median absolute deviation robust to outliers, and where does the 1.4826 scaling constant come from?"

### 7.3 Why this gates the whole plan

The epoch split only helps if epochs are **long enough** that N still exceeds p = 156 *within an epoch*. If a processor re-tunes every 3 weeks, epochs are ~21 snapshots, γ shoots back above 7, and the abundance was an illusion. That's the exact number the regime probe reports. Epoch length, not total span, is what determines whether γ < 1 truly holds.

---

## Part VIII — Estimator Robustness (Ledoit–Wolf Shrinkage)

**The decision:** even with γ < 1, sample covariance eigenvalues are noisy when p is comparable to N. **Shrinkage** stabilizes them:

  Ĉ_shrink = (1 − δ) C_sample + δ F

where F is a structured target (e.g., scaled identity or constant-correlation) and δ ∈ [0,1] is the **optimal shrinkage intensity** chosen to minimize expected error (Ledoit–Wolf give a closed form). It pulls extreme sample eigenvalues toward the mean — trading a little bias for a large variance reduction. Less critical now that γ < 1, but still a clean robustness improvement.

*Ask ChatGPT:* "Explain Ledoit–Wolf shrinkage of covariance matrices: the bias–variance tradeoff, the shrinkage target, and how the optimal intensity δ is derived."

---

## Part IX — The Physics-Derived KPIs (supporting layer)

These per-qubit metrics feed the analysis and serve as standalone tools.

### 9.1 The Lindblad relation and the T2 ≤ 2·T1 bound

From the Lindblad master equation governing open-quantum-system decoherence:

  1/T2 = 1/(2 T1) + 1/Tφ

Since pure dephasing 1/Tφ ≥ 0, this forces **T2 ≤ 2·T1** — a hard physical bound used as a *data-quality gate* (a snapshot violating it is corrupt). Pure dephasing is then recovered as 1/Tφ = 1/T2 − 1/(2 T1).

*Ask ChatGPT:* "Where does 1/T2 = 1/(2T1) + 1/Tφ come from in the Lindblad master equation, and why does it bound T2 ≤ 2T1?"

### 9.2 Coefficient of variation, trend slope, anomaly flag

- **Stability score:** CV = σ/μ over a rolling window — dimensionless relative dispersion.
- **Trend slope:** ordinary least-squares slope (with R²) — detects qubits actively changing regardless of current value.
- **Anomaly flag:** |value − rolling median| > 3 × 1.4826 × MAD — a robust ~3σ rule (same machinery as 7.2).

*Ask ChatGPT:* "Compare coefficient of variation, OLS trend slope, and robust z-score (MAD-based) anomaly detection — when is each the right summary of a noisy time series?"

---

## Part X — Suggested Learning Order & The Econophysics Through-Line

**Order to study:** start with **stationarity (2.1)** and **the γ ratio + Marchenko–Pastur (Part I)** — they frame everything. Then **PCA/eigendecomposition (3.2–3.3)**, then **permutation tests (4.2)**, then the **graph methods (Part V–VI)**, then **changepoints + robust stats (Part VII)**, and finally **shrinkage (VIII)** and the **physics KPIs (IX)**.

**The unifying idea:** almost every tool is borrowed from **econophysics** — the statistical study of financial correlation matrices (Laloux–Bouchaud–Potters for RMT cleaning; Mantegna for correlation-based MSTs). A qubit's T1 series is treated like an asset's price, the global mode like the market, the residual structure like sector co-movement.

**Where the analogy holds:** cross-sectional correlation, the market/global mode, RMT noise cleaning.

**Where it breaks (and why we added Part VII):** financial returns are roughly stationary over moderate windows; quantum calibration has *hard regime changes* (re-tunes) that violate stationarity discontinuously. So we keep the econophysics toolkit but precede it with changepoint segmentation — a step a finance analysis usually doesn't need.

*Final integrative question for ChatGPT:* "How is analyzing a panel of qubit T1 time series mathematically analogous to analyzing a panel of stock returns, and where does the analogy break down due to non-stationarity from hardware re-tuning?"
