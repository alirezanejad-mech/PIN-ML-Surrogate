# Parametric FEA, Surrogate Modeling & Uncertainty-Aware Optimization of 3D-Printed Hollow Tapered Polymer/Composite Pins

An end-to-end **headless Abaqus/Standard + Gaussian Process (Kriging) Surrogate Modeling + Sobol/KernelSHAP Interpretability + Uncertainty-Aware NSGA-II Multi-Objective Optimization** framework for crashworthiness design of 3D-printed hollow tapered polymer and short-fiber composite pins (**171 total Abaqus/Standard FEA runs**, 100% convergence on all `C3D8` models).

> **Key Highlights**
> - **Pure-Python Headless `C3D8` Mesher & Solver Pipeline:** Generates conformal hexahedral annular ($\beta < 0.92$) and 5-block O-grid ($\beta \ge 0.92$) meshes in NumPy and writes flat Abaqus/Standard `.inp` decks (bypassing Windows `abaqus cae noGUI` crashes).
> - **Verified FEA Numerics:** Formal mesh refinement (`~3.5×` elements, $\ge 4$ radial layers through wall: $\le 3.0\%$ difference in SEA, $\le 1.5\%$ in $P_{\text{init}}$), imperfection amplitude (`0.001–0.005 H0`) & fixed-fixed shape (`1-cos(2πz/H)`) invariance ($< 0.9\%$), stabilization sensitivity ($< 1.5\%$), and quantitative inner-bore closure checks (`bore_closed = false`).
> - **Zero-Leakage Independent Hold-Out Evaluation (`N_test = 20`):** Direct GPR achieves **$R^2 = 0.9999$ (`0.17%` MAPE)** on $P_{\text{init}}$, **$R^2 = 0.9937$ (`2.71%` MAPE)** on $\text{EA}$, **$R^2 = 0.8334$ (`2.54%` MAPE, 95% PI coverage)** on $\text{SEA}$, and **$R^2 = 0.7924\text{–}0.8393$ (`2.97–3.15%` MAPE, 95% PI coverage)** on $\text{CFE}$.
> - **Non-Circular Failure-Mode Classification:** Classifies `Axial_Barreling`, `Progressive_Hardening`, and `Global_Buckling` purely from FEA kinematics & load-curve signatures (zero input-parameter leakage) with **85.7% 5-Fold CV** and **90.0% hold-out test accuracy**.
> - **Unified GPR Interpretability:** Both **Global Sobol indices ($S_1, S_T$)** and **KernelSHAP** are computed directly on the winning GPR surrogate.
> - **Fair Equal-Mass Uncertainty-Aware NSGA-II ($m \le 2.845\text{ g}$, $\mu + 2\sigma$ constraints):** At **identical mass (`2.844 g` vs `2.845 g`)**, the verified hollow tapered optimum (`eqm_max_sea`) delivers **+5.8% higher SEA (`17.99` vs `17.00 kJ/kg`)**, **+1.7% higher CFE (`0.839` vs `0.825`)**, and **-16.8% lower initial peak load (`5.06` vs `6.08 kN`)** in stable `Axial_Barreling`, with **9/9 (100%)** verified metrics inside the GPR 95% prediction interval.

---

## 1. Parametric Design Space & FEA Verification

All specimens are compressed between rigid `R3D4` platens ($\mu = 0.20$) to a constant nominal compressive strain $\varepsilon_{\text{nom}} = 0.45$ using the experimentally calibrated softening PLA card from `PIN-V2` ($E = 1150\text{ MPa}$, $\nu = 0.30$, $\rho = 1.233 \times 10^{-9}\text{ t/mm}^3$).

| Parameter | Symbol | Range | Physical Meaning |
| :--- | :---: | :---: | :--- |
| Base outer diameter | $D_b$ | $[10.0,\ 16.0]\text{ mm}$ | Base cross-section & load capacity |
| Taper ratio | $\alpha = D_t / D_b$ | $[0.50,\ 1.00]$ | Frustum taper ($0.50$: sharp frustum; $1.00$: cylinder) |
| Initial height | $H_0$ | $[16.0,\ 40.0]\text{ mm}$ | Slenderness & buckling transition control |
| Relative wall thickness | $\beta = t(z)/R_o(z)$ | $[0.35,\ 1.00]$ | Hollow wall fraction ($\beta \ge 0.92 \to$ solid O-grid) |

### FEA Mesh, Imperfection, Stabilization & Bore-Closure Verification (`results/fea_verification_suite.csv`)
- **Mesh Convergence (`C3D8_base` vs. `C3D8_fine`, $\sim 3.5\times$ elements, $\ge 4$ elements through wall):**
  - Thin hollow (`pilot_hollow_thin`): $\Delta P_{\text{init}} = 1.5\%$, $\Delta \text{SEA} = 3.0\%$, $\Delta \text{CFE} = 0.4\%$.
  - Hollow optimum (`al_max_sea`): $\Delta P_{\text{init}} = 0.5\%$, $\Delta \text{SEA} = 1.6\%$, $\Delta \text{CFE} = 1.0\%$.
  - Buckling case (`pilot_slender_buck`): $\Delta P_{\text{init}} = 0.4\%$, $\Delta \text{SEA} = 2.5\%$, $\Delta \text{CFE} = 2.8\%$.
  - *(Note: `C3D8I` diverged at 36–52% stroke due to incompatible-mode instability under large compressive plastic softening, confirming `C3D8` as the appropriate formulation).*
- **Imperfection (`0.001–0.005 H0`, `sin` vs. fixed-fixed `0.5*(1-cos(2πz/H))`):** $< 0.9\%$ variation in SEA and $< 0.6\%$ in $P_{\text{init}}$.
- **Stabilization (`0.5e-4` to `3.0e-4`):** $\pm 1.5\%$ in SEA, $0.09\%$ in $P_{\text{init}}$, $0.3\%$ in lateral sway.
- **Inner-Bore Closure Check:** Minimum deformed inner radius remains $\ge 0.652\text{ mm}$ (`bore_closed = false`), confirming no internal self-contact at $\varepsilon = 0.45$.

---

## 2. Independent Hold-Out Test Evaluation (Zero Leakage, $N_{\text{test}} = 20$)

Evaluated on a strictly unseen 20-point LHS test set (`seed=999`, never used in training, CV, or infill):

| Training Set | Formulation | Target | Hold-Out $R^2$ | Hold-Out RMSE | Hold-Out MAPE | 95% PI Coverage |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| `AL_NoLeak_N98` | **Direct GPR** | $P_{\text{init}}$ (kN) | **0.9999** | 0.0135 | **0.17%** | 90.0% |
| `AL_NoLeak_N98` | **Direct GPR** | $\text{EA}$ (J) | **0.9937** | 1.9916 | **2.71%** | 80.0% |
| `AL_NoLeak_N98` | **Direct GPR** | $\text{SEA}$ (kJ/kg) | **0.8334** | 0.4955 | **2.54%** | **95.0%** |
| `AL_NoLeak_N98` | Physics-Informed (`EA/m`) | $\text{SEA}$ (kJ/kg) | 0.7573 | 0.5980 | 2.71% | 80.0% |
| `Initial_N90` | **Direct GPR** | $\text{CFE}$ (-) | **0.8393** | 0.0308 | **2.97%** | 85.0% |
| `AL_NoLeak_N98` | **Direct GPR** | $\text{CFE}$ (-) | 0.7924 | 0.0350 | 3.15% | **95.0%** |

![DoE Overview](figures/fig1_doe_overview.png)
![Surrogate Comparison](figures/fig2_surrogate_comparison.png)
![GPR KernelSHAP and Sobol Sensitivity](figures/fig3_shap_analysis.png)
![Non-Circular Failure Mode Classifier](figures/fig4_failure_mode_cm.png)
![Hold-Out Active Learning Comparison](figures/fig7_active_learning_gain.png)

---

## 3. Fair Equal-Mass Uncertainty-Aware NSGA-II & Direct Abaqus Verification

NSGA-II maximized $\text{SEA}$ and $\text{CFE}$ subject to robust 95% upper-confidence constraints ($\mu_{P_{\text{init}}} + 2\sigma_{P_{\text{init}}} \le 6.0\text{ kN}$, $\mu_{\text{sway}} + 2\sigma_{\text{sway}} \le 0.12$, $H_0/D_b \le 2.15$) and a strict **equal-mass envelope** ($m \le 2.845\text{ g}$, matching the V11 solid cylinder baseline `2.845 g`, `SEA = 17.00 kJ/kg`, `CFE = 0.825`, `P_init = 6.08 kN`):

| Equal-Mass Design | $(D_b, \alpha, H_0, \beta)$ | Mass (g) | $\text{SEA}$ (ML $\pm$ 95%CI / **FEA**) | $\text{CFE}$ (ML $\pm$ 95%CI / **FEA**) | $P_{\text{init}}$ (ML / **FEA**) | All in 95% CI? | Mode (FEA) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`eqm_max_sea`** | $(12.25, 0.888, 22.77, 0.808)$ | **2.844** | $18.22 \pm 0.97$ / **17.99** (1.26%) | $0.838 \pm 0.081$ / **0.839** (0.11%) | 5.053 / **5.056 kN** (0.07%) | **Yes (3/3)** | `Axial_Barreling` |
| **`eqm_knee`** | $(15.70, 0.788, 16.00, 0.480)$ | 2.235 | $18.07 \pm 1.65$ / **17.61** (2.61%) | $0.867 \pm 0.112$ / **0.800** (8.35%) | 5.319 / **5.301 kN** (0.33%) | **Yes (3/3)** | `Progressive_Hardening` |
| **`eqm_max_cfe`** | $(15.76, 0.840, 16.00, 0.484)$ | 2.397 | $17.88 \pm 1.55$ / **17.31** (3.33%) | $0.880 \pm 0.109$ / **0.803** (9.61%) | 5.968 / **5.975 kN** (0.11%) | **Yes (3/3)** | `Progressive_Hardening` |

![Pareto Front](figures/fig5_pareto_front.png)
![Verification Curves](figures/fig6_verification_curves.png)

---

## 4. Multi-Material Transferability Study (6 Polymer/Composite Grades)

Evaluating `V11_Base`, `Opt_Knee`, and `Opt_Max_SEA` across all 6 polymer/composite grades from `materials_corrected.inp` (18 Abaqus/Standard jobs, 100% `Axial_Barreling`) plus an elastic-perfectly-plastic PLA control (`epp_v11_base`: `23.17 kJ/kg` vs. `epp_al_max_sea`: `23.58 kJ/kg`, +1.8%) shows that:
- For **elastic-perfectly-plastic (EPP)** materials, $\text{SEA}$ scales closely with the material index $\sigma_y / \rho$ ($\text{SEA} / (\sigma_y/\rho) \approx 0.56\text{–}0.58$), and hollow tapering transfers stably with a modest ~1–2% SEA gain.
- For **strain-softening neat PLA**, hollow tapering provides a larger **+5.8% equal-mass SEA gain** (`17.99` vs `17.00 kJ/kg`) by distributing localized softening while cutting initial peak force by **-16.8%**.
- Across all 6 grades, **`PLA/Carbon`** reaches `31.6 kJ/kg`, and **`PP/Glass`** reaches `25.1 kJ/kg` near the $6.0\text{ kN}$ load limit.

![Multi-Material Study](figures/fig8_multimaterial_synergy.png)

---

## 5. Reproduction

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 1. Pilot + FEA numerical verification suite (mesh, imperfection, stabilization, EPP)
.\.venv\Scripts\python src/run_pilot.py
.\.venv\Scripts\python src/run_fea_verification_suite.py

# 2. 90-sample LHS DoE + 8 AL infill + 20-point independent hold-out test set
.\.venv\Scripts\python src/run_doe.py 4 2
.\.venv\Scripts\python src/active_learning_infill.py
.\.venv\Scripts\python src/run_holdout_test.py

# 3. Surrogate benchmarking, GPR Sobol/KernelSHAP, and equal-mass robust NSGA-II
.\.venv\Scripts\python src/train_surrogates.py
.\.venv\Scripts\python src/upgrade_ml_and_pareto.py

# 4. Multi-material transferability study (6 materials x 3 geometries)
.\.venv\Scripts\python src/run_multimaterial.py
```
