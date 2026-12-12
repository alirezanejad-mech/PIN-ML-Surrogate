# Headless Abaqus FEA, Kriging Surrogate Modeling & Uncertainty-Aware Optimization of 3D-Printed Hollow Tapered Polymer/Composite Pins

An end-to-end **headless Abaqus/Standard + Gaussian Process (Kriging) Surrogate Modeling + Sobol/KernelSHAP Interpretability + Uncertainty-Aware Equal-Mass NSGA-II** framework for crashworthiness design of 3D-printed hollow tapered polymer and short-fiber composite pins (**179 total Abaqus/Standard FEA runs**, 100% convergence on all `C3D8` models).

> **Key Scientific Findings**
> - **Mechanism of Hollow-Taper Gain (Causal Attribution + Constitutive Controls):** At **exact equal mass (`2.844 g` vs `2.845 g`)**, hollow tapering increases neat-PLA $\text{SEA}$ by **+5.5–5.8%** (`17.93–17.99` vs `17.00 kJ/kg`) with comparable $\text{CFE}$ and **10–25× lower lateral sway** (`0.05–0.09 mm` vs `0.69–2.26 mm`). An equal-mass solid cylinder control at $H_0 = 22.77\text{ mm}$ yields `17.42 kJ/kg` (and `2.26 mm` sway), proving that hollow tapering adds **+3.3% SEA** beyond aspect-ratio effects while suppressing buckling sway. The gain survives **matched fine-mesh refinement (+4.84%: `18.28` vs `17.43 kJ/kg`)** and **re-hardening PLA (+4.43%: `19.18` vs `18.37 kJ/kg`)**, whereas elastic-perfectly-plastic (EPP) materials collapse onto the material index $\text{SEA}/(\sigma_y/\rho) \approx 0.56\text{–}0.58$ with only ~1–2% geometric gain—establishing that hollow tapering is specifically effective for **strain-softening polymers**.
> - **Verified FEA Numerics:** Formal mesh refinement (`~3.5×` elements, $\ge 4$ wall layers: $\le 3.0\%$ in SEA, $\le 1.5\%$ in $P_{\text{init}}$), imperfection amplitude (`0.001–0.005 H0`) & fixed-fixed shape (`0.5*(1-cos(2πz/H))`) invariance ($< 0.9\%$), stabilization sensitivity ($\pm 1.5\%$), and inner-bore closure verification (`bore_closed = false`).
> - **Zero-Leakage Hold-Out Validation (`N_test = 20`):** Direct GPR achieves $R^2 = 0.9999$ (`0.17%` MAPE; note $P_{\text{init}} \approx \sigma_y A_{\min}$ with ML capturing end-constraint corrections), $\text{EA}$ $R^2 = 0.9937$ (`2.71%` MAPE), $\text{SEA}$ $R^2 = 0.8334$ (`95% CI [0.48, 0.90]`, `2.54%` MAPE), and $\text{CFE}$ $R^2 = 0.7924$ (`95% CI [0.48, 0.93]`, `3.15%` MAPE). Unconstrained AL infill (`N=90 -> 98`) produced a neutral effect on the hold-out set (+0.02 SEA $R^2$, -0.04 CFE $R^2$).
> - **Direct-GPR Equal-Mass Uncertainty-Aware NSGA-II ($\mu + 2\sigma$ constraints):** All 3 Abaqus-verified equal-mass optima achieve **0.10–1.37% prediction error** across SEA, CFE, and $P_{\text{init}}$, with **9/9 (100%)** inside tight GPR 95% prediction intervals (`CFE ±0.05–0.06`).

---

## 1. Parametric Design Space & FEA Verification

All specimens are compressed between rigid `R3D4` platens ($\mu = 0.20$) to a constant nominal compressive strain $\varepsilon_{\text{nom}} = 0.45$ using the experimentally calibrated softening PLA card from `PIN-V2` ($E = 1150\text{ MPa}$, $\nu = 0.30$, $\rho = 1.233 \times 10^{-9}\text{ t/mm}^3$).

| Parameter | Symbol | Range | Physical Meaning |
| :--- | :---: | :---: | :--- |
| Base outer diameter | $D_b$ | $[10.0,\ 16.0]\text{ mm}$ | Base cross-section & load capacity |
| Taper ratio | $\alpha = D_t / D_b$ | $[0.50,\ 1.00]$ | Frustum taper ($0.50$: sharp frustum; $1.00$: cylinder) |
| Initial height | $H_0$ | $[16.0,\ 40.0]\text{ mm}$ | Slenderness & buckling transition control |
| Relative wall thickness | $\beta = t(z)/R_o(z)$ | $[0.35,\ 1.00]$ | Hollow wall fraction ($\beta \ge 0.92 \to$ solid O-grid) |

### Key FEA Controls (`results/fea_verification_suite.csv` & `results/round2_checks_summary.csv`)
- **Matched Fine Mesh:** `fine_v11_base` (`17.43 kJ/kg`, `sway = 0.96 mm`) vs. `fine_eqm_max_sea` (`18.28 kJ/kg`, `sway = 0.09 mm`) $\to$ **+4.84% SEA gain persists on the refined mesh**.
- **Re-Hardening PLA (`rehard_395`):** `rehard_v11_base` (`18.37 kJ/kg`, `CFE = 0.797`) vs. `rehard_eqm_max_sea` (`19.18 kJ/kg`, `CFE = 0.797`) $\to$ **+4.43% SEA gain persists under re-hardening**.
- **Causal Height Control:** Equal-mass solid cylinder at $H_0 = 22.77\text{ mm}$ (`ctrl_solid_H2277`) gives `17.42 kJ/kg` with `2.26 mm` sway, vs. `17.99 kJ/kg` and `0.09 mm` sway for the hollow tapered design.

---

## 2. Hold-Out Surrogate Validation, Non-Circular Classifier & GPR Interpretability

- **Non-Circular Failure-Mode Classifier (RF, zero $\alpha$ leakage):** 5-Fold CV Accuracy = **85.7%** (Macro-F1 = **0.825**; per-class recall: `Axial_Barreling` 80.0%, `Global_Buckling` 70.8%, `Progressive_Hardening` 93.2%); Hold-Out Accuracy = **90.0%** (`F1 = 0.850`).
- **Unified GPR Interpretability:** Both Global Sobol indices ($S_1, S_T$) and KernelSHAP are computed directly on the winning GPR surrogate.

![DoE Overview](figures/fig1_doe_overview.png)
![Surrogate Comparison & Hold-Out Parity](figures/fig2_surrogate_comparison.png)
![GPR KernelSHAP & Sobol Sensitivity](figures/fig3_shap_analysis.png)
![Non-Circular Failure-Mode Classifier](figures/fig4_failure_mode_cm.png)
![Hold-Out Comparison](figures/fig7_active_learning_gain.png)

---

## 3. Direct-GPR Equal-Mass ($m \le 2.845\text{ g}$) Uncertainty-Aware NSGA-II Verification

| Design | $(D_b, \alpha, H_0, \beta)$ | Mass (g) | $\text{SEA}$ (ML $\pm$ 95%CI / **FEA**) | $\text{CFE}$ (ML $\pm$ 95%CI / **FEA**) | $P_{\text{init}}$ (ML / **FEA**) | Sway (mm) | Mode (FEA) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`eqm_dir_max_sea`** | $(12.63, 0.889, 20.57, 0.952)$ | **2.840** | $18.04 \pm 0.98$ / **17.93** (**0.61%**) | $0.822 \pm 0.055$ / **0.828** (**0.72%**) | 5.622 / **5.644 kN** (**0.39%**) | 0.05 | `Axial_Barreling` |
| **`eqm_dir_knee`** | $(12.93, 0.919, 17.82, 0.801)$ | **2.550** | $17.73 \pm 0.98$ / **17.80** (**0.41%**) | $0.838 \pm 0.050$ / **0.827** (**1.37%**) | 5.983 / **5.989 kN** (**0.10%**) | 0.05 | `Axial_Barreling` |
| **`eqm_dir_max_cfe`** | $(15.19, 0.931, 16.06, 0.437)$ | **2.284** | $17.00 \pm 1.18$ / **17.20** (**1.14%**) | $0.860 \pm 0.060$ / **0.865** (**0.69%**) | 5.976 / **5.969 kN** (**0.13%**) | 0.02 | `Axial_Barreling` |

![Equal-Mass Pareto Front](figures/fig5_pareto_front.png)
![Equal-Mass Verification Curves](figures/fig6_verification_curves.png)

---

## 4. Equal-Mass Multi-Material Transferability & Material-Index Collapse

Across 6 polymer/composite grades (`materials_corrected.inp`, isotropic EPP for the 5 composite/PP cards), $\text{SEA}/(\sigma_y/\rho)$ collapses cleanly to $\approx 0.56\text{–}0.58$ for EPP materials (~1% equal-mass geometric gain), whereas strain-softening neat PLA sits lower (~0.40 $\to$ 0.425) where hollow tapering provides its largest +5.1–5.8% equal-mass gain.

![Equal-Mass Multi-Material Collapse](figures/fig8_multimaterial_synergy.png)

---

## 5. Reproduction

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

.\.venv\Scripts\python src/run_pilot.py
.\.venv\Scripts\python src/run_doe.py 4 2
.\.venv\Scripts\python src/active_learning_infill.py
.\.venv\Scripts\python src/run_holdout_test.py
.\.venv\Scripts\python src/run_fea_verification_suite.py
.\.venv\Scripts\python src/train_surrogates.py
.\.venv\Scripts\python src/upgrade_ml_and_pareto.py
.\.venv\Scripts\python src/run_multimaterial.py
.\.venv\Scripts\python src/run_round2_fixes.py
.\.venv\Scripts\python src/regenerate_all_figures.py
```
