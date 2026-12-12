# Paper #2 Manuscript Blueprint (Target: *Materials & Design* or *Structures*)

**Working Title:**  
*Uncertainty-Aware Surrogate Optimization of 3D-Printed Hollow Tapered Polymer Pins: Constitutive Softening Mechanism, Buckling-Safe Design, and Multi-Material Transferability*

**Short Title:**  
*Surrogate Optimization of Hollow Tapered Polymer Pins*

**Keywords:**  
Additive manufacturing; Hollow tapered pins; Energy absorption; Kriging surrogate modeling; Sobol sensitivity; Multi-objective optimization (NSGA-II); Strain softening; Abaqus/Standard.

---

## Elsevier Highlights (each $\le 85$ characters)
1. Headless pure-Python C3D8 FEA pipeline achieves 100% convergence across 179 runs.
2. Direct Kriging predicts hold-out $P_{\text{init}}$, EA, SEA, and CFE within 0.2–3.2% MAPE.
3. Equal-mass hollow tapering raises softening-PLA SEA by +4.8–5.8% and cuts sway 10–25×.
4. Gain persists on refined meshes (+4.8%) and re-hardening PLA (+4.4%), not EPP (~1%).
5. EPP polymers collapse onto $\text{SEA}/(\sigma_y/\rho) \approx 0.57$ across six composite grades.

---

## Publication-Ready Abstract (~245 words)

Three-dimensional (3D) printed polymer and short-fiber composite pins are increasingly used as lightweight, tunable sacrificial energy absorbers, yet their crashworthiness is governed by coupled geometric-material interactions between strain softening, progressive cross-sectional engagement, and global elastic-plastic buckling. In this study, we establish a fully reproducible, headless finite-element (FE) and uncertainty-aware surrogate optimization framework for hollow tapered pins parameterized by four continuous variables: base outer diameter ($D_b \in [10, 16]\text{ mm}$), taper ratio ($\alpha = D_t/D_b \in [0.50, 1.00]$), height ($H_0 \in [16, 40]\text{ mm}$), and relative wall thickness ($\beta = t/R_o \in [0.35, 1.00]$). Using a pure-Python conformal `C3D8` hexahedral mesher and Abaqus/Standard implicit compression to 45% nominal strain (179 verified runs; 100% convergence), we train and benchmark Kriging (GPR), XGBoost, Random Forest, and SVR surrogates alongside a non-circular kinematic failure-mode classifier (90.0% hold-out accuracy). On a strictly independent 20-point hold-out test set, Direct GPR achieves $R^2 = 0.9999$ (0.17% MAPE) for $P_{\text{init}}$, $R^2 = 0.9937$ (2.71% MAPE) for $\text{EA}$, $R^2 = 0.8334$ (2.54% MAPE) for $\text{SEA}$, and $R^2 = 0.7924$ (3.15% MAPE) for $\text{CFE}$. Unified GPR Sobol ($S_1, S_T$) and KernelSHAP analyses quantify the coupled slenderness ($H_0/D_b$) control of $\text{SEA}$ and taper ($\alpha$) control of $\text{CFE}$. Uncertainty-aware ($\mu + 2\sigma$) equal-mass NSGA-II optimization ($m \le 2.845\text{ g}$, $P_{\text{init}} \le 6.0\text{ kN}$) verified directly in Abaqus achieves 0.10–1.37% prediction errors and yields +5.5–5.8% higher $\text{SEA}$ (`17.93–17.99` vs. `17.00 kJ/kg`) with 10–25× lower lateral sway than an equal-mass solid cylinder. Matched fine-mesh (+4.84%), re-hardening PLA (+4.43%), equal-height solid control, and six-material elastic-perfectly-plastic (EPP) transferability studies reveal that hollow tapering primarily benefits strain-softening polymers, whereas EPP polymers collapse onto the material index $\text{SEA}/(\sigma_y/\rho) \approx 0.56\text{–}0.58$.

---

## Section-by-Section Manuscript Outline & Figure/Table Mapping

### Section 1: Introduction
- **1.1 Context:** Additive manufacturing of polymer/composite sacrificial pins for impact energy absorption; transition from solid cylindrical baselines (building on our prior validated `PIN-V2` study) to hollow tapered architectures.
- **1.2 Research Gaps:**
  1. Existing parametric pin studies rarely enforce strict equal-mass and peak-load ($P_{\text{init}}$) constraints simultaneously, confounding geometric efficiency with mass/stroke scaling.
  2. Naive SEA–CFE optimization often exploits global sway buckling to flatten the load curve, creating structurally unsafe designs.
  3. The constitutive mechanism determining *when* hollow tapering improves SEA (strain-softening vs. elastic-perfectly-plastic response) has not been quantitatively isolated.
- **1.3 Contributions:** (i) Verified pure-Python headless `C3D8` Abaqus/Standard pipeline; (ii) zero-leakage hold-out surrogate benchmarking + unified GPR Sobol/KernelSHAP + non-circular kinematic mode classification; (iii) equal-mass $\mu + 2\sigma$ uncertainty-aware NSGA-II with causal height/mesh/re-hardening controls; (iv) six-material transferability and material-index collapse.

### Section 2: Parametric Geometry, FEA Formulation & Verification
- **2.1 4D Parameterization & Printability:** Table of $(D_b, \alpha, H_0, \beta)$ bounds; minimum wall thickness $t_{\min} = 0.875\text{ mm} > 2 \times 0.4\text{ mm}$ nozzle perimeters; solid O-grid transition at $\beta \ge 0.92$ ($\le 0.64\%$ area jump).
- **2.2 Headless `C3D8` Mesher & Abaqus/Standard Setup:** Conformal annular & 5-block O-grid hex meshing, flat `.inp` architecture, tied rigid `R3D4` platens, $\mu = 0.20$ friction, $\varepsilon_{\text{nom}} = 0.45$, $\delta_0 = 0.002 H_0 \sin(\pi z / H_0)$, mild stabilization `1.5e-4`, quality gates (`comp >= 0.98`, `ALLAE = 0%`, `ALLSD < 5%`).
- **2.3 Constitutive Models:** Experimentally calibrated softening PLA (`PIN-V2` card, $\rho = 1.233 \times 10^{-9}\text{ t/mm}^3$, explicitly noting the `1.15e-9` effective-density alternative in `materials_corrected.inp`), re-hardening PLA (`rehard_395`), flat EPP PLA (`52 MPa`), and five literature-calibrated composite/PP cards (`PLA/CF`, `PLA/GF`, `PP`, `PP/CF`, `PP/GF` — framed transparently as an isotropic EPP transferability screening study).
- **2.4 Non-Circular Output Extraction:** Robust $P_{\text{init}}$ (first local peak in $\varepsilon \in [0.015, 0.14]$, fallback to interpolated force at $\varepsilon = 0.06$), $\text{EA}$, $\text{SEA}$, $\text{CFE}$ (explicitly noting 45% stroke cutoff), centroidal Z-slice lateral sway `max_sway_x_mm`, and non-circular failure-mode rules (`Global_Buckling`, `Progressive_Hardening`, `Axial_Barreling` with zero dependence on input $\alpha$).
- **2.5 Numerical Verification Table (`Table 1` from `results/fea_verification_suite.csv` & `results/round2_checks_summary.csv`):**
  - Pilot match to archived `PIN-V2` (`1.2%` $P_{\text{init}}$, `2.9%` EA).
  - Mesh refinement (`C3D8_base` vs `C3D8_fine`, $\ge 4$ wall layers: $\le 1.5\%$ $P_{\text{init}}$, $\le 3.0\%$ SEA); explain `C3D8I` early-strain softness (`-5% to -9%`) followed by incompatible-mode divergence at 36–52% stroke under compressive softening.
  - Imperfection amplitude (`0.001–0.005 H0`) & fixed-fixed shape (`0.5*(1-cos(2πz/H))`) invariance ($< 0.9\%$).
  - Stabilization sensitivity (`0.5e-4` to `3.0e-4`: $\pm 1.5\%$ SEA, `0.3%` sway).
  - Inner-bore closure check (`min_r_final >= 0.652 mm`, `bore_closed = false`).

### Section 3: Surrogate Modeling, Interpretability & Uncertainty-Aware Optimization
- **3.1 DoE & Hold-Out Protocol:** 90 Maximin LHS + 8 max-uncertainty Sobol infill + strictly independent 20-point hold-out LHS (`seed=999`, noting its dual role in selecting Direct vs. Physics-Informed GPR).
- **3.2 Surrogate Benchmarking (`Table 2` from `results/cv_metrics.csv` & `results/holdout_test_evaluation.csv`):** Repeated 5-Fold CV (GPR vs. SVR vs. XGBoost vs. RF) + Hold-Out $R^2$ with 2000-sample bootstrap 95% CIs and 95% PI coverage. Honest reporting that unconstrained AL infill had a neutral effect on the hold-out set and that Direct GPR outperformed `EA/m` on SEA/CFE.
- **3.3 Unified GPR Interpretability:** Saltelli/Jansen Sobol indices ($S_1, S_T$) and KernelSHAP directly on the winning GPR (`Table 3` from `results/sobol_gpr_indices.csv`). Note analytically that $P_{\text{init}} \approx \sigma_y A_{\min}$ (explaining $\alpha$ dominance), with GPR capturing triaxial end-constraint corrections.
- **3.4 Equal-Mass Uncertainty-Aware NSGA-II:** Maximize $\text{SEA}$, $\text{CFE}$ subject to $\mu_{P_{\text{init}}} + 2\sigma_{P_{\text{init}}} \le 6.0\text{ kN}$, $\mu_{\text{sway}} + 2\sigma_{\text{sway}} \le 0.12$, $H_0/D_b \le 2.15$, $m(x) \le 2.845\text{ g}$, $H_0 \in [16, 24]\text{ mm}$.

### Section 4: Results & Discussion (Mapped 1-to-1 to Figures 1–8)
- **4.1 Failure-Mode Phase Map (`Fig. 1` — `figures/fig1_doe_overview.png`):** Tapering ($\alpha < 0.80$) delays `Global_Buckling` from $H_0/D_b \approx 2.4$ to $3.0\text{–}3.6$.
- **4.2 Surrogate Accuracy & Calibration (`Fig. 2` — `figures/fig2_surrogate_comparison.png`, `Fig. 7` — `figures/fig7_active_learning_gain.png`):** Direct GPR hold-out parity with ±95% PI error bars and bootstrap CIs; honest calibration discussion (95% PI coverage = 95% on SEA/CFE, 80% on EA).
- **4.3 Non-Circular Mode Classification (`Fig. 4` — `figures/fig4_failure_mode_cm.png`):** 85.7% CV / 90.0% hold-out accuracy; report per-class recall transparently (`Global_Buckling` recall = 70.8% -> motivates using continuous sway-GPR $\mu + 2\sigma$ constraint rather than classifier alone).
- **4.4 Global Sensitivity & Interaction Physics (`Fig. 3` — `figures/fig3_shap_analysis.png`):** Quantify $S_T - S_1$ slenderness interaction on SEA (`H0`: $0.347 \to 0.531$; `Db`: $0.174 \to 0.321$) and $\alpha$ dominance on CFE ($S_1 = 0.663$).
- **4.5 Equal-Mass Pareto Optimization & Causal Attribution (`Fig. 5` — `figures/fig5_pareto_front.png`, `Fig. 6` — `figures/fig6_verification_curves.png`, `Table 4` from `results/verification_equal_mass_direct_gpr.csv`):**
  - Direct-GPR equal-mass optima achieve **0.10–1.37% verification error** (9/9 inside tight 95% CIs).
  - Causal decomposition: `V11_Base` (`17.00`) $\to$ `ctrl_solid_H2277` (`17.42`, sway jumps to `2.26 mm`) $\to$ `eqm_max_sea` (`17.99`, sway cut 25× to `0.09 mm`); `eqm_dir_max_sea` (`H0 = 20.57 mm`, `2.840 g`) achieves `17.93 kJ/kg` (+5.5% at nearly identical height & mass) with comparable CFE (`0.828` vs `0.825`).
  - Matched fine-mesh (`+4.84%`) and re-hardening PLA (`+4.43%`) confirm robustness.
- **4.6 Multi-Material Transferability & Material-Index Collapse (`Fig. 8` — `figures/fig8_multimaterial_synergy.png`):** Equal-mass comparison across 6 materials + EPP PLA control explains *why* EPP polymers collapse onto $\text{SEA}/(\sigma_y/\rho) \approx 0.56\text{–}0.58$ (~1% geometry gain) while strain-softening PLA gains +5.1–5.8%.

### Section 5: Conclusions & Limitations
- Concise bulleted synthesis of verified engineering guidelines.
- Explicit scope/limitations: quasi-static compression up to $\varepsilon = 0.45$, isotropic continuum plasticity (no FDM layer anisotropy or brittle fracture/damage), and screening-level EPP composite cards.

---

## Ready-to-Use GitHub Push Commands

When you create an empty repository (e.g., `PIN-ML-Surrogate`) on GitHub, push your clean committed repo with:

```powershell
cd C:\Users\Trust.Computer\Desktop\PIN-ML-Surrogate
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/PIN-ML-Surrogate.git
git push -u origin main
```
