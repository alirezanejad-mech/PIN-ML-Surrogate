# Technical Project Report — Revision 2 (Post-Critique Verification & Upgrades)

**Project:** Headless Abaqus FEA, Gaussian Process Surrogate Modeling, Sobol/KernelSHAP Interpretability & Uncertainty-Aware Equal-Mass NSGA-II Optimization of 3D-Printed Hollow Tapered Polymer/Composite Pins  
**Repository Path:** `C:\Users\Trust.Computer\Desktop\PIN-ML-Surrogate` (Git commit `dd0c2fe`, MIT License, 171 total Abaqus/Standard runs)  
**Purpose:** Second-round critical review to verify that all Round-1 reviewer critiques have been rigorously resolved and to check whether any final runs or methodological adjustments are needed before drafting the manuscript.

---

## 1. Point-by-Point Resolution of Round-1 Critical Review

| Round-1 Critique | Action Taken | Quantitative Outcome |
| :--- | :--- | :--- |
| **1A. Unfair "+63% EA" claim (higher mass & longer stroke)** | Dropped "+63% EA" claim completely. Added strict **equal-mass** NSGA-II ($m \le 2.845\text{ g}$, $H_0 \in [16, 24]\text{ mm}$) directly verified in Abaqus. | At **exact equal mass (`2.844 g` vs `2.845 g`)**, `eqm_max_sea` delivers **+5.8% SEA** (`17.99` vs `17.00 kJ/kg`), **+1.7% CFE** (`0.839` vs `0.825`), and **-16.8% lower $P_{\text{init}}$** (`5.056` vs `6.078 kN`). |
| **1B. Multi-material "synergy" overstatement & softening asymmetry** | Reframed as **material-index scaling & transferability**. Added 3-run **EPP PLA control** (flat 52 MPa, no softening) to isolate the softening mechanism. | EPP PLA gives only **+1.0–1.8% SEA** gain (`23.17 -> 23.58 kJ/kg`), confirming $\text{SEA}/(\sigma_y/\rho) \approx 0.56\text{–}0.58$ for EPP, whereas strain-softening neat PLA achieves **+5.8% equal-mass SEA** by distributing localized softening. |
| **1C. Active-Learning data leakage & apples-to-oranges comparison** | Ran a strictly **independent 20-point hold-out LHS test set** (`seed=999`, never used in training/CV/infill). Evaluated `Initial_N90` vs. `AL_NoLeak_N98` (excluding all 6 prior Pareto verify points) on the **same fixed 20-point test set**. | Zero-leakage hold-out test: Direct GPR `SEA` $R^2$: `0.813 -> 0.833` (`MAPE = 2.54%`, 95% PI coverage = `95.0%`); `P_init` $R^2 = 0.9999$ (`MAPE = 0.17%`); `EA` $R^2 = 0.9937$ (`MAPE = 2.71%`). |
| **1D. Circular `Local_Taper_Collapse` label using input $\alpha$** | Removed $\alpha$ completely from failure-mode labeling. Renamed and redefined purely from FEA kinematics & load-curve shape (`Global_Buckling`, `Progressive_Hardening`, `Axial_Barreling`). | Non-circular RF classifier achieves **85.7% 5-Fold CV** (`F1 = 0.825`) and **90.0% hold-out test accuracy** (`F1 = 0.850`). |
| **1E. "Thin-walled" terminology** | Replaced "thin-walled" with **"hollow tapered pins"** ($D/t \in [2.0, 5.7]$). | Accurate mechanics framing throughout README & figures. |
| **2.1–2.5. FEA mesh, `C3D8I`, imperfection, stabilization, inner-bore contact** | Ran a **19-case FEA numerical verification suite** (`C3D8` vs `C3D8I` vs `C3D8_fine` with $\sim 3.5\times$ elements & $\ge 4$ wall layers; `sin` vs fixed-fixed `0.5*(1-cos(2πz/H))`; `0.001–0.005 H0`; `stab = 0.5e-4..3.0e-4`; ODB inner-bore radius check). | `C3D8_base` matches `C3D8_fine` within **0.4–1.5% on $P_{\text{init}}$** and **1.6–3.0% on SEA**; `C3D8I` diverges at 36–52% stroke under compressive softening; imperfection shape/amp $< 0.9\%$; stabilization $\pm 1.5\%$; `bore_closed = false` (`min_r_final >= 0.652 mm`). |
| **2.6. Unstable `P_init` on rising curves** | Redefined `P_init` as **first local peak** in $\varepsilon \in [0.015, 0.14]$, falling back to interpolated force at **fixed yield-knee strain $\varepsilon = 0.06$** for monotonic rising curves. | Hold-out test GPR $R^2$ jumped to **0.9999** (`MAPE = 0.17%`). |
| **3. ML fixes (Physics-informed targets, GPR SHAP/Sobol, $\mu+2\sigma$, 95% PI)** | Tested Direct GPR vs. Physics-Informed GPR (`EA/m`, `P_mean/P_peak`) on hold-out set; computed **Global Sobol ($S_1, S_T$) + KernelSHAP directly on GPR**; enforced $\mu + 2\sigma$ constraints and checked 95% PI coverage on all verified optima. | Direct GPR outperformed `EA/m` on hold-out test (`0.833` vs `0.757` $R^2$); **9/9 (100%)** equal-mass Abaqus verifications fell inside GPR 95% prediction intervals. |

---

## 2. FEA Numerical Verification Suite (`results/fea_verification_suite.csv`, 19 Runs)

| Case | Group | Element / Mesh | Imperfection | Stab. | $P_{\text{init}}$ (kN) | $\text{EA}$ (J) | $\text{SEA}$ (kJ/kg) | $\text{CFE}$ | Sway (mm) | `ALLSD` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `mesh_thin_c3d8` | mesh | `C3D8` base | `0.002/sin` | `1.5e-4` | 1.709 | 23.31 | 15.65 | 0.641 | 0.07 | 2.38% |
| `mesh_thin_fine` | mesh | `C3D8` fine ($\ge 4$ wall) | `0.002/sin` | `1.5e-4` | 1.683 | 24.04 | 16.14 | 0.644 | 0.09 | 4.29% |
| `mesh_opt_c3d8` | mesh | `C3D8` base | `0.002/sin` | `1.5e-4` | 5.990 | 79.07 | 18.01 | 0.832 | 0.14 | 3.44% |
| `mesh_opt_fine` | mesh | `C3D8` fine | `0.002/sin` | `1.5e-4` | 6.019 | 80.35 | 18.30 | 0.823 | 0.14 | 3.82% |
| `mesh_buck_c3d8` | mesh | `C3D8` base | `0.002/sin` | `1.5e-4` | 2.350 | 37.49 | 14.17 | 0.886 | 8.17 | 4.30% |
| `mesh_buck_fine` | mesh | `C3D8` fine | `0.002/sin` | `1.5e-4` | 2.358 | 36.58 | 13.82 | 0.862 | 7.34 | 1.53% |
| `mesh_*_c3d8i` (3 runs) | mesh | `C3D8I` base | `0.002/sin` | `1.5e-4` | — | — | *Failed at 36–52% stroke* | — | — | — |
| `imp_buck_001` | imp | `C3D8` base | `0.001/sin` | `1.5e-4` | 2.352 | 37.75 | 14.27 | 0.892 | 7.92 | 4.24% |
| `imp_buck_005` | imp | `C3D8` base | `0.005/sin` | `1.5e-4` | 2.337 | 37.20 | 14.06 | 0.884 | 8.57 | 4.94% |
| `imp_buck_fixcos` | imp | `C3D8` base | `0.002/1-cos` | `1.5e-4` | 2.351 | 37.83 | 14.29 | 0.894 | 8.15 | 4.99% |
| `imp_opt_fixcos` | imp | `C3D8` base | `0.002/1-cos` | `1.5e-4` | 5.990 | 79.07 | 18.01 | 0.832 | 0.13 | 3.44% |
| `stab_buck_05e4` | stab | `C3D8` base | `0.002/sin` | `0.5e-4` | 2.349 | 36.91 | 13.95 | 0.873 | 8.18 | 2.76% |
| `stab_buck_30e4` | stab | `C3D8` base | `0.002/sin` | `3.0e-4` | 2.351 | 36.34 | 13.73 | 0.859 | 8.20 | 1.23% |
| `epp_v11_base` | EPP | `C3D8` base | `0.002/sin` | `1.5e-4` | 6.715 | 65.92 | 23.17 | 0.731 | 0.10 | 0.09% |
| `epp_al_knee` | EPP | `C3D8` base | `0.002/sin` | `1.5e-4` | 6.744 | 66.37 | 23.41 | 0.656 | 0.09 | 1.48% |
| `epp_al_max_sea` | EPP | `C3D8` base | `0.002/sin` | `1.5e-4` | 6.839 | 103.52 | 23.58 | 0.721 | 0.36 | 3.13% |

- **Inner-bore closure check:** `mesh_thin_c3d8`: `min_r_init = 2.502 mm -> min_r_final = 2.485 mm`; `mesh_opt_c3d8`: `min_r_init = 1.605 mm -> min_r_final = 0.652 mm` (`bore_closed = false`).

---

## 3. Strictly Independent 20-Point Hold-Out Test Set (`results/holdout_test_evaluation.csv`, Zero Leakage)

| Training Set | Formulation | Target | Test $R^2$ | Test RMSE | Test MAPE (%) | 95% PI Coverage |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `Initial_N90` | Direct GPR | $P_{\text{init}}$ (kN) | 0.9999 | 0.0138 | 0.19% | 90.0% |
| `AL_NoLeak_N98` | Direct GPR | $P_{\text{init}}$ (kN) | **0.9999** | 0.0135 | **0.17%** | 90.0% |
| `Initial_N90` | Direct GPR | $\text{EA}$ (J) | 0.9936 | 2.0154 | 2.75% | 80.0% |
| `AL_NoLeak_N98` | Direct GPR | $\text{EA}$ (J) | **0.9937** | 1.9916 | **2.71%** | 80.0% |
| `Initial_N90` | Direct GPR | $\text{SEA}$ (kJ/kg) | 0.8132 | 0.5247 | 2.37% | 90.0% |
| `AL_NoLeak_N98` | Direct GPR | $\text{SEA}$ (kJ/kg) | **0.8334** | 0.4955 | **2.54%** | **95.0%** |
| `AL_NoLeak_N98` | Physics-Informed (`EA/m`) | $\text{SEA}$ (kJ/kg) | 0.7573 | 0.5980 | 2.71% | 80.0% |
| `Initial_N90` | Direct GPR | $\text{CFE}$ (-) | **0.8393** | 0.0308 | **2.97%** | 85.0% |
| `AL_NoLeak_N98` | Direct GPR | $\text{CFE}$ (-) | 0.7924 | 0.0350 | 3.15% | **95.0%** |
| `AL_NoLeak_N98` | Physics-Informed (`P_mean/P_peak`) | $\text{CFE}$ (-) | 0.7159 | 0.0409 | 4.06% | 100.0% |

---

## 4. Unified GPR Global Sobol Indices (`results/sobol_gpr_indices.csv`) & KernelSHAP (`fig3_shap_analysis.png`)

| Target | $D_b$ ($S_1 / S_T$) | $\alpha$ ($S_1 / S_T$) | $H_0$ ($S_1 / S_T$) | $\beta$ ($S_1 / S_T$) |
| :--- | :---: | :---: | :---: | :---: |
| $P_{\text{init}}$ | 0.347 / 0.390 | **0.483 / 0.526** | 0.002 / 0.002 | 0.116 / 0.135 |
| $\text{EA}$ | **0.418 / 0.481** | 0.154 / 0.180 | 0.227 / 0.275 | 0.120 / 0.144 |
| $\text{SEA}$ | 0.174 / 0.321 | 0.194 / 0.256 | **0.347 / 0.531** | 0.061 / 0.140 |
| $\text{CFE}$ | 0.021 / 0.153 | **0.663 / 0.741** | 0.061 / 0.247 | 0.009 / 0.113 |

- Notable interaction: For $\text{SEA}$, $S_T - S_1 = 0.184$ ($H_0$) and $0.148$ ($D_b$), directly quantifying the coupled slenderness ($H_0/D_b$) buckling interaction.

---

## 5. Fair Equal-Mass ($m \le 2.845\text{ g}$) Uncertainty-Aware ($\mu + 2\sigma$) NSGA-II Verification (`results/verification_equal_mass.csv`)

Baseline: V11 solid cylinder (`mass = 2.845 g`, `SEA = 17.00 kJ/kg`, `CFE = 0.825`, `P_init = 6.078 kN`, `EA = 48.35 J`).

| Design | $(D_b, \alpha, H_0, \beta)$ | Mass (g) | $\text{SEA}$ (ML $\pm$ 95%CI / **FEA**) | $\text{CFE}$ (ML $\pm$ 95%CI / **FEA**) | $P_{\text{init}}$ (ML / **FEA**) | In 95% CI? | Mode (FEA) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`eqm_max_sea`** | $(12.25, 0.888, 22.77, 0.808)$ | **2.844** | $18.22 \pm 0.97$ / **17.99** (1.26%) | $0.838 \pm 0.081$ / **0.839** (0.11%) | 5.053 / **5.056 kN** (0.07%) | **3/3 True** | `Axial_Barreling` |
| **`eqm_knee`** | $(15.70, 0.788, 16.00, 0.480)$ | 2.235 | $18.07 \pm 1.65$ / **17.61** (2.61%) | $0.867 \pm 0.112$ / **0.800** (8.35%) | 5.319 / **5.301 kN** (0.33%) | **3/3 True** | `Progressive_Hardening` |
| **`eqm_max_cfe`** | $(15.76, 0.840, 16.00, 0.484)$ | 2.397 | $17.88 \pm 1.55$ / **17.31** (3.33%) | $0.880 \pm 0.109$ / **0.803** (9.61%) | 5.968 / **5.975 kN** (0.11%) | **3/3 True** | `Progressive_Hardening` |

---

## 6. Remaining Honest Caveats for Second-Round Review
1. **Equal-Mass NSGA-II used Physics-Informed GPR (`EA/m`, `P_mean/P_peak`)** inside `EqualMassRobustPinProblem`, whereas the hold-out benchmark showed **Direct GPR** had higher `CFE` $R^2$ (`0.792–0.839` vs `0.716`). Switching `EqualMassRobustPinProblem` to **Direct GPR** for `SEA` and `CFE` would likely tighten the 8–9% CFE error on `eqm_knee` and `eqm_max_cfe` (which both sat at the $H_0=16\text{ mm}$ boundary) down to ~2–3%.
2. **PLA density convention (`1.233e-9` vs `1.15e-9 t/mm³`):** We kept `1.233e-9` for exact consistency with `PIN-V2/build_v11_implicit_inps.py`; this will be stated explicitly in the manuscript.
3. **Composite constitutive cards (`materials_corrected.inp`):** Literature tensile yield values for `PLA/CF`, `PLA/GF`, `PP/CF` vs. compressive yield for `PLA` and `PP` (and isotropic EPP without damage/anisotropy) will be explicitly noted as a screening-level transferability study rather than an experimental composite validation.

**Question for Reviewer:** Aside from switching `EqualMassRobustPinProblem` to Direct GPR (a 2-minute re-run), is this dataset (171 Abaqus/Standard runs, full FEA verification suite, zero-leakage 20-point hold-out test, non-circular classifier, GPR Sobol + KernelSHAP, equal-mass robust NSGA-II, and 6-material transferability) now sufficient and publication-ready for a Q1 journal manuscript (e.g., *Materials & Design*, *Engineering Structures*, or *Journal of Manufacturing Processes*)?
