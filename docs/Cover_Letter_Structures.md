# Cover Letter — Submission to *Structures* (Elsevier)

**Date:** [Insert Submission Date]  
**To:** The Editor-in-Chief, *Structures*  
**Subject:** Submission of Original Research Manuscript — *"Constitutive Softening Mechanics, Buckling Stability, and Surrogate-Assisted Design of 3D-Printed Hollow Tapered Polymer Pins"*

Dear Editor-in-Chief,

Please find enclosed our original research manuscript entitled **"Constitutive Softening Mechanics, Buckling Stability, and Surrogate-Assisted Design of 3D-Printed Hollow Tapered Polymer Pins"** by **Ali Rezanejad** and **Ehsan Pedram**, submitted for consideration as a full-length research article in *Structures*.

### Why This Manuscript Fits *Structures*

Recent articles in *Structures* have demonstrated the power of combining finite-element analysis with Gaussian Process Regression (GPR), SHAP/Sobol sensitivity, and NSGA-II multi-objective optimization for crashworthiness, buckling stability, and 3D-printed energy-absorbing structures (e.g., Guo et al., *Structures* 78, 2025; Niu & Yang, *Structures* 80, 2025; Zhang et al., *Structures* 80, 2025; Hao et al., *Structures* 89, 2026; Tamimi et al., *Structures* 85, 2026). Building directly on this body of work, our study addresses an unresolved mechanics question for compact, thick-walled 3D-printed hollow tapered polymer pins ($D/t \in [2.0, 5.7]$, outside the classical thin-walled shell-folding regime): **under what constitutive conditions does hollow tapering actually improve specific energy absorption (SEA) at strict equal mass and equal height, rather than merely reflecting aspect-ratio or mass differences?**

### Key Contributions

1. **Comprehensive 287-Run Multi-Formulation Verification Matrix (279 Converged):** We integrate a reproducible pure-Python hexahedral meshing and headless Abaqus 2024 pipeline (`C3D8`) with 2D axisymmetric (`CAX4`) controls (both free-bore and inner-bore self-contact with an `r = 0` centerline stopper), untied frictional end-contact ($\mu = 0.10\text{–}0.30$), bidirectional oblique platen tilt ($\pm 5^\circ$), matched equal-height ($H_0 = 22.8\text{ mm}$) fine-mesh/re-hardening/EPP checks, `C3D8R` enhanced-hourglass checks, and `Abaqus/Explicit` quasi-static verification, accompanied by an explicit numerical sensitivity uncertainty budget.
2. **Constitutive Softening Transition & 2D/3D 2×2 Factorials:** Across eight parametric softening levels ($s \in [-0.20, +0.60]$), decoupled 2D `CAX4` models (exact energy closure $0.995\text{–}1.004$) and 3D `C3D8` sweeps show a 2D axisymmetric softening sign-change transition between $s = 0.15$ and $0.30$ (with non-monotonic 3D response). Dedicated 2D and 3D $2 \times 2$ equal-mass factorials confirm that tapering drives ~95% of the intrinsic 2D SEA recovery (for $s \ge 0.46$) and $13\text{–}15\times$ pure-taper 3D lateral sway reduction ($10\text{–}14\times$ combined), whereas the internal bore independently cuts cylinder sway $2.2\text{–}4.9\times$ without raising equal-mass SEA.
3. **Closed-Form Buckling Law & True $P_{\text{peak}}$-Constrained Robust Design:** We derive an empirical 3-parameter logistic buckling criterion achieving 95.9% leave-one-out accuracy (Eq. 7, recommended over coarser slenderness rules), benchmark four surrogates with unified Direct-GPR Sobol sensitivity, and verify mass-capped ($m \le 2.845\text{ g}$) $\mu + 2\sigma$ NSGA-II optima enforcing true stroke-peak force ($P_{\text{peak}} \le 6.50\text{ kN}$) against dedicated equal-mass, equal-height solid controls.
4. **Cross-Material Collapse & Full Reproducibility:** Across six polymer and short-fiber composite grades, elastic–perfectly plastic (EPP) materials collapse onto $\text{SEA}/(\sigma_y/\rho) \approx 0.55\text{–}0.58$ (92–97% of the homogeneous compression reference $0.598\,\sigma_y/\rho$). All meshing scripts, Abaqus input builders, ML/NSGA-II code, and extracted datasets for all 287 runs are openly archived at `https://github.com/alirezanejad-mech/PIN-ML-Surrogate`.

### Declarations

- This manuscript is original, has not been published previously, and is not under consideration for publication elsewhere.
- The authors declare no competing financial interests or personal relationships that could have appeared to influence this work.
- All data and code supporting the findings are openly available in the linked repository.

Thank you for your time and consideration. We look forward to the reviewers' feedback.

Sincerely,

**Ehsan Pedram** (Corresponding author)  
Department of Mechanical Engineering, School of Engineering, Porto, Portugal  
E-mail: `Ehsan.pedram7@yahoo.com`

On behalf of co-author:  
**Ali Rezanejad**  
Faculty of Mechanical Engineering, Lorestan University, Khorramabad, Lorestan, Iran  
E-mail: `alirezanejad20@outlook.com`
