# Technical Project Report for Peer / AI Critical Review

**Project:** Active-Learning Surrogate Modeling & Stability-Aware Multi-Objective Optimization of 3D-Printed Hollow Tapered Polymer/Composite Energy-Absorbing Pins  
**Repository Path:** `C:\Users\Trust.Computer\Desktop\PIN-ML-Surrogate`  
**Target Use:** Dual-purpose (1) Standalone reproducible GitHub repository, (2) Foundation for a second Q1 journal paper (building upon an experimentally/numerically validated baseline pin study, `PIN-V2`, targeting journals such as *Thin-Walled Structures*, *Composite Structures*, or *Materials & Design*).

---

## 1. Purpose of This Report
This report summarizes the complete finite-element (FE), machine learning (ML), active learning (AL), multi-objective optimization (MOO), and multi-material workflow executed so far (**129 Abaqus/Standard implicit FEA runs, 100% convergence**). It is intended for critical technical review to identify:
1. Any methodological gaps, statistical/ML weaknesses, or FEA modeling concerns a strict Q1 reviewer would raise.
2. Whether additional Abaqus runs (e.g., mesh sensitivity on thin-walled hollow pins, imperfection sensitivity, physics-informed surrogates, or additional AL iterations) are needed before drafting the manuscript.

---

## 2. Parametric Geometry, Mesh, and Abaqus/Standard FEA Pipeline

### 2.1 Continuous 4D Design Space
Each specimen is an axisymmetric hollow or solid frustum (tapered pin) defined by 4 continuous geometric variables:

| Variable | Symbol | Range | Physical Meaning |
| :--- | :---: | :---: | :--- |
| Base outer diameter | $D_b$ | $[10.0,\ 16.0]\text{ mm}$ | Base cross-section & load capacity |
| Taper ratio | $\alpha = D_t / D_b$ | $[0.50,\ 1.00]$ | Frustum taper ($0.50$: sharp frustum; $1.00$: cylinder) |
| Initial height | $H_0$ | $[16.0,\ 40.0]\text{ mm}$ | Slenderness & buckling regime control |
| Relative wall thickness | $\beta = t(z)/R_o(z) = 1 - R_i(z)/R_o(z)$ | $[0.35,\ 1.00]$ | Proportional hollow wall thickness ($\beta \ge 0.92 \to$ solid O-grid, area jump $\le 0.64\%$) |

- **Printability check:** Minimum wall thickness at the worst corner ($D_b = 10\text{ mm}, \alpha = 0.50, \beta = 0.35$) is $t_{\min} = 0.875\text{ mm}$ ($> 2 \times 0.4\text{ mm}$ FDM nozzle perimeters).

### 2.2 Pure-Python Headless Mesher & Flat `.inp` Architecture
- **No CAE dependency:** Built a pure-Python (`numpy`) structured hexahedral (`C3D8`, fully integrated, zero hourglass `ALLAE = 0%`) mesher (`src/mesher.py`):
  - **Hollow ($\beta < 0.92$):** Structured annular hex mesh, $n_\theta = 24$, $n_r \in [2, 5]$ (adaptive to $\sim 1.15\text{ mm}$ radial size, minimum 2 elements through wall thickness), $n_z = \max(14, \text{round}(H_0/1.25))$.
  - **Solid ($\beta \ge 0.92$):** Conformal 5-block O-grid (butterfly) hex mesh with $n_{\text{core}} = 6, n_{\text{ring}} = 3$ ($24$ perimeter divisions matching the hollow mesh).
  - Every element is verified for strictly positive Jacobian determinant prior to `.inp` export.
- **Flat `.inp` solver setup (`src/inp_builder.py`):**
  - Solver: Abaqus/Standard `*Static, nlgeom=YES, inc=400, stabilize=1.5e-4, allsdtol=0.05` (auto-retry with `3.5e-4` if needed; **0 retries were required across all 129 runs**).
  - Platens: Rigid `R3D4` plates (`RP_BOT` encastre, `RP_TOP` compressed along $-Z$ with all other DOFs fixed), pin end nodes tied via `*Rigid Body, tie nset=...`.
  - Contact: `NODE TO SURFACE` between pin lateral nodes and rigid platens, Coulomb friction $\mu = 0.20$, HARD pressure-overclosure.
  - Loading: Constant nominal compressive strain $\varepsilon_{\text{nom}} = 0.45$ ($\text{stroke} = 0.45 H_0$) for fair height-independent comparison.
  - Geometric imperfection: First-mode sinusoidal perturbation $\delta_x(z) = 0.002 H_0 \sin(\pi z / H_0)$ to trigger realistic bifurcation in slender pins.
  - Quality gates: `completion_ratio >= 0.98`, `ALLAE = 0%`, `ALLSD / ALLIE < 5%` (actually max observed across all 129 runs was `4.89%`).

### 2.3 Constitutive Models (`mm-t-s` units)
- **Primary DoE & Optimization Material (`PLA`):** Matches the experimentally calibrated V11 card from `PIN-V2`:
  - $E = 1150\text{ MPa}$, $\nu = 0.30$, $\rho = 1.233 \times 10^{-9}\text{ t/mm}^3$, softening plasticity: $(52.0, 0.000)$, $(43.0, 0.163)$, $(35.5, 0.357)$, $(28.0, 0.598)$.
- **Multi-Material Study (5 additional literature-calibrated grades from `materials_corrected.inp`, isotropic elastic-perfectly plastic):**
  - `PLA/Carbon`: $E=1530\text{ MPa}, \nu=0.33, \rho=1.300\text{e-}9, \sigma_y=73.4\text{ MPa}$
  - `PLA/Glass`: $E=1039\text{ MPa}, \nu=0.33, \rho=1.256\text{e-}9, \sigma_y=42.5\text{ MPa}$
  - `PP`: $E=770\text{ MPa}, \nu=0.45, \rho=9.46\text{e-}10, \sigma_y=30.0\text{ MPa}$
  - `PP/Carbon` (10 wt% short-CF): $E=3456\text{ MPa}, \nu=0.35, \rho=9.47\text{e-}10, \sigma_y=34.5\text{ MPa}$
  - `PP/Glass`: $E=2400\text{ MPa}, \nu=0.35, \rho=1.040\text{e-}9, \sigma_y=45.0\text{ MPa}$

### 2.4 Extracted Outputs & Automated Failure-Mode Classification (`src/extract_odb.py`)
For each run, `abaqus python` extracts from the `.odb`:
- $P_{\text{init}}$ (kN): Initial peak / yield onset force within first $22\%$ of stroke.
- $\text{EA}$ (J): $\int_0^{u_{\max}} F(u)\,du$.
- $\text{SEA}$ (kJ/kg): $\text{EA} / m$, where $m = \rho V_{\text{analytical}}$.
- $\text{CFE}$ (-): $P_{\text{mean}} / P_{\text{peak}}$, where $P_{\text{mean}} = \text{EA} / u_{\max}$.
- `max_sway_x_mm`: Maximum centroidal lateral X-shift across 0.5 mm Z-slices (separating true lateral buckling sway from axisymmetric radial barreling).
- **Failure-mode label (rule-based from FEA kinematics & load-drop):**
  - `Global_Buckling`: `max_sway_x / Db >= 0.30` OR (`P_min_post / P_init < 0.72` AND `max_sway_x / Db >= 0.18`).
  - `Local_Taper_Collapse`: `alpha < 0.80` AND `P_peak / P_init >= 1.15` without global sway.
  - `Axial_Barreling`: Stable axisymmetric crushing.

---

## 3. Pilot Verification Results (4 Runs with `datacheck`)

| Pilot Case | $(D_b, \alpha, H_0, \beta)$ | $P_{\text{init}}$ (kN) | $\text{EA}$ (J) | $\text{SEA}$ (kJ/kg) | $\text{CFE}$ | Sway (mm) | `ALLSD` | Mode |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `pilot_v11_base` | $(12.12, 1.00, 20.0, 1.00)$ | 6.078 | 48.35 | 17.00 | 0.825 | 0.69 | 0.69% | `Axial_Barreling` |
| `pilot_hollow_thin` | $(14.00, 0.55, 22.0, 0.35)$ | 1.709 | 23.31 | 15.65 | 0.641 | 0.07 | 2.38% | `Local_Taper_Collapse` |
| `pilot_slender_buck` | $(10.00, 0.80, 40.0, 0.60)$ | 2.350 | 37.49 | 14.17 | 0.886 | 8.17 | 4.30% | `Global_Buckling` |
| `pilot_short_thick` | $(16.00, 0.70, 16.0, 0.90)$ | 6.523 | 52.23 | 18.22 | 0.777 | 0.02 | 3.27% | `Local_Taper_Collapse` |

- `pilot_v11_base` reproduces the archived V11 `v11_cir_base` benchmark ($24.01\text{ kN} / 4 = 6.003\text{ kN}$, $\text{EA} = 46.98\text{ J}$) within **1.2%** on $P_{\text{init}}$ and **2.9%** on $\text{EA}$.

---

## 4. Initial DoE (`N = 90` Maximin LHS), Surrogate Benchmarking & SHAP

- **DoE:** 90 Maximin Latin Hypercube samples (`scipy.stats.qmc.LatinHypercube`, `optimization="random-cd"`, `seed=42`). **90/90 completed** (`comp = 1.000`, `ALLSD < 5%`).
- **Class distribution:** `Local_Taper_Collapse` ($n=46$), `Axial_Barreling` ($n=23$), `Global_Buckling` ($n=21$).
- **Physical discovery in phase map (`fig1_doe_overview.png`):** Tapering ($\alpha < 0.80$) delays the onset of `Global_Buckling` from $H_0/D_b \approx 2.4$ (cylinders) out to $H_0/D_b \approx 3.0\text{–}3.6$.

### 4.1 Repeated 5-Fold CV Comparison (`3 repeats × 5 folds`, `N = 90`)

| Target | Model | $R^2$ (Mean $\pm$ SD) | RMSE | MAE | MAPE (%) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **$P_{\text{init}}$ (kN)** | **GPR (Kriging)** | **$0.9990 \pm 0.0007$** | 0.0517 | 0.0338 | **1.19%** |
| | SVR (RBF) | $0.9757 \pm 0.0089$ | 0.2677 | 0.1808 | 5.61% |
| | XGBoost | $0.8609 \pm 0.0465$ | 0.6355 | 0.4843 | 13.78% |
| | Random Forest | $0.8287 \pm 0.0543$ | 0.7055 | 0.5404 | 15.70% |
| **$\text{EA}$ (J)** | **GPR (Kriging)** | **$0.9892 \pm 0.0045$** | 2.2815 | 1.6419 | **3.33%** |
| | SVR (RBF) | $0.9716 \pm 0.0108$ | 3.7361 | 2.6937 | 6.49% |
| | XGBoost | $0.8196 \pm 0.0433$ | 9.5242 | 7.3911 | 15.97% |
| | Random Forest | $0.7013 \pm 0.0716$ | 12.1498 | 9.4339 | 20.67% |
| **$\text{SEA}$ (kJ/kg)** | **GPR (Kriging)** | **$0.5981 \pm 0.1684$** | 0.7006 | 0.5032 | **3.19%** |
| | SVR (RBF) | $0.5932 \pm 0.1531$ | 0.7070 | 0.5159 | 3.23% |
| | Random Forest | $0.5335 \pm 0.1340$ | 0.7710 | 0.5572 | 3.53% |
| | XGBoost | $0.4795 \pm 0.1305$ | 0.8182 | 0.6005 | 3.82% |
| **$\text{CFE}$ (-)** | **GPR (Kriging)** | **$0.7409 \pm 0.0885$** | 0.0345 | 0.0254 | **3.24%** |
| | SVR (RBF) | $0.6715 \pm 0.0691$ | 0.0394 | 0.0295 | 3.74% |
| | XGBoost | $0.6245 \pm 0.1425$ | 0.0419 | 0.0311 | 3.95% |
| | Random Forest | $0.5892 \pm 0.2502$ | 0.0429 | 0.0309 | 3.89% |

- **Failure-Mode Classifier (5-Fold Stratified CV):** Random Forest achieved **90.0% Accuracy, 0.877 Macro-F1** (XGBoost: 87.8%, 0.855).
- **SHAP Mean $|$SHAP$|$ Feature Importance (XGBoost `TreeExplainer`):**
  - $P_{\text{init}}$: $\alpha$ (`1.022`) > $D_b$ (`0.820`) > $\beta$ (`0.413`) > $H_0$ (`0.066`)
  - $\text{EA}$: $D_b$ (`12.15`) > $H_0$ (`7.99`) > $\alpha$ (`7.01`) > $\beta$ (`5.41`)
  - $\text{SEA}$: $H_0$ (`0.506`, negative due to buckling) > $\alpha$ (`0.438`) > $D_b$ (`0.364`) > $\beta$ (`0.160`)
  - $\text{CFE}$: $\alpha$ (`0.0457`) > $H_0$ (`0.0164`) > $D_b$ (`0.0090`) > $\beta$ (`0.0060`)

---

## 5. Stability-Aware NSGA-II & Active-Learning Infill (`N = 90 -> 104`)

### 5.1 Evolution of the Optimization Formulation
1. **Stage A ($P_{\text{init}} \le 6.0\text{ kN}$ only):** Found high-CFE designs (`0.909`) that achieved flat load plateaus via **global sway buckling** (`sway = 6.6–8.1 mm`), which is structurally undesirable.
2. **Stage B (Stability-Aware NSGA-II on $N=90$):** Added explicit anti-buckling constraints:
   - $P_{\text{init}} \le 6.0\text{ kN}$, $P_{\text{RF}}(\text{Global\_Buckling}) \le 0.08$, $\widehat{\text{sway}}/D_b \le 0.08$, $H_0/D_b \le 2.15$.
   - Direct Abaqus verification showed `safe_max_sea` (`1.86% SEA err, 0.35% CFE err`) and `safe_knee` (`1.49% SEA err, 1.36% CFE err, 0.00% P_init err`) were highly accurate and 100% `Axial_Barreling`, **but `safe_max_cfe` pushed into the thin-wall hypercube corner ($\beta = 0.35, H_0 = 16\text{ mm}$) where GPR extrapolation error rose to 11.67% (SEA) and 9.48% (CFE)**.
3. **Stage C (Active-Learning Infill, $N = 90 \to 104$):**
   - Merged the 90 LHS + 6 prior verified runs + **8 new max-uncertainty Sobol infill points** (maximizing normalized $\tilde{\sigma}_{\text{SEA}} + \tilde{\sigma}_{\text{CFE}}$ with minimum 4D spacing $\ge 0.14$). All 8 infill runs converged 100%.
   - Retrained GPR CV $R^2$: **$\text{SEA}$ jumped from `0.598` $\to$ `0.685`**, Sway-Ratio GPR $R^2$ jumped from `0.799` $\to$ `0.837` (while CFE CV $R^2$ shifted from `0.741` $\to$ `0.589` because the 8 extreme corner infill points introduced sharper local-buckling variance into the 5-fold CV, with SVR RBF reaching `0.645`).
   - **Direct Abaqus Verification of AL-Updated Stability-Aware Pareto Optima:**

| AL-Verified Design | $(D_b, \alpha, H_0, \beta)$ | $\text{SEA}$ (ML / FEA) | Err | $\text{CFE}$ (ML / FEA) | Err | $P_{\text{init}}$ (ML / FEA) | Err | $\text{EA}$ (J) | Sway (mm) | Mode (FEA) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`al_max_sea`** | $(14.32, 0.835, 28.21, 0.732)$ | 18.20 / **18.01** | **1.04%** | 0.811 / **0.832** | **2.46%** | 5.996 / **5.990** | **0.10%** | **79.07** | 0.14 | `Axial_Barreling` |
| **`al_knee`** | $(12.81, 0.919, 19.72, 0.863)$ | 17.93 / **17.87** | **0.33%** | 0.839 / **0.838** | **0.17%** | 5.998 / **5.993** | **0.09%** | 50.66 | 0.06 | `Axial_Barreling` |
| **`al_max_cfe`** | $(13.28, 0.941, 16.00, 0.658)$ | 17.23 / **17.70** | **2.66%** | 0.849 / **0.849** | **0.04%** | 5.999 / **6.009** | **0.17%** | 40.22 | 0.04 | `Axial_Barreling` |

- **Result:** All 3 AL-verified optima are hollow tapered pins in `Axial_Barreling`, all 3 simultaneously beat the solid V11 baseline on **both SEA and CFE**, and the corner `Max-CFE` error dropped from **11.67% / 9.48% down to 2.66% / 0.04%**.

---

## 6. Multi-Material × Geometry Synergy Study (`6 Materials × 3 Geometries` = 18 Runs)

All 18 Abaqus/Standard jobs converged 100% in `Axial_Barreling` (`ALLSD <= 3.44%`, `sway <= 0.38 mm`):

| Material | `V11_Base` SEA (kJ/kg) | `Opt_Knee` SEA (kJ/kg) | `Opt_Max_SEA` SEA (kJ/kg) | `Opt_Max_SEA` EA (J) | `Opt_Max_SEA` $P_{\text{init}}$ (kN) | `Opt_Max_SEA` CFE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **PLA / Carbon** | 30.99 | **31.63** | 31.56 | **146.11** | 9.65 | 0.728 |
| **PP / Glass** | 24.69 | 24.88 | **25.06** | **92.80** | 6.09 | 0.740 |
| **PP / Carbon** | 21.05 | **21.14** | 21.04 | 70.95 | 4.68 | 0.762 |
| **PLA / Glass** | 18.75 | 18.90 | **18.91** | 84.55 | 5.63 | 0.721 |
| **PP (Neat)** | 17.79 | 17.91 | **17.96** | 60.51 | 4.02 | 0.724 |
| **PLA (Neat)** | 17.00 | 17.87 | **18.01** | 79.07 | 5.99 | 0.832 |

---

## 7. Self-Identified Potential Weaknesses & Questions for Critical Review

To help the reviewer give maximally targeted feedback, here are the main areas we suspect a strict Q1 reviewer might challenge:

1. **Moderate CV $R^2$ on `SEA` (0.685) and `CFE` (0.589–0.741) despite low MAPE (~3.2–4.1%):**
   - `EA` has $R^2 = 0.989$, whereas `SEA = EA / m` has $R^2 = 0.685$ because `SEA` spans a narrow range (~14–18.3 kJ/kg) with a sharp cliff at the buckling boundary.
   - *Question:* Should we implement a **Physics-Informed Surrogate** ($\widehat{\text{SEA}}(x) = \widehat{\text{EA}}(x)/m_{\text{exact}}(x)$, and $\widehat{\text{CFE}}(x) = \widehat{P}_{\text{mean}} / \widehat{P}_{\text{peak}}$) or **regime-conditioned / Mixture-of-Experts GPR** (separate surrogates for buckling vs. non-buckling) to boost `SEA` and `CFE` CV $R^2$ above 0.85–0.90?
2. **SHAP computed on XGBoost while GPR was used for NSGA-II:**
   - Currently, `fig3_shap_analysis.png` uses `TreeExplainer` on XGBoost, while GPR is the winning surrogate used in NSGA-II.
   - *Question:* Should we also run `shap.KernelExplainer` (or Sobol global sensitivity indices $S_1, S_T$ via `SALib`/Monte Carlo) directly on the winning **GPR** model so interpretability and optimization use the exact same surrogate?
3. **Mesh convergence & imperfection sensitivity on thin-walled hollow pins:**
   - We validated the solid O-grid mesh against the V11 benchmark (`pilot_v11_base`), but we have not yet run a formal $2\times$ mesh-refinement check (or imperfection amplitude sensitivity $\delta_0/H_0 \in \{0.001, 0.002, 0.005\}$) specifically on a **thin-walled hollow tapered pin** ($\beta = 0.35\text{–}0.73$).
   - *Question:* Is a 3–4 run mesh & imperfection sensitivity table on `al_max_sea` + `pilot_hollow_thin` essential for Q1 acceptance?
4. **Constitutive asymmetry in the Multi-Material study:**
   - Neat `PLA` uses a 4-point softening plasticity curve, whereas the 5 composite/PP cards from `materials_corrected.inp` are isotropic elastic-perfectly plastic (no softening/damage/fracture, and no FDM printing anisotropy).
   - *Question:* How should this be framed (or should we add a brief remark/sensitivity check on softening vs. EPP)?
5. **Relative gain in `SEA` (+6.3% on neat PLA) vs. `EA` (+63.5%):**
   - For neat PLA, `al_max_sea` improves `SEA` by +6.0–6.3% (`18.01` vs `17.00 kJ/kg`) and `EA` by +63.5% (`79.07` vs `48.35 J`), while for EPP composites the `SEA` gain of `Opt_Max_SEA` over `V11_Base` is smaller (~1–2%) because EPP lacks strain softening (though `EA` still jumps +55–57% at similar $P_{\text{init}}$).
   - *Question:* Should we also include an **explicit weight-reduction / multi-pin array comparison** or **re-run NSGA-II with a tighter $P_{\text{init}}$ constraint (e.g., $P_{\text{init}} \le 4.5\text{ kN}$)** or **add `mass` as a 3rd objective** to highlight stronger geometric gains?
6. **Self-contact & local wall buckling in thin hollow pins:**
   - Currently contact is `NODE TO SURFACE` between pin sides and platens (no internal self-contact). For $\varepsilon_{\text{nom}} = 0.45$, is self-contact triggered in any thin-walled hollow pin, or should we verify 1–2 thin-wall cases with `*Contact Pair` self-contact / Abaqus/Explicit?

---

## 8. Generated Figures & Key Artifacts
- `figures/fig1_doe_overview.png` — Deformation/failure-mode phase map ($H_0/D_b$ vs $\alpha$) & DoE SEA–CFE landscape
- `figures/fig2_surrogate_comparison.png` — 4-model Repeated 5-Fold CV $R^2$ & Parity plots
- `figures/fig3_shap_analysis.png` — SHAP beeswarm plots for $P_{\text{init}}$, $\text{EA}$, $\text{SEA}$, $\text{CFE}$
- `figures/fig4_failure_mode_cm.png` — Failure-mode classifier confusion matrix (90.0% Acc)
- `figures/fig5_pareto_front.png` — Naive vs. Stability-Aware NSGA-II Pareto fronts + Abaqus verification arrows
- `figures/fig6_verification_curves.png` — Abaqus force–strain curves & bar comparison vs. V11 baseline
- `figures/fig7_active_learning_gain.png` — Before vs. After Active Learning ($N=90 \to 104$) CV $R^2$ & Pareto error drop
- `figures/fig8_multimaterial_synergy.png` — 6-material × 3-geometry SEA comparison & force–strain curves
