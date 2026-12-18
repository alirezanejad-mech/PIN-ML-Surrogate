r"""Build the full-length publication-ready Word (.docx) manuscript for Paper #2:
  C:\Users\Trust.Computer\Desktop\PIN-ML-Surrogate\docs\Paper2_Manuscript_Draft.docx

Includes all 212 Abaqus/Standard runs (DoE, Hold-Out, Verification, Campaign A Softening Dose-Response
& Full-Field PEEQ Mechanics, Campaign C/D Oblique Tilt, Friction & C3D8R Cross-Check, Multi-Material),
7 native OMML (<m:oMath>) equations, 6 three-line academic tables, 12 high-res 300 DPI figures,
28 verified literature references, zero internal jargon, and strict automated XML hygiene checks.
"""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "figures"
DOC_PATH = ROOT / "docs" / "Paper2_Manuscript_Draft.docx"

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


# ---------------------------------------------------------------------------
# OOXML / OMML Helpers
# ---------------------------------------------------------------------------
def set_cell_margins(cell, top=40, bottom=40, left=65, right=65):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def set_cell_shading(cell, fill_hex: str):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def set_booktabs_borders(table):
    tblPr = table._tbl.tblPr
    tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        '  <w:top w:val="single" w:sz="12" w:space="0" w:color="1F2937"/>'
        '  <w:bottom w:val="single" w:sz="12" w:space="0" w:color="1F2937"/>'
        '  <w:insideH w:val="none"/><w:left w:val="none"/><w:right w:val="none"/><w:insideV w:val="none"/>'
        '</w:tblBorders>'
    ))
    for cell in table.rows[0].cells:
        cell._tc.get_or_add_tcPr().append(parse_xml(
            f'<w:tcBorders {nsdecls("w")}><w:bottom w:val="single" w:sz="6" w:space="0" w:color="1F2937"/></w:tcBorders>'
        ))


def set_row_cant_split(row):
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))


def set_row_header(row):
    row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))


def add_page_number_footer(section):
    p = section.footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    r = p.add_run()
    r.font.name = "Times New Roman"
    r.font.size = Pt(10)
    r._r.append(parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="begin"/>'))
    r._r.append(parse_xml(f'<w:instrText {nsdecls("w")} xml:space="preserve"> PAGE </w:instrText>'))
    r._r.append(parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="separate"/>'))
    r._r.append(parse_xml(f'<w:fldChar {nsdecls("w")} w:fldCharType="end"/>'))


def _m_run(text: str, italic: bool = True) -> str:
    sty = "" if italic else '<m:rPr><m:sty m:val="p"/></m:rPr>'
    return f'<m:r>{sty}<w:rPr><w:rFonts w:ascii="Cambria Math" w:hAnsi="Cambria Math"/><w:sz w:val="22"/></w:rPr><m:t>{text}</m:t></m:r>'


def _m_sub(b: str, s: str) -> str:
    return f"<m:sSub><m:e>{b}</m:e><m:sub>{s}</m:sub></m:sSub>"


def _m_sup(b: str, s: str) -> str:
    return f"<m:sSup><m:e>{b}</m:e><m:sup>{s}</m:sup></m:sSup>"


def _m_subsup(b: str, sub: str, sup: str) -> str:
    return f"<m:sSubSup><m:e>{b}</m:e><m:sub>{sub}</m:sub><m:sup>{sup}</m:sup></m:sSubSup>"


def _m_frac(n: str, d: str) -> str:
    return f"<m:f><m:num>{n}</m:num><m:den>{d}</m:den></m:f>"


def _m_delim(inner: str, beg="(", end=")") -> str:
    return f'<m:d><m:dPr><m:begChr m:val="{beg}"/><m:endChr m:val="{end}"/></m:dPr><m:e>{inner}</m:e></m:d>'


def add_omml_equation(doc: Document, inner_xml: str, eq_num: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    p._p.append(parse_xml(f'<m:oMath xmlns:m="{M_NS}" xmlns:w="{W_NS}">{inner_xml}</m:oMath>'))
    r = p.add_run(f"        ({eq_num})")
    r.font.name = "Times New Roman"
    r.font.size = Pt(11)
    return p


TOKEN_RE = re.compile(r"(_\{[^}]+\}|\^\{[^}]+\}|\*\*[^*]+\*\*|\*[^*]+\*)")


def add_rich_runs(p, text: str, font_size: float = 11.0, base_bold: bool = False, base_italic: bool = False):
    for tok in TOKEN_RE.split(text):
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**"):
            r = p.add_run(tok[2:-2]); r.bold = True; r.italic = base_italic
        elif tok.startswith("*") and tok.endswith("*"):
            r = p.add_run(tok[1:-1]); r.bold = base_bold; r.italic = True
        elif tok.startswith("_{") and tok.endswith("}"):
            r = p.add_run(tok[2:-1]); r.bold = base_bold; r.italic = base_italic; r.font.subscript = True
        elif tok.startswith("^{") and tok.endswith("}"):
            r = p.add_run(tok[2:-1]); r.bold = base_bold; r.italic = base_italic; r.font.superscript = True
        else:
            r = p.add_run(tok); r.bold = base_bold; r.italic = base_italic
        r.font.name = "Times New Roman"
        r.font.size = Pt(font_size)


def add_body_p(doc: Document, text: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(6)
    add_rich_runs(p, text, font_size=11.0)
    return p


def add_heading(doc: Document, text: str, level: int = 1):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.keep_with_next = True
    if level == 1:
        p.paragraph_format.space_before = Pt(12); p.paragraph_format.space_after = Pt(4)
        add_rich_runs(p, text, font_size=13.0, base_bold=True)
    elif level == 2:
        p.paragraph_format.space_before = Pt(9); p.paragraph_format.space_after = Pt(3)
        add_rich_runs(p, text, font_size=11.5, base_bold=True)
    else:
        p.paragraph_format.space_before = Pt(6); p.paragraph_format.space_after = Pt(2)
        add_rich_runs(p, text, font_size=11.0, base_bold=True, base_italic=True)
    return p


def add_bullet_p(doc: Document, text: str):
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(4)
    add_rich_runs(p, text, font_size=11.0)
    return p


def add_figure(doc: Document, img_path: Path, caption_text: str, width_in: float = 6.1):
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
    p_img.paragraph_format.space_before = Pt(6)
    p_img.paragraph_format.space_after = Pt(3)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_cap.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p_cap.paragraph_format.line_spacing = 1.15
    p_cap.paragraph_format.space_before = Pt(0)
    p_cap.paragraph_format.space_after = Pt(8)
    p_cap.paragraph_format.keep_together = True
    add_rich_runs(p_cap, caption_text, font_size=9.5)


def add_table_block(doc: Document, title_text: str, headers: list[str], rows: list[list[str]], note_text: str = ""):
    p_t = doc.add_paragraph()
    p_t.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p_t.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p_t.paragraph_format.line_spacing = 1.15
    p_t.paragraph_format.space_before = Pt(8)
    p_t.paragraph_format.space_after = Pt(3)
    p_t.paragraph_format.keep_with_next = True
    add_rich_runs(p_t, title_text, font_size=10.0)

    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    tbl.autofit = True
    set_booktabs_borders(tbl)
    set_row_header(tbl.rows[0])
    set_row_cant_split(tbl.rows[0])
    for j, h in enumerate(headers):
        cell = tbl.rows[0].cells[j]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        set_cell_margins(cell, 42, 42, 60, 60)
        set_cell_shading(cell, "EEF2F7")
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
        p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(0)
        add_rich_runs(p, h, font_size=8.8, base_bold=True)

    for i, rvals in enumerate(rows, 1):
        row = tbl.rows[i]
        set_row_cant_split(row)
        for j, val in enumerate(rvals):
            cell = row.cells[j]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_margins(cell, 34, 34, 60, 60)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.SINGLE
            p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(0)
            add_rich_runs(p, val, font_size=8.5)

    if note_text:
        p_n = doc.add_paragraph()
        p_n.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p_n.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
        p_n.paragraph_format.line_spacing = 1.15
        p_n.paragraph_format.space_before = Pt(3)
        p_n.paragraph_format.space_after = Pt(8)
        add_rich_runs(p_n, note_text, font_size=8.6, base_italic=True)


def add_reference(doc: Document, ref_text: str):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p.paragraph_format.line_spacing = 1.15
    p.paragraph_format.left_indent = Inches(0.30)
    p.paragraph_format.first_line_indent = Inches(-0.30)
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(3)
    add_rich_runs(p, ref_text, font_size=9.5)


# ---------------------------------------------------------------------------
# Full-Length Q1 Manuscript Builder
# ---------------------------------------------------------------------------
def build_document():
    doc = Document()
    for sec in doc.sections:
        sec.top_margin = Inches(1.0); sec.bottom_margin = Inches(1.0)
        sec.left_margin = Inches(1.0); sec.right_margin = Inches(1.0)
        add_page_number_footer(sec)
    doc.styles["Normal"].font.name = "Times New Roman"
    doc.styles["Normal"].font.size = Pt(11)

    # --- Title & Authors ---
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    p_title.paragraph_format.line_spacing = 1.15
    p_title.paragraph_format.space_after = Pt(8)
    add_rich_runs(
        p_title,
        "Constitutive Softening Mechanics, Buckling Stability, and Surrogate-Assisted Design of "
        "3D-Printed Hollow Tapered Polymer Pins",
        font_size=15.0, base_bold=True,
    )

    p_auth = doc.add_paragraph()
    p_auth.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_auth.paragraph_format.space_after = Pt(3)
    add_rich_runs(p_auth, "Ali Rezanejad^{1}, Ehsan Pedram^{2,*}", font_size=11.0, base_bold=True)

    p_aff = doc.add_paragraph()
    p_aff.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_aff.paragraph_format.space_after = Pt(10)
    add_rich_runs(
        p_aff,
        "^{1} Faculty of Mechanical Engineering, Lorestan University, Khorramabad, Lorestan, Iran (email: alirezanejad20@outlook.com)\n"
        "^{2,*} Department of Mechanical Engineering, School of Engineering, Porto, Portugal (Corresponding author, email: Ehsan.pedram7@yahoo.com)",
        font_size=9.5, base_italic=True,
    )

    # --- Highlights ---
    add_heading(doc, "Highlights", level=1)
    for hl in [
        "287 numerical Abaqus runs (279 converged) dissect hollow tapered pin mechanics.",
        "An empirical numerical PLA buckling classifier achieves 95.9% LOO accuracy.",
        "2D self-contact CAX4 (closure 0.995–1.004) shows softening sign change 0.15–0.30.",
        "Factorial analyses separate taper-driven SEA gains from bore-driven mass cuts.",
        "Untied friction (+2.2–5.4%) and ±5° tilt (+3.0–6.8%) retain hollow SEA gains.",
    ]:
        assert len(hl) <= 85, f"Highlight too long ({len(hl)}): {hl}"
        add_bullet_p(doc, hl)

    # --- Abstract ---
    add_heading(doc, "Abstract", level=1)
    add_body_p(
        doc,
        "Post-yield constitutive softening acts as the decisive switch determining whether hollow tapering improves "
        "specific energy absorption (SEA) in compact 3D-printed polymer pins at equal mass and height. Here, 287 "
        "headless Abaqus 2024 simulations (279 converged across 3D C3D8, 2D axisymmetric CAX4 with/without inner-bore "
        "self-contact, untied frictional contact, and Abaqus/Explicit quasi-static [QS] models) are coupled with Direct "
        "Kriging (GPR), Sobol sensitivity, and mass-capped NSGA-II across D_{b} ∈ [10, 16] mm, α ∈ [0.50, 1.00], "
        "H_{0} ∈ [16, 40] mm, and β ∈ [0.35, 1.00]. An empirical logistic classifier on the PLA design space achieves "
        "95.9% leave-one-out buckling accuracy. Decoupled 2D CAX4 controls (closure 0.995–1.004) and 3D C3D8 sweeps "
        "across softening indices s ∈ [−0.20, +0.60] show that in 2D axisymmetry, hollow-taper SEA difference changes "
        "sign between s = 0.15 (−1.0%) and 0.30 (+0.3%), whereas 3D C3D8 shows no single crossover. Self-contact 3× "
        "2D CAX4 confirms open-bore gain prior to contact (+1.33% at s = 0.38, r_{i,min} = 0.34 mm) and preserves +1.96% "
        "(s = 0.46) and +3.87% (s = 0.60) under centerline contact. On baseline PLA, equal-height controls yield +3.3% "
        "(base/fine C3D8), +3.4% (Explicit QS), +2.2–5.4% (untied friction), and +3.0–6.8% (±5° tilt). Factorials show "
        "tapering drives ~95% of intrinsic SEA gain and 13–15× pure-taper sway drop (10–14× combined). Direct GPR attains "
        "0.17–3.15% post-selection MAPE; P_{peak}-constrained NSGA-II achieves +3.7% and +4.8% SEA over matched controls "
        "(−2.6% on lighter Ppeak-MaxCFE), while EPP grades collapse onto SEA/(σ_{y}/ρ) ≈ 0.55–0.58."
    )
    add_body_p(
        doc,
        "**Keywords:** Hollow tapered pins; Energy absorption; Constitutive strain softening; Kriging surrogate; "
        "Buckling stability; Robust NSGA-II."
    )

    # =========================================================================
    # SECTION 1: INTRODUCTION
    # =========================================================================
    add_heading(doc, "1. Introduction", level=1)
    add_body_p(
        doc,
        "Thin-walled and compact cellular energy absorbers form the backbone of passive crashworthiness systems across "
        "automotive, aerospace, railway, and protective packaging applications [1–3]. Classical metallic crash boxes "
        "(typically D/t > 20) dissipate impact energy through progressive axisymmetric concertina or non-axisymmetric "
        "diamond folding [4,5]. Introducing an axial taper into thin-walled frusta—pioneered by Reid and Reddy [6] and "
        "systematically quantified by Nagel and Thambiratnam [7,8]—reduces initial peak crushing force, stabilizes oblique "
        "impact response, and suppresses global Euler buckling by forcing plastic collapse to initiate at the narrower end "
        "and propagate sequentially toward the wider base [9–11]."
    )
    add_body_p(
        doc,
        "With the maturation of fused deposition modeling (FDM) and polymer additive manufacturing, discrete 3D-printed "
        "polymer and short-fiber composite pins have emerged as lightweight, geometrically tunable sacrificial energy "
        "absorbers for modular sandwich cores and localized impact attenuators [12–16]. Recent experimental work by "
        "Saber et al. [43] on FDM-printed tapered circular PLA+ and PLA-CF tubes (H = 60 mm, D/t = 10–30, mass "
        "5.1–12.3 g) showed that increasing wall thickness and taper angle suppresses brittle fracture and raises SEA, "
        "with wall thickness explaining 73.18% of SEA variance; however, because specimen mass varied more than "
        "twofold across geometries, intrinsic geometric efficiency was not isolated from mass scaling. Unlike "
        "thin-walled metallic or polymer frusta (D/t ≥ 10–20), compact hollow tapered pins are not thin-walled shells: "
        "they operate in the moderate-to-thick hollow "
        "regime (D/t ∈ [2.0, 5.7]), where local wall folding is suppressed and energy dissipation is governed instead by "
        "triaxial plastic barreling, progressive cross-sectional engagement, and global elastic–plastic sway buckling "
        "[17,18]. Thus, thin-walled frustum collapse rules cannot be transferred directly to compact pins: as demonstrated "
        "in Section 4.2, their energy dissipation is governed by softening-driven plastic-hinge localization rather than "
        "progressive shell folding. Semi-crystalline and glassy thermoplastics such as polylactic acid (PLA) "
        "exhibit pronounced post-yield compressive strain softening (a drop in true flow stress from ~52 MPa at yield "
        "toward ~28–35 MPa at large plastic strains) [17,31], whereas many polypropylene (PP) and fiber-reinforced "
        "formulations are modeled as nearly elastic–perfectly plastic (EPP) or mildly hardening [19–23]."
    )
    add_body_p(
        doc,
        "Surrogate-assisted multi-objective optimization—coupling design of experiments (DoE), Kriging (Gaussian process) "
        "or tree-based metamodels, global sensitivity analysis, and evolutionary algorithms such as NSGA-II—is one widely "
        "adopted paradigm within the broader crashworthiness optimization landscape alongside polynomial response surfaces, "
        "radial basis functions, neural networks, and particle-swarm or EGO-based optimizers [25–28]. Recent studies in "
        "this domain have demonstrated the effectiveness of Gaussian process regression (GPR) under small-sample "
        "compression datasets [38], SHAP-interpreted crashworthiness metamodels [39], purely numerical axial/oblique "
        "buckling optimization via NSGA-II [40], Latin-hypercube Kriging–NSGA-II frameworks [41], and GPR–Sobol "
        "reliability-based column design [42]. However, examining representative recent crashworthiness optimization studies "
        "[3,11,38–43] highlights four recurring methodological issues: (i) geometric "
        "optima are frequently compared against baselines without enforcing strict equal-mass and matched-stroke bounds, "
        "allowing heavier or longer designs to masquerade as geometrically superior; (ii) naive SEA–CFE optimization often "
        "exploits global lateral buckling to flatten the post-peak load curve, producing structurally unstable optima; "
        "(iii) peak load constraints are often applied only to initial yield (P_{init}) rather than true stroke peak force "
        "(P_{peak}), allowing rising-load tapered geometries to violate transmitted-force limits near densification; and "
        "(iv) the constitutive mechanism determining *when* hollow tapering actually improves SEA—and how close optimized "
        "designs lie to the homogeneous compression reference SEA_{hom}—is rarely quantified."
    )
    add_body_p(
        doc,
        "To resolve these gaps, this numerical study comprises 287 headless Abaqus 2024 simulations (279 converged) of "
        "hollow tapered polymer and composite pins, positioning constitutive softening mechanics and stability-controlled "
        "energy absorption as the central scientific focus with surrogate-assisted optimization serving as a secondary "
        "engineering demonstration. Specifically, we: (1) implement an application-specific, reproducible pure-Python "
        "meshing and solver workflow tailored to thick-walled hollow frusta and verified across 3D/2D mesh refinement, "
        "2D inner-bore self-contact, C3D8R enhanced-hourglass checks, untied frictional end contact, Abaqus/Explicit "
        "quasi-static (QS) checks, imperfection sweeps, and bore-closure checks; (2) define the homogeneous compression "
        "reference SEA_{hom} and an empirical closed-form buckling classifier (95.9% LOO accuracy); (3) characterize the "
        "2D axisymmetric constitutive softening sign-change region (0.15 < s < 0.30) and non-monotonic 3D response via "
        "3D C3D8 and 2D CAX4 sweeps (with and without inner-bore self-contact) plus 2D and 3D 2×2 taper-versus-bore "
        "factorials; (4) benchmark four surrogates on a 20-point post-selection hold-out set alongside unified GPR "
        "Sobol sensitivity and mass-capped P_{peak} ≤ 6.50 kN NSGA-II verified against equal-height solid controls; "
        "and (5) test bidirectional ±5° oblique-tilt robustness and six-material EPP transferability."
    )

    # =========================================================================
    # SECTION 2: METHODOLOGY & VERIFICATION
    # =========================================================================
    add_heading(doc, "2. Parametric Geometry, Finite-Element Model, and Verification", level=1)

    add_heading(doc, "2.1. Four-Parameter Frustum Geometry and Homogeneous Compression Reference", level=2)
    add_body_p(
        doc,
        "Each pin is an axisymmetric hollow or solid frustum parameterized across a 4D full DoE space: base outer "
        "diameter D_{b} ∈ [10.0, 16.0] mm (R_{b} = D_{b}/2 at z = 0), taper ratio α = D_{t}/D_{b} ∈ [0.50, 1.00] "
        "(R_{t} = α R_{b} at z = H_{0}), initial height H_{0} ∈ [16.0, 40.0] mm, and proportional relative wall thickness "
        "β = t(z)/R_{o}(z) = 1 − R_{i}(z)/R_{o}(z) ∈ [0.35, 1.00] (note that the subsequent equal-mass optimization in "
        "Section 3 restricts height to the narrower sub-domain H_{0} ∈ [16.0, 24.0] mm while keeping the full 4D DoE for "
        "surrogate training). For β ≥ 0.92 (R_{i}/R_{o} ≤ 0.08), annular hex "
        "meshing produces severely skewed inner-bore elements with near-zero circumferential width; therefore, geometries "
        "with β ≥ 0.92 switch operationally to a conformal solid 5-block O-grid mesh (maximum cross-sectional area "
        "discontinuity ≤ 0.64%). At the thinnest corner of the design space (D_{b} = 10 mm, α = 0.50, β = 0.35), the "
        "minimum wall thickness is t_{min} = 0.875 mm (> 2 standard 0.40 mm FDM nozzle perimeters). Exact analytical volume and mass are:"
    )

    eq1 = (
        _m_run("V") + _m_run(" = ", False)
        + _m_frac(_m_run("π") + _m_sub(_m_run("H"), _m_run("0", False)), _m_run("3", False))
        + _m_delim(
            _m_sup(_m_sub(_m_run("R"), _m_run("b", False)), _m_run("2", False)) + _m_run(" + ", False)
            + _m_sub(_m_run("R"), _m_run("b", False)) + _m_sub(_m_run("R"), _m_run("t", False)) + _m_run(" + ", False)
            + _m_sup(_m_sub(_m_run("R"), _m_run("t", False)), _m_run("2", False))
        )
        + _m_delim(_m_run("1 − ", False) + _m_sup(_m_delim(_m_run("1 − ", False) + _m_run("β")), _m_run("2", False)))
        + _m_run(",   ", False) + _m_run("m") + _m_run(" = ", False) + _m_run("ρV")
    )
    add_omml_equation(doc, eq1, "1")

    add_body_p(
        doc,
        "For axial compression up to a constant nominal compressive strain ε_{nom} = u_{max}/H_{0} = 0.45, absorbed energy "
        "(EA), specific energy absorption (SEA), and crush force efficiency (CFE) are defined as:"
    )
    eq2 = (
        _m_run("EA", False) + _m_run(" = ", False)
        + _m_subsup(_m_run("∫", False), _m_run("0", False), _m_sub(_m_run("u"), _m_run("max", False)))
        + _m_run("F") + _m_delim(_m_run("u")) + _m_run("du,   ", False)
        + _m_run("SEA", False) + _m_run(" = ", False) + _m_frac(_m_run("EA", False), _m_run("m"))
        + _m_run(",   ", False)
        + _m_run("CFE", False) + _m_run(" = ", False)
        + _m_frac(_m_run("EA", False), _m_sub(_m_run("u"), _m_run("max", False)) + _m_sub(_m_run("P"), _m_run("peak", False)))
    )
    add_omml_equation(doc, eq2, "2")

    add_body_p(
        doc,
        "To benchmark structural efficiency on a well-defined continuum reference scale (note that triaxial end constraint "
        "can permit η slightly above unity, so this is a homogeneous reference rather than a strict thermodynamic upper "
        "bound), we define the homogeneous incompressible compression reference SEA_{hom} at true logarithmic strain "
        "ε_{true} = ln[1/(1 − ε_{nom})] = 0.5978 and normalized efficiency η:"
    )
    eq3 = (
        _m_sub(_m_run("SEA", False), _m_run("hom", False)) + _m_run(" = ", False)
        + _m_frac(_m_run("1", False), _m_run("ρ"))
        + _m_subsup(_m_run("∫", False), _m_run("0", False), _m_sub(_m_run("ε"), _m_run("true", False)))
        + _m_run("σ") + _m_delim(_m_run("ε")) + _m_run("dε,   ", False)
        + _m_run("η") + _m_run(" = ", False)
        + _m_frac(_m_run("SEA", False), _m_sub(_m_run("SEA", False), _m_run("hom", False)))
    )
    add_omml_equation(doc, eq3, "3")

    add_body_p(
        doc,
        "For an ideal EPP material with constant flow stress σ(ε) = σ_{y}, integrating Eq. (3) from ε = 0 to "
        "ε_{true} = ln[1/(1 − 0.45)] = 0.5978 yields SEA_{hom} = (σ_{y}/ρ) ln[1/(1 − 0.45)] ≈ 0.598 σ_{y}/ρ (minus a "
        "minor elastic-ramp correction of ~1–4%); for piecewise-linear strain-softening neat PLA "
        "(ρ = 1.233 g/cm^{3}, Table 2), trapezoidal numerical quadrature of W(ε_{true}) = ∫ σ(ε) dε over the true "
        "stress–strain curve from ε = 0 to ε_{true} = 0.5978 (noting Abaqus holds stress constant beyond the final "
        "tabulated plastic strain ε_{p} = 0.598) gives SEA_{hom} = W(0.5978)/ρ = 18.558 kJ/kg (using the 1.233 g/cm^{3} "
        "solid filament density consistently across all PLA runs, vs. 1.15 g/cm^{3} effective printed density, since SEA "
        "scales inversely with ρ). "
        "Additionally, the initial yield peak P_{init} is defined strictly as the first local force maximum in "
        "ε ∈ [0.015, 0.14]; for monotonically rising tapered curves lacking a local peak, we adopt a study-specific "
        "convention falling back to the interpolated force at ε = 0.06 (corresponding to the nominal compressive "
        "yield-knee strain of neat PLA, σ_{y}/E ≈ 4.5% plus elastic–plastic transition), and normalize by the analytic "
        "yield force at the top cross-section via the triaxial end-constraint factor κ = P_{init}/(σ_{y} A_{min})."
    )

    add_heading(doc, "2.2. Headless C3D8 Meshing, Constitutive Models, and Complete Run Ledger", level=2)
    add_body_p(
        doc,
        "All primary DoE, optimization, and multi-material simulations use Abaqus 2024 with a pure-Python (NumPy) structured "
        "mesher generating fully integrated 8-node hexahedral elements (C3D8, ALLAE = 0%) exported as flat Abaqus/Standard .inp "
        "decks (n_{θ} = 24 circumferential divisions, adaptive n_{r} ∈ [2, 5] radial divisions, n_{z} = max(14, round(H_{0}/1.25)); "
        "every element verified for positive Jacobian). Because first-order fully integrated C3D8 elements can exhibit "
        "bending or shear locking on coarse meshes, their reliability for thick-walled compression and buckling is "
        "verified directly in Section 2.3 via ~3.5× mesh refinement (≥ 4 through-wall layers) and C3D8R enhanced-hourglass "
        "cross-checks. Top and bottom pin end nodes are tied to rigid R3D4 master platens via Abaqus Rigid Body constraints "
        "(RP_BOT encastre with U_{1} = U_{2} = U_{3} = UR_{1} = UR_{2} = UR_{3} = 0; RP_TOP compressed by U_{3} = −0.45 H_{0} "
        "with U_{1} = U_{2} = UR_{1} = UR_{2} = UR_{3} = 0), with NODE TO SURFACE lateral contact between exterior pin "
        "surface nodes and both rigid platens (μ = 0.20, HARD overclosure) and first-mode lateral geometric imperfection "
        "δ_{x}(z) = 0.002 H_{0} sin(πz/H_{0}). Employing geometrically nonlinear incremental finite-element analysis with "
        "J_{2} associated plastic flow theory avoids the classical analytical plastic buckling paradox [44]. All primary "
        "nonlinear implicit Static runs (nlgeom = YES, "
        "stabilize = 1.5 × 10^{−4}, allsdtol = 0.05) achieved 100% stroke completion with ALLSD/ALLIE < 5.0% (note that "
        "among auxiliary sensitivity tests, only the untied low-friction hollow run at μ = 0.10 reached ALLSD/ALLIE = 5.19%)."
    )
    add_body_p(
        doc,
        "Table 2 lists all seven isotropic J_{2} constitutive cards evaluated across the study (in Abaqus mm–tonne–s units): "
        "the baseline softening PLA card—a representative reconstructed compressive true-stress/plastic-strain softening "
        "card reflecting post-yield compressive softening observed in FDM PLA [17] rather than a directly fitted coupon "
        "test—a re-hardening PLA variant, and five idealized EPP polymer/short-fiber composite screening cards constructed "
        "from literature yield strengths or conservative assumed values [19–23] (specifically: PLA/Carbon E = 1530 MPa and "
        "σ_{y} = 73.4 MPa selected within the reported tensile range 1.26–2.27 GPa and 49–92 MPa [19,20]; PLA/Glass E = 1039 MPa "
        "from [21] with a conservative assumed σ_{y} = 42.5 MPa; neat PP and PP/Glass directly from compressive Table 2 "
        "of [22]; and PP/Carbon 10 wt% short-CF tensile properties from [23]). Note that all tabulated PLA runs use the "
        "solid-filament density 1.233 g/cm^{3} rather than 1.15 g/cm^{3} effective printed density; because Eq. (2) defines "
        "SEA = EA/m, absolute PLA SEA values would scale uniformly by 1.233/1.15 while relative geometry percentages remain "
        "unchanged. Note also that beyond the final tabulated plastic strain ε_{p} = 0.598, Abaqus holds flow stress constant "
        "at 28.0 MPa (perfectly plastic plateau). The present work is framed strictly as a numerical study, leaving physical "
        "coupon and pin-crushing validation to future experimental work; accordingly, quantitative transition bounds such as "
        "0.15 < s < 0.30 and ±3–5% SEA differences are comparative numerical findings under unregularized isotropic J_{2} "
        "plasticity, whereas taper-driven sway suppression and softening-dependent SEA recovery represent mechanistic trends. "
        "To isolate softening mechanics systematically (Campaign A), we also evaluate a smooth exponential parametric "
        "constitutive family σ(ε_{p}) = σ_{y}[1 − s(1 − exp(−ε_{p}/ε_{0}))] (distinct from the tabulated baseline PLA "
        "card; e.g., at s = 0.46 and ε_{p} = 0.598, Eq. 4 gives 30.3 MPa vs. 28.0 MPa in Table 2):"
    )
    eq4 = (
        _m_run("σ") + _m_delim(_m_sub(_m_run("ε"), _m_run("p", False))) + _m_run(" = ", False)
        + _m_sub(_m_run("σ"), _m_run("y", False))
        + _m_delim(
            _m_run("1 − ", False) + _m_run("s")
            + _m_delim(_m_run("1 − ", False) + _m_sup(_m_run("e"), _m_run("−", False) + _m_frac(_m_sub(_m_run("ε"), _m_run("p", False)), _m_sub(_m_run("ε"), _m_run("0", False)))))
        )
    )
    add_omml_equation(doc, eq4, "4")

    add_body_p(
        doc,
        "with σ_{y} = 52.0 MPa, ε_{0} = 0.25, and eight dimensionless softening indices s = 1 − σ_{∞}/σ_{y} = −0.20 "
        "(hardening), 0.00 (EPP), +0.15, +0.30, +0.38, +0.46, +0.52, and +0.60 (strong softening; positive s reduces "
        "asymptotic true flow stress toward (1 − s)σ_{y} as ε_{p} grows). Here, the characteristic decay strain ε_{0} = 0.25 "
        "is calibrated so that half the asymptotic exponential transition completes near the initial softening segment of "
        "the baseline PLA card in Table 2 (1 − exp(−0.163/0.25) = 0.48 at ε_{p} = 0.163). Separate from the primary implicit C3D8 solver above, three auxiliary verification "
        "formulations are used strictly for mechanism decoupling and numerical cross-checks: (i) 2D axisymmetric CAX4 "
        "models (4–18 radial × 18–60 axial elements, tied top and encastre bottom, zero lateral sway), evaluated both "
        "without inner-bore contact and with inner-bore self-contact plus an analytical rigid symmetry-axis stopper at "
        "r = 0 (HARD normal overclosure, μ = 0.20, preventing bore-lip penetration); (ii) untied 3D frictional "
        "end-contact models (all pin nodes in NODE TO SURFACE contact with rigid master platens using isotropic penalty "
        "Coulomb friction μ = 0.10, 0.20, and 0.30 and HARD normal overclosure, with minimal 2-node bottom anti-spin "
        "restraint permitting free radial sliding); and (iii) Abaqus/Explicit quasi-static (QS) cross-check models (C3D8R "
        "with ENHANCED hourglass control, SMOOTH STEP ramp over t = 50 ms, fixed mass scaling dt = 2 × 10^{−6} s, "
        "ALLKE_{max}/ALLIE ≤ 0.004%, ALLAE/ALLIE = 4.0–6.2%). Across the FEA dataset, each pin's kinematic crushing "
        "response is classified purely from deformed-mesh sway and load-history shape into three classes—Global_Buckling "
        "(large lateral centroid sway), Progressive_Hardening (stable rising end-of-stroke load), or Axial_Barreling "
        "(stable axisymmetric bulging, with exact thresholds formalized in Section 3). Table 1 reconciles all 287 Abaqus 2024 runs executed across "
        "the study."
    )

    # Table 1: Complete Run Ledger (287 runs)
    add_table_block(
        doc,
        "**Table 1.** Complete simulation ledger reconciling all 287 Abaqus 2024 runs (279 converged; 8 divergences strictly "
        "confined to C3D8I, C3D8R, and 2× intermediate CAX4 stress tests).",
        ["Campaign", "Purpose", "Runs", "Convergence"],
        [
            ["Pilot verification", "Baseline reproduction & extreme regime checks (with datacheck)", "4", "4 / 4"],
            ["Initial LHS DoE", "4D Maximin Latin Hypercube training set (seed = 42)", "90", "90 / 90"],
            ["Max-variance infill", "Unconstrained Sobol GPR-uncertainty infill points (active learning, AL)", "8", "8 / 8"],
            ["Hold-out test set", "LHS test set (seed = 999, excluded from training/infill)", "20", "20 / 20"],
            ["Pareto verifications", "Direct Abaqus verification of naive, safe, AL, equal-mass & P_{peak} optima", "18", "18 / 18"],
            ["FEA verification suite", "Mesh refinement, C3D8I, imperfection, stabilization, EPP & re-hardening", "24", "21 / 24 (3 C3D8I div.)"],
            ["Multi-material study", "6 polymer/composite grades × 3 geometries", "18", "18 / 18"],
            ["Campaign A (3D softening)", "8 softening levels s ∈ [−0.20, +0.60] (18 base + 4 threshold runs)", "22", "22 / 22"],
            ["2D CAX4 decoupling & factorial", "16 base + 12 2×/3× mesh + 8 2×2 taper×bore factorial runs", "36", "33 / 36 (3 2× div.)"],
            ["2D CAX4 3× self-contact", "3× refined Solid & Hollow with inner-bore self-contact + r=0 stopper", "8", "8 / 8"],
            ["3D 2×2 factorial sway", "3D Solid_Taper & Hollow_Cyl at s = 0.46 and 0.60 (H_{0} = 22.8 mm)", "4", "4 / 4"],
            ["Campaign C & D (tilt/C3D8R)", "Oblique tilt (2°, 5°), tied μ check, and C3D8R enhanced-hourglass tests", "15", "13 / 15 (2 C3D8R div.)"],
            ["Untied friction, Explicit & controls", "9 untied μ (0.1–0.3) + 3 Explicit QS + 3 equal-height P_{peak} controls", "15", "15 / 15"],
            ["Matched equal-height controls", "H_{0} = 22.8 mm fine-mesh, re-hardening, EPP & −5° tilt solid/hollow checks", "5", "5 / 5"],
            ["**TOTAL**", "**All headless Abaqus runs archived in repository**", "**287**", "**279 / 287 (97.2%)**"],
        ],
    )

    # Table 2: Constitutive Material Cards
    add_table_block(
        doc,
        "**Table 2.** Isotropic J_{2} constitutive material cards (Abaqus mm–tonne–s system; 1 g/cm^{3} = 10^{−9} t/mm^{3}) "
        "used across the baseline PLA study, re-hardening control, and six-material screening comparison.",
        ["Material Grade", "E (MPa)", "ν", "ρ (10^{−9} t/mm^{3})", "True Yield / Plasticity (σ [MPa], ε_{p})", "Provenance / Role"],
        [
            ["PLA (Baseline Softening)", "1150", "0.30", "1.233", "(52.0, 0), (43.0, 0.163), (35.5, 0.357), (28.0, 0.598)", "Assumed card [17] (filament ρ)"],
            ["PLA (Re-Hardening)", "1150", "0.30", "1.233", "(52.0, 0), (43.0, 0.163), (35.5, 0.357), (39.5, 0.598)", "Parametric sensitivity"],
            ["PLA / Carbon (EPP)", "1530", "0.33", "1.300", "(73.4, 0.000) — idealized EPP", "Rep. tensile range [19,20]"],
            ["PLA / Glass (EPP)", "1039", "0.33", "1.256", "(42.5, 0.000) — idealized EPP", "E [21]; assumed σ_{y}"],
            ["PP (Neat, EPP)", "770", "0.45", "0.946", "(30.0, 0.000) — idealized EPP", "Compressive Table 2 [22]"],
            ["PP / Carbon (EPP)", "3456", "0.35", "0.947", "(34.5, 0.000) — idealized EPP", "Short-CF 10 wt% UTS [23]"],
            ["PP / Glass (EPP)", "2400", "0.35", "1.040", "(45.0, 0.000) — idealized EPP", "Compressive Table 2 [22]"],
        ],
    )

    add_heading(doc, "2.3. FEA Numerical Credibility, Untied Friction, Explicit Cross-Check, and Uncertainty Budget", level=2)
    add_body_p(
        doc,
        "Table 3 summarizes the numerical verification checks across mesh refinement (~3.5× elements with ≥ 4 wall layers), "
        "element formulation (C3D8 vs. C3D8R enhanced-hourglass vs. C3D8I), imperfection amplitude (0.001–0.005 H_{0}) and "
        "fixed–fixed shape 0.5(1 − cos 2πz/H_{0}), stabilization (0.5 × 10^{−4} to 3.0 × 10^{−4}), inner-bore closure, "
        "untied frictional end-contact, bidirectional ±5° platen tilt, matched equal-height fine-mesh and re-hardening/EPP "
        "controls, and Abaqus/Explicit QS checks (reporting ALLSD/ALLIE explicitly for every implicit pair). On the "
        "equal-mass hollow tapered design, C3D8R with enhanced hourglass control matches C3D8 within 0.03% on SEA "
        "(17.98 vs. 17.99 kJ/kg) and 0.57% on P_{init} (5.085 vs. 5.056 kN), while accumulating 4.0–4.2% hourglass energy "
        "(ALLAE) and lowering CFE by 17.9% (0.689 vs. 0.839 due to late-stroke hourglass stiffening); accordingly, C3D8R "
        "is designated unsuitable for quantitative CFE prediction here and supports SEA agreement only, while C3D8I diverged "
        "at 36–52% stroke and C3D8R diverged on the extreme thin and slender-buckling stress tests. The Abaqus/Explicit QS "
        "cross-check (ALLKE_{max}/ALLIE ≤ 0.004%, ALLAE/ALLIE = 4.0–6.2%, noting 6.2% slightly exceeds the strict 5% "
        "guideline while remaining below the 10% large-deformation ceiling) retains both the positive equal-mass, equal-height "
        "SEA difference (18.09 vs. 17.50 kJ/kg, +3.4%) and 8.1× lateral sway reduction (0.17 vs. 1.38 mm). Under matched "
        "equal-height H_{0} = 22.8 mm controls, 3D fine-mesh refinement yields +3.3% (18.28 vs. 17.70 kJ/kg), matching "
        "base-mesh (+3.3%) and Explicit (+3.4%), whereas re-hardening shrinks the equal-height difference to +0.8% "
        "(19.18 vs. 19.02 kJ/kg) and flat EPP yields +1.4% (23.66 vs. 23.34 kJ/kg), confirming that unregularized softening "
        "amplifies the geometric effect. Replacing tied ends with untied frictional end contact (μ = 0.10–0.30) raises SEA "
        "at low friction via radial end sliding while retaining +2.2% to +5.4% over the equal-height solid control. "
        "Combining worst-case mesh discretization (±3.0%), stabilization relative to nominal (up to −3.1% from 14.17 to "
        "13.73 kJ/kg across 0.5–3.0 × 10^{−4}), and imperfection (±0.9%) yields a numerical sensitivity-based root-sum-square "
        "(RSS) uncertainty estimate of ±4.4% overall (±3.6% on non-thin stable geometries; a sensitivity estimate rather "
        "than an independent confidence interval). Consequently, individual equal-height PLA-card differences (+3.3–3.4%) sit "
        "inside the ±4.4% single-run numerical sensitivity band, while directional persistence across fine-mesh (+3.3%), "
        "Explicit QS (+3.4%), untied friction (+2.2–5.4%), and ±5° tilt (+3.0–6.8%) supports the physical trend."
    )

    # Table 3: FEA Verification Suite
    add_table_block(
        doc,
        "**Table 3.** Numerical verification and uncertainty-budget checks (including matched H_{0} = 22.8 mm equal-height "
        "fine-mesh, re-hardening, EPP, untied friction μ = 0.10–0.30, Explicit QS, and ±5° tilt pairs with ALLSD/ALLIE). "
        "Inner-bore checks confirmed no inner-bore closure (min radius ≥ 0.652 mm).",
        ["Check Group", "Case Pair / Setting", "P_{init} (kN)", "SEA (kJ/kg)", "CFE (−)", "Sway (mm) / ALLSD", "ΔSEA / Sensitivity"],
        [
            ["Matched Fine Mesh", "Solid Baseline (H_{0}=20): Base vs. Fine", "6.078 / 6.116", "17.00 / 17.43", "0.825 / 0.872", "0.69 / 0.96 | 0.7 / 2.5%", "+2.5% discretization"],
            ["Matched Fine Mesh", "Equal-Height H_{0}=22.8 Fine: Solid vs. Hollow", "5.369 / 5.082", "17.70 / 18.28", "0.798 / 0.850", "2.55 / 0.09 | 2.5 / 3.6%", "+3.3% (+1.6% vs base)"],
            ["Thin-Wall Mesh", "Thin Hollow (β=0.35): Base vs. Fine", "1.709 / 1.683", "15.65 / 16.14", "0.641 / 0.644", "0.07 / 0.09 | 2.4 / 4.3%", "+3.0% discretization"],
            ["Buckling Mesh", "Slender Buckling: Base vs. Fine", "2.350 / 2.358", "14.17 / 13.82", "0.886 / 0.862", "8.17 / 7.34 | 4.3 / 1.5%", "−2.5% discretization"],
            ["Element Form.", "Hollow Taper: C3D8 vs. C3D8R (EHG)", "5.056 / 5.085", "17.99 / 17.98", "0.839 / 0.689", "0.09 / 0.19 | 3.3 / 4.0%", "0.03% SEA (CFE −18%, ALLAE 4%)"],
            ["Imperfection", "Buckling: 0.001 / 0.005 H_{0} / 1−cos", "2.352 / 2.337 / 2.351", "14.27 / 14.06 / 14.29", "0.892 / 0.884 / 0.894", "7.9–8.6 | 4.2 / 4.9 / 5.0%", "< 0.9% variation"],
            ["Stabilization", "Buckling: 0.5 / 1.5 / 3.0 × 10^{−4}", "2.349 / 2.350 / 2.351", "13.95 / 14.17 / 13.73", "0.873 / 0.886 / 0.859", "8.18 / 8.20 | 2.8 / 4.3 / 1.2%", "up to −3.1% vs nominal"],
            ["Untied μ = 0.10", "Untied Solid H_{0}=22.8 vs. Hollow", "5.448 / 5.112", "18.37 / 18.77", "0.874 / 0.820", "0.11 / 0.18 | 2.7 / 5.2%", "+2.2% (ALLSD 5.19%)"],
            ["Untied μ = 0.20", "Untied Solid H_{0}=22.8 vs. Hollow", "5.404 / 5.129", "17.83 / 18.79", "0.858 / 0.822", "0.17 / 0.04 | 2.6 / 4.1%", "+5.4% & 4.1× sway drop"],
            ["Untied μ = 0.30", "Untied Solid H_{0}=22.8 vs. Hollow", "5.370 / 5.059", "17.13 / 17.62", "0.886 / 0.850", "1.53 / 0.09 | 0.7 / 1.2%", "+2.9% & 17× sway drop"],
            ["Explicit QS", "ALLAE 4.0–6.2%: Solid H_{0}=22.8 vs. Hollow", "5.335 / 5.103", "17.50 / 18.09", "0.860 / 0.853", "1.38 / 0.17 | N/A (Explicit)", "+3.4% & 8.1× sway drop"],
            ["Re-Hardening PLA", "Equal-Height Solid H_{0}=22.8 vs. Hollow", "5.339 / 5.056", "19.02 / 19.18", "0.756 / 0.797", "1.67 / 0.08 | 2.0 / 2.7%", "+0.8% (+4.4% vs H_{0}=20)"],
            ["EPP PLA Control", "Flat 52 MPa: Solid H_{0}=22.8 vs. Hollow", "5.479 / 5.056", "23.34 / 23.66", "0.653 / 0.816", "0.53 / 0.23 | 0.3 / 1.9%", "+1.4% (vs +1.8% H_{0}=20)"],
            ["Tilt ±5° (H=22.8)", "+5° / −5° Azimuth: Solid vs. Hollow", "5.33 / 5.06", "17.03–17.44 / 17.97–18.19", "0.80–0.87 / 0.81–0.84", "1.51–3.02 / 0.40–0.54 | 1.4–4.4%", "+6.8% (+5°) / +3.0% (−5°)"],
        ],
    )

    # =========================================================================
    # SECTION 3: SURROGATE MODELING & OPTIMIZATION
    # =========================================================================
    add_heading(doc, "3. Surrogate Modeling, Buckling Laws, and Uncertainty-Aware Optimization", level=1)
    add_body_p(
        doc,
        "Non-circular deformation modes are extracted solely from FEA kinematics and force histories (zero dependence on "
        "input α). Centroidal lateral sway s_{x} is computed as the maximum horizontal centroid shift across 0.5 mm axial "
        "Z-slices (indexed by z_{bin} = round(2z)) at final stroke after subtracting each slice's initial centroid, P_{min,post} "
        "is the minimum axial force after initial yield u_{init}, and P_{end} is the axial reaction force at final stroke ε_{nom} = 0.45. A pin is "
        "classified as Global_Buckling when s_{x}/D_{b} ≥ 0.30 or (P_{min,post}/P_{init} < 0.72 and s_{x}/D_{b} ≥ 0.18), "
        "as Progressive_Hardening when P_{end}/P_{init} ≥ 1.15 and the Global_Buckling condition is not triggered, and "
        "as Axial_Barreling otherwise. The first-mode half-sine imperfection 0.002 H_{0} sin(πz/H_{0}) is applied as a mild "
        "geometric trigger even under tied platens (with Section 2.3 verifying that switching directly to the fixed–fixed "
        "0.5(1 − cos 2πz/H_{0}) shape alters SEA by < 0.9% on buckling pins and 0.00% on stable tapered optima). Four "
        "surrogate regressors trained on the 4D Maximin Latin Hypercube DoE [24] are "
        "benchmarked via repeated 5-fold cross-validation (N = 90) and evaluated on the 20-point hold-out test set "
        "(N = 98 without Pareto-point leakage, meaning the 6 prior Pareto-verification runs were excluded from training "
        "so the surrogate is never evaluated near already-verified optima; because the 20-point hold-out split also "
        "informed choosing Direct over Physics-Informed GPR, the resulting hold-out metrics represent post-selection "
        "performance rather than a strictly untouched nested test set): (i) Direct anisotropic Matérn-5/2 Gaussian "
        "Process Regression (GPR) [25,34,35] with kernel ConstantKernel([10^{−3}, 10^{3}]) × anisotropic Matern(ν = 2.5, "
        "length_scale_bounds = [10^{−2}, 10^{2}]) + WhiteKernel(noise_level_bounds = [10^{−8}, 1.0]), z-standardized "
        "inputs and outputs (normalize_y = False), and 8 MLE restarts; (ii) XGBoost [26] (220 trees, max depth 4, learning "
        "rate 0.05, subsample 0.85); (iii) Random Forest (300 trees, max depth 12, min_samples_leaf 2); and (iv) RBF-SVR "
        "(standardized inputs/outputs, C = 40.0, ε = 0.01, γ = scale). The winning Direct Matérn-5/2 GPR predictive distribution is:"
    )

    eq5 = (
        _m_run("μ") + _m_delim(_m_run("x")) + _m_run(" = ", False)
        + _m_sup(_m_run("k"), _m_run("T", False)) + _m_delim(_m_run("x"))
        + _m_sup(_m_delim(_m_run("K") + _m_run(" + ", False) + _m_sup(_m_sub(_m_run("σ"), _m_run("n", False)), _m_run("2", False)) + _m_run("I")), _m_run("−1", False))
        + _m_run("y,   ")
        + _m_sup(_m_run("σ"), _m_run("2", False)) + _m_delim(_m_run("x")) + _m_run(" = ", False)
        + _m_run("k") + _m_delim(_m_run("x, x")) + _m_run(" − ", False)
        + _m_sup(_m_run("k"), _m_run("T", False)) + _m_delim(_m_run("x"))
        + _m_sup(_m_delim(_m_run("K") + _m_run(" + ", False) + _m_sup(_m_sub(_m_run("σ"), _m_run("n", False)), _m_run("2", False)) + _m_run("I")), _m_run("−1", False))
        + _m_run("k") + _m_delim(_m_run("x"))
    )
    add_omml_equation(doc, eq5, "5")

    add_body_p(
        doc,
        "Global first-order (S_{1}) and total-effect (S_{T}) Sobol sensitivity indices [27,36] and KernelSHAP values [28] are "
        "computed directly on the winning Direct Matérn-5/2 GPR surrogate (selected by lowest hold-out RMSE and highest "
        "R^{2}). For fair multi-objective optimization via NSGA-II [29,30] (population 140, 180 generations, SBX crossover "
        "p_{c} = 0.9, η_{c} = 15, and polynomial mutation η_{m} = 20; 25,200 evaluations per seed), we maximize "
        "Direct-GPR SEA and CFE under a mass upper bound (m ≤ 2.845 g), height bounds H_{0} ∈ [16, 24] mm (±20% around "
        "the 20 mm reference height), slenderness cap H_{0}/D_{b} ≤ 2.15, and upper-confidence surrogate constraints (μ + 2σ) "
        "on true stroke-peak force (μ_{Ppeak} + 2σ_{Ppeak} ≤ 6.50 kN) and normalized lateral sway (μ_{s} + 2σ_{s} ≤ 0.12):"
    )

    eq6 = (
        _m_run("max ", False) + _m_delim(_m_sub(_m_run("μ"), _m_run("SEA", False)) + _m_delim(_m_run("x")) + _m_run(", ", False) + _m_sub(_m_run("μ"), _m_run("CFE", False)) + _m_delim(_m_run("x")))
        + _m_run("   s.t.   ", False)
        + _m_sub(_m_run("μ"), _m_run("Ppeak", False)) + _m_run(" + 2", False) + _m_sub(_m_run("σ"), _m_run("Ppeak", False)) + _m_run(" ≤ 6.50 kN,  ", False)
        + _m_sub(_m_run("μ"), _m_run("s", False)) + _m_run(" + 2", False) + _m_sub(_m_run("σ"), _m_run("s", False)) + _m_run(" ≤ 0.12,  ", False)
        + _m_run("m") + _m_delim(_m_run("x")) + _m_run(" ≤ 2.845 g,  ", False)
        + _m_frac(_m_sub(_m_run("H"), _m_run("0", False)), _m_sub(_m_run("D"), _m_run("b", False))) + _m_run(" ≤ 2.15", False)
    )
    add_omml_equation(doc, eq6, "6")

    add_body_p(
        doc,
        "The true stroke-peak limit P_{peak} ≤ 6.50 kN matches the solid baseline's 6.51 kN peak and is benchmarked "
        "across 5 independent NSGA-II seeds (25,200 evaluations/seed; HV mean ± SD = 0.785 ± 0.013 in Section 4.5) against "
        "deterministic (μ-only) optimization and a 5-seed equal-budget uniform random-search benchmark (25,200 total "
        "evaluations per seed across the same constrained domain including H_{0}/D_{b} ≤ 2.15, averaging 9,452 feasible "
        "points/seed, HV = 0.775 ± 0.007) using the hypervolume (HV) indicator [37] "
        "evaluated in unnormalized (−SEA, −CFE) minimization space with a pre-specified fixed reference point "
        "(−14.0 kJ/kg, −0.65)."
    )

    # =========================================================================
    # SECTION 4: RESULTS AND DISCUSSION
    # =========================================================================
    add_heading(doc, "4. Results and Discussion", level=1)

    add_heading(doc, "4.1. Deformation Phase Map and Closed-Form Buckling Stability Law", level=2)
    add_body_p(
        doc,
        "Fig. 1(a) maps the non-circular deformation regimes across (H_{0}/D_{b}, α) for the N = 98 dataset "
        "(Progressive_Hardening: n = 59; Global_Buckling: n = 24; Axial_Barreling: n = 15). Near-cylindrical pins "
        "(α ≥ 0.80) buckle globally around H_{0}/D_{b} ≈ 2.4–2.6, whereas tapering (α < 0.80) extends stable crushing out to "
        "H_{0}/D_{b} ≈ 2.8–3.0 (above which all sampled designs buckle). Fitting an L2-regularized (C = 10) 3-variable logistic classifier using slenderness "
        "ln(H_{0}/D_{b}), taper ratio α, and relative wall thickness β across the N = 98 dataset (24 Global buckling vs. "
        "74 stable pins; refitted in every leave-one-out fold at decision probability threshold 0.50) yields the empirical "
        "criterion 10.00 ln(H_{0}/D_{b}) + 4.12 α + 3.63 β − 15.67 ≥ 0 with **95.9% leave-one-out (LOO) accuracy** "
        "(94/98; confusion matrix TN = 74, FP = 0, FN = 4, TP = 20; 83.3% buckling sensitivity, 100.0% stable specificity; "
        "1,000-resample bootstrap 95% CIs on coefficients: [8.90, 10.83], [2.07, 5.87], [1.80, 5.22], and [−17.00, −14.11]; Fig. 2a):"
    )
    eq7 = (
        _m_run("10.00 ln", False) + _m_delim(_m_frac(_m_sub(_m_run("H"), _m_run("0", False)), _m_sub(_m_run("D"), _m_run("b", False))))
        + _m_run(" + 4.12", False) + _m_run("α")
        + _m_run(" + 3.63", False) + _m_run("β")
        + _m_run(" − 15.67 ≥ 0  ⇒  Global Buckling", False)
    )
    add_omml_equation(doc, eq7, "7")

    add_body_p(
        doc,
        "In physics-based dimensionless terms consistent with tangent-modulus inelastic column theory "
        "(P_{cr} = π^{2} E_{t} I / L_{e}^{2}) [32,44], where rapid loss of tangent stiffness E_{t} under nonlinear "
        "softening collapses the critical slenderness well below elastic Euler limits, using pin height H_{0}, "
        "base radius R_{b} = D_{b}/2, top radius R_{t} = α R_{b}, mid-height outer radius R_{mid} = (R_{b} + R_{t})/2, "
        "and relative wall thickness β = 1 − R_{i}/R_{o}, the "
        "mid-height radius of gyration r_{g} = (R_{mid}/2)√[1 + (1 − β)^{2}] collapses the stability boundary onto a "
        "single effective slenderness rule λ_{eff} = H_{0}/r_{g} ≤ 12.02 (85.7% LOO accuracy). Fig. 2(a) (plotted at "
        "β = 0.70) confirms that crossing Eq. (7) generally separates high-efficiency crushing (η ≈ 0.85–0.99, though "
        "scattered stable thin/tapered designs also sit near η ≈ 0.70–0.85) from lower-efficiency global buckling "
        "(η ≈ 0.65–0.88). Meanwhile, the Random Forest "
        "three-class diagnostic classifier achieves 85.7% CV and 90.0% hold-out accuracy (Fig. 3), with per-class CV "
        "recall of 93.2% (Progressive hardening), 80.0% (Axial barreling), and 70.8% (Global buckling; missing 29.2% of "
        "buckling cases), motivating the use of continuous sway-GPR constraints during optimization."
    )

    add_figure(
        doc, FIG_DIR / "fig1_doe_overview.png",
        "**Fig. 1.** (a) Non-circular kinematic failure-mode phase map in the (H_{0}/D_{b}, α) plane (marker size ∝ β); "
        "(b) SEA–CFE performance landscape colored by P_{init} across N = 98 converged Abaqus/Standard runs.",
    )
    add_figure(
        doc, FIG_DIR / "fig_p0_eta_and_lc.png",
        "**Fig. 2.** (a) Normalized efficiency η = SEA/SEA_{hom} overlaid with the closed-form buckling boundary Eq. (7) "
        "(β = 0.70 slice; 95.9% LOO accuracy); (b) Direct-GPR learning curve on the 20-point post-selection hold-out set "
        "for N = 30 to 98.",
    )
    add_figure(
        doc, FIG_DIR / "fig4_failure_mode_cm.png",
        "**Fig. 3.** Confusion matrix for the non-circular Random Forest failure-mode classifier (5-fold CV accuracy = 85.7%, "
        "Macro-F1 = 0.825; hold-out accuracy = 90.0%; Global_Buckling recall = 70.8%).",
        width_in=4.3,
    )

    add_heading(doc, "4.2. Constitutive Softening Transition, 2D Axisymmetric Decoupling, and Full-Field PEEQ Mechanics", level=2)
    add_body_p(
        doc,
        "To resolve why hollow tapering raises equal-mass, equal-height SEA on the softening PLA card (+3.3% tied implicit "
        "C3D8 base and fine-mesh, +3.4% Explicit QS) while dropping to +0.8% under re-hardening and +1.4% under flat EPP "
        "(Table 3), we paired 3D C3D8 sweeps across eight softening "
        "indices s ∈ [−0.20, +0.60] (Eq. 4) with 16 zero-sway 2D axisymmetric CAX4 controls (ALLSD ≤ 0.25%, exact energy "
        "closure Σ W(PEEQ_{i})V_{i} / ALLPD = 0.995–1.004 across all 16 runs). Table 4, Fig. 4, and Fig. 7 reveal a clear "
        "axisymmetric–3D distinction rather than a single universal threshold: in pure 2D axisymmetry (zero sway), the "
        "hollow-taper SEA advantage **changes sign between s = 0.15 (−1.0%) and s = 0.30 (+0.3%)** (linear interpolation "
        "~0.27–0.28), then yields an intrinsic axisymmetric hollow-taper gain of **+1.6% (at s = 0.38), +2.5% (s = 0.46), "
        "+3.0% (s = 0.52), and +3.5% (s = 0.60)**. In contrast, 3D C3D8 exhibits no single crossover, maintaining +1.2% to "
        "+1.4% at s ≤ 0.15, dropping to **−0.6% at s = 0.30** (a **−0.9 percentage-point** 3D-minus-2D differential where "
        "solid lateral sway shifts deformation relative to axisymmetry), and rising to **+3.2% (s = 0.38) and +5.0–5.8% "
        "(s = 0.46–0.60)**. Defining the **3D-minus-2D model differential** at each softening level as ΔSEA_{3D}(s) − "
        "ΔSEA_{2D}(s) (each normalized by its matched equal-height solid control), 3D C3D8 exhibits a +2.2 to +2.7 "
        "percentage-point baseline offset at s ≤ 0.15 even when solid sway is modest (0.28–1.17 mm), a −0.9 percentage-point "
        "dip at s = 0.30, and +1.5 to +3.3 percentage points for s ≥ 0.38; hence this differential reflects combined 3D "
        "lateral sway, element discretization, contact, and end-tie versus encastre differences rather than pure sway suppression."
    )
    add_body_p(
        doc,
        "EVOL-weighted equivalent plastic strain (PEEQ) fields and deformed meridian cross-section contours at s = 0.46 "
        "(Fig. 5 and Fig. 6) illustrate the softening-driven localization shift under unregularized J_{2} plasticity "
        "(which remains inherently mesh-dependent at large local strains), while a two-level 2D mesh sensitivity check—comparing "
        "the 1× base mesh (4–6 radial × 18 axial elements, ~1.25 mm) against the 3× refined mesh (12–18 × 54–60 elements, "
        "~0.40 mm; 3 intermediate 2× runs of 8–12 × 36 elements diverged under default stabilization 1.5 × 10^{−4} due to "
        "localized bore-lip distortion)—yields +0.04% (s = 0.30), +1.93% (s = 0.46), and +3.39% (s = 0.60). To verify that "
        "this 2D sign change is not an unphysical bore-closure artifact, we ran 8 additional 3× refined 2D CAX4 models with "
        "inner-bore self-contact and an analytical rigid centerline stopper at r = 0 (Table 1; 8/8 converged, 100% "
        "stroke): at s = 0.30 (+0.08%, PEEQ 0.574 vs. 0.557, r_{i,min} = 0.83 mm) and s = 0.38 (+1.33%, PEEQ 0.595 vs. "
        "0.561, r_{i,min} = 0.34 mm), the bore never contacts the centerline yet the positive SEA gain is already established; "
        "at s = 0.46 (+1.96%, PEEQ 0.623 vs. 0.575) and s = 0.60 (+3.87%, PEEQ 0.688 vs. 0.621), enforcing physically "
        "admissible centerline contact (r_{i,min} = 0.00 mm, zero penetration) preserves and slightly strengthens the intrinsic "
        "SEA gain. The calculated Jensen-type softening penalty W(mean PEEQ) − mean[W(PEEQ)] is slightly larger in the "
        "hollow-taper configuration (7.00% vs. 6.13% at s = 0.46 on the 3× mesh); nevertheless, its higher EVOL-weighted "
        "mean PEEQ produces greater integrated plastic dissipation within the present constitutive model. Within the tested "
        "equal-mass design space, the 2D 2×2 factorial (Fig. 8) separating Pure Taper (Solid_Taper, α = 0.888, β = 1.0) from "
        "Pure Bore (Hollow_Cyl, α = 1.0, β = 0.808) shows that **tapering drives ~95% of the intrinsic 2D SEA gain for "
        "s ≥ 0.46** (changing sign between s = 0 and 0.30 and reaching +2.40% vs. +2.50% combined at s = 0.46, and +3.44% vs. "
        "+3.48% at s = 0.60), whereas the bore alone yields −1.05% (s = 0.30), −0.03% (s = 0.46), and +0.88% (s = 0.60, "
        "with a −0.8 percentage-point negative interaction). Extending this 2×2 factorial to 3D C3D8 at s = 0.46 and 0.60 "
        "(Table 5) confirms that pure tapering drives both the equal-mass SEA gain (+5.8% and +5.2%) and 13–15× 3D sway "
        "reduction (14× at s = 0.46 and 10× at s = 0.60 for the combined hollow taper), whereas the bore alone cuts cylinder "
        "sway 2.2–4.9× (to 0.60 mm) while slightly lowering equal-mass SEA (−1.0% at s = 0.46; −3.2% at s = 0.60; bore mass "
        "savings only arise when geometry is not constrained to equal mass). Note also that the 3D-minus-2D model differential "
        "depends on end boundary condition (under untied ends at μ = 0.20, solid sway is only 0.17 mm yet the hollow taper "
        "still wins by +5.4%; a 2D untied-end model was not run)."
    )

    # Table 4: Complete 8-Level 2D CAX4 & 3D C3D8 Dose-Response (Equal-Height Control!)
    add_table_block(
        doc,
        "**Table 4.** Complete softening dose–response (8 levels of softening index s in Eq. 4) comparing Hollow Taper "
        "against the Equal-Height Solid Control (both 2.845 g, H_{0} = 22.8 mm) in 2D CAX4 (zero sway, EVOL-weighted "
        "PEEQ, energy closure 0.995–1.004) and 3D C3D8.",
        ["s", "2D Solid / Hollow SEA", "2D ΔSEA (%)", "3D Solid / Hollow SEA", "3D ΔSEA (%)", "2D EVOL PEEQ (S / H)", "3D Sway (S / H mm)"],
        [
            ["−0.20", "26.25 / 25.93", "−1.2%", "25.98 / 26.29", "+1.2%", "0.537 / 0.530", "0.28 / 0.21"],
            ["0.00", "23.53 / 23.23", "−1.3%", "23.34 / 23.66", "+1.4%", "0.544 / 0.536", "0.53 / 0.23"],
            ["+0.15", "21.40 / 21.19", "−1.0%", "21.74 / 22.00", "+1.2%", "0.549 / 0.543", "1.17 / 0.16"],
            ["+0.30", "19.18 / 19.23", "+0.3%", "19.72 / 19.60", "−0.6%", "0.554 / 0.556", "1.68 / 0.08"],
            ["+0.38", "17.91 / 18.20", "+1.6%", "18.08 / 18.65", "+3.2%", "0.558 / 0.570", "1.66 / 0.08"],
            ["+0.46", "16.73 / 17.14", "**+2.5%**", "16.68 / 17.64", "**+5.8%**", "0.568 / **0.588**", "1.33 / **0.10**"],
            ["+0.52", "15.84 / 16.32", "**+3.0%**", "15.88 / 16.80", "**+5.8%**", "0.582 / **0.604**", "1.11 / **0.12**"],
            ["+0.60", "14.68 / 15.19", "**+3.5%**", "15.03 / 15.78", "**+5.0%**", "0.601 / **0.634**", "2.91 / **0.29**"],
        ],
        note_text="Note: On the baseline PLA card itself, equal-height 3D C3D8 gain is +3.3% (17.99 vs. 17.42 kJ/kg) and "
                  "Explicit QS gain is +3.4% (18.09 vs. 17.50 kJ/kg). Self-contact-enabled 3× refined 2D CAX4 checks "
                  "yield +0.08% (s = 0.30, open bore), +1.33% (s = 0.38, open bore), +1.96% (s = 0.46), and +3.87% (s = 0.60).",
    )

    # Table 5: Dedicated 3D 2×2 Factorial Table
    add_table_block(
        doc,
        "**Table 5.** 3D C3D8 2×2 equal-mass factorial (mass = 2.845 g, H_{0} = 22.8 mm) isolating Pure Taper "
        "(α = 0.888, β = 1.0) and Pure Bore (α = 1.0, β = 0.808) from Combined Hollow Taper at s = 0.46 and 0.60.",
        ["Softening s", "Geometry", "SEA (kJ/kg)", "ΔSEA vs Solid_Cyl", "CFE (−)", "3D Sway (mm)", "Sway Reduction"],
        [
            ["0.46", "Solid_Cyl (α=1.0, β=1.0)", "16.68", "0.0%", "0.814", "1.33", "1.0×"],
            ["0.46", "Hollow_Cyl (Pure Bore)", "16.51", "−1.0%", "0.863", "0.60", "2.2×"],
            ["0.46", "Solid_Taper (Pure Taper)", "17.65", "**+5.8%**", "0.819", "0.09", "**15×**"],
            ["0.46", "Hollow_Taper (Combined)", "17.64", "**+5.8%**", "0.827", "0.10", "**14×**"],
            ["0.60", "Solid_Cyl (α=1.0, β=1.0)", "15.03", "0.0%", "0.785", "2.91", "1.0×"],
            ["0.60", "Hollow_Cyl (Pure Bore)", "14.55", "−3.2%", "0.760", "0.60", "4.9×"],
            ["0.60", "Solid_Taper (Pure Taper)", "15.81", "**+5.2%**", "0.825", "0.23", "**13×**"],
            ["0.60", "Hollow_Taper (Combined)", "15.78", "**+5.0%**", "0.850", "0.29", "**10×**"],
        ],
    )

    add_figure(
        doc, FIG_DIR / "fig9_softening_dose_response.png",
        "**Fig. 4.** Softening dose–response: (a) normalized efficiency η = SEA/SEA_{hom}(s) versus softening index s "
        "for three equal-mass geometries; (b) equal-mass 3D SEA gain relative to both H_{0} = 20 mm and H_{0} = 22.8 mm solid controls.",
    )
    add_figure(
        doc, FIG_DIR / "fig10_peeq_field_mechanics.png",
        "**Fig. 5.** Element-count-weighted 3D C3D8 PEEQ profiles at s = 0.46 (ε_{nom} = 0.45; equal weight per element "
        "centroid within each axial Z-slice, independent of element volume): (a) axial slice-averaged PEEQ along z/H_{0} "
        "showing upper-wall plastic-hinge activation; (b) element-count PEEQ histograms (see Table 4 for exact "
        "EVOL-weighted 2D CAX4 means: 0.568 solid vs. 0.588 hollow; 0.578 vs. 0.591 on the 3× mesh).",
    )
    add_figure(
        doc, FIG_DIR / "fig12_deformed_peeq_contours.png",
        "**Fig. 6.** Deformed meridian cross-section PEEQ contour evolution (2D CAX4, s = 0.46) at ε_{nom} ≈ 0.13, 0.30, "
        "and 0.45 for the equal-height solid control (top) versus the hollow tapered pin (bottom).",
    )
    add_figure(
        doc, FIG_DIR / "fig13_sway_decoupling.png",
        "**Fig. 7.** Axisymmetric versus 3D comparison across constitutive softening index s ∈ [−0.20, +0.60] (Eq. 4): "
        "(a) pure 2D CAX4 axisymmetric difference versus 3D C3D8 difference (shaded 3D-minus-2D differential, dipping to "
        "−0.9 percentage points at s = 0.30); (b) 2D sign-change region (0.15 < s < 0.30) in EVOL-weighted mean PEEQ and 2D ΔSEA.",
    )
    add_figure(
        doc, FIG_DIR / "fig14_taper_bore_factorial.png",
        "**Fig. 8.** 2D CAX4 2×2 equal-mass factorial separating Pure Taper (α = 0.888, β = 1.0; sign change between "
        "s = 0 and 0.30) from Pure Bore (α = 1.0, β = 0.808; −1.05% to +0.88%) and Combined Hollow Taper (H_{0} = 22.8 mm).",
    )

    add_heading(doc, "4.3. Surrogate Benchmarking, Learning Curve, and Regime Diagnostics", level=2)
    add_body_p(
        doc,
        "Across repeated 5-fold CV on the N = 90 DoE (Fig. 9, top row)—where Direct GPR achieved R^{2} = 0.9990 (P_{init}), "
        "0.9892 (EA), 0.5981 (SEA vs. 0.5932 for RBF-SVR, 0.5335 RF, and 0.4795 XGBoost), and 0.7409 (CFE)—and on the "
        "20-point post-selection hold-out dataset (Table 6; Fig. 9, bottom row; Fig. 10; note that the hold-out set also "
        "informed choosing Direct over Physics-Informed GPR), Direct Matérn-5/2 GPR delivered strong overall accuracy and "
        "uncertainty quantification across all four primary outputs and both constraint surrogates (RBF-SVR matched EA "
        "within 0.0003 R^{2} and RF matched SEA within 0.0003 R^{2}, whereas Direct GPR led CFE by +0.046 R^{2} over "
        "RBF-SVR). On this post-selection hold-out set, Direct GPR achieved R^{2} = 0.9999 (0.17% MAPE; mean 95% PI "
        "half-width ±0.017 kN) for P_{init}—reflecting the near-analytic scaling P_{init} = κ σ_{y} A_{min} with triaxial "
        "constraint factor κ = 1.137 ± 0.09 (range 1.012–1.451)—R^{2} = 0.9937 (2.71% MAPE; ±2.87 J) for EA, "
        "R^{2} = 0.8334 (bootstrap 95% CI [0.48, 0.90], 2.54% MAPE, 95.0% PI coverage at ±0.98 kJ/kg mean half-width) for "
        "SEA, and R^{2} = 0.7924 (95% CI [0.48, 0.93], 3.15% MAPE, 95.0% PI coverage at ±0.054 mean half-width) for CFE, "
        "alongside constraint-surrogate hold-out R^{2} = 0.9662 (RMSE = 0.360 kN, 6.35% MAPE, 75.0% PI coverage at "
        "±0.502 kN half-width) for P_{peak} and R^{2} = 0.7547 (RMSE = 0.098, 80.0% PI coverage at ±0.098 half-width) for "
        "sway ratio s_{x}/D_{b} (indicating moderate constraint variance and explaining the 75–80% PI calibration). The "
        "learning curve (Fig. 2b) shows EA accuracy stabilizing by N = 70 while SEA and CFE stabilize between N = 70 and "
        "N = 90; unconstrained max-variance active-learning (AL) infill (N = 90 → 98) produced a mixed hold-out effect "
        "(+0.020 SEA R^{2}, −0.047 CFE R^{2}). Regime-stratified 10-fold diagnostics (N = 98) reveal that GPR MAE in "
        "Global buckling (SEA: 0.723 kJ/kg; CFE: 0.054) is roughly double that in Axial barreling (0.502; 0.027) and "
        "Progressive hardening (0.409; 0.025), reflecting stationary-kernel smoothing across the buckling bifurcation. "
        "Compared with recent FDM tapered-tube studies that fitted second-order polynomial response surfaces to 17–18 "
        "experimental runs without hold-out validation, equal-mass constraints, or peak-force limits [43], the present "
        "287-run framework explicitly quantifies out-of-sample Kriging uncertainty and isolates regime-dependent "
        "prediction error."
    )

    # Table 6: Hold-Out Benchmark (all 4 models + constraints + PI)
    add_table_block(
        doc,
        "**Table 6.** Post-selection hold-out surrogate performance (N_{test} = 20, excluded from training/infill) across "
        "all four benchmarked regressors, Physics-Informed ratio baselines, and both NSGA-II constraint surrogates.",
        ["Training Set", "Formulation", "Target", "Hold-Out R^{2} [95% CI]", "RMSE", "MAPE (%)", "95% PI Cov."],
        [
            ["AL_NoLeak (N=98)", "Direct GPR", "P_{init} (kN)", "0.9999 [1.00, 1.00]", "0.0135", "0.17", "90.0%"],
            ["AL_NoLeak (N=98)", "RBF-SVR / XGB / RF", "P_{init} (kN)", "0.9990 / 0.9534 / 0.9418", "0.056 / 0.383 / 0.428", "1.63 / 6.74 / 9.05", "—"],
            ["AL_NoLeak (N=98)", "Direct GPR", "EA (J)", "0.9937 [0.98, 1.00]", "1.9916", "2.71", "80.0%"],
            ["AL_NoLeak (N=98)", "RBF-SVR / XGB / RF", "EA (J)", "0.9940 / 0.9565 / 0.9091", "1.956 / 5.253 / 7.596", "3.06 / 6.60 / 10.69", "—"],
            ["Initial LHS (N=90)", "Direct GPR", "SEA (kJ/kg)", "0.8132", "0.5247", "2.37", "90.0%"],
            ["AL_NoLeak (N=98)", "Direct GPR", "SEA (kJ/kg)", "0.8334 [0.48, 0.90]", "0.4955", "2.54", "95.0%"],
            ["AL_NoLeak (N=98)", "RBF-SVR / XGB / RF", "SEA (kJ/kg)", "0.8137 / 0.7504 / 0.8337", "0.524 / 0.607 / 0.495", "2.61 / 2.71 / 2.26", "—"],
            ["AL_NoLeak (N=98)", "Physics-Informed (EA/m)", "SEA (kJ/kg)", "0.7573", "0.5980", "2.71", "80.0%"],
            ["Initial LHS (N=90)", "Direct GPR", "CFE (−)", "0.8393", "0.0308", "2.97", "85.0%"],
            ["AL_NoLeak (N=98)", "Direct GPR", "CFE (−)", "0.7924 [0.48, 0.93]", "0.0350", "3.15", "95.0%"],
            ["AL_NoLeak (N=98)", "RBF-SVR / XGB / RF", "CFE (−)", "0.7463 / 0.6958 / 0.7274", "0.039 / 0.042 / 0.040", "3.27 / 3.96 / 3.68", "—"],
            ["AL_NoLeak (N=98)", "Physics-Informed Ratio", "CFE (−)", "0.7159", "0.0409", "4.06", "100.0%"],
            ["AL_NoLeak (N=98)", "Constraint Direct GPR", "P_{peak} (kN)", "0.9662", "0.3603", "6.35", "75.0%"],
            ["AL_NoLeak (N=98)", "Constraint Direct GPR", "Sway ratio (−)", "0.7547", "0.0983", "— (near 0)", "80.0%"],
        ],
    )

    add_figure(
        doc, FIG_DIR / "fig2_surrogate_comparison.png",
        "**Fig. 9.** Top: 4-model repeated 5-fold CV R^{2} comparison (Direct Matérn-5/2 GPR, RBF-SVR, XGBoost, and "
        "Random Forest; N = 90). Bottom: Direct-GPR parity plots on the "
        "20-point hold-out test set with ±95% prediction interval bars and 2,000-sample bootstrap 95% CIs on R^{2}.",
    )
    add_figure(
        doc, FIG_DIR / "fig7_active_learning_gain.png",
        "**Fig. 10.** Hold-out test comparison of Direct GPR (N = 90), Direct GPR (N = 98 AL), and Physics-Informed GPR "
        "(N = 98 AL) showing neutral AL effect and superiority of Direct GPR over ratio surrogates.",
    )

    add_heading(doc, "4.4. Unified GPR Sensitivity Analysis (Sobol and KernelSHAP)", level=2)
    add_body_p(
        doc,
        "Fig. 11 presents unified Direct-GPR KernelSHAP and Sobol indices (Table 7). P_{init} is additively controlled by α "
        "(S_{1} = 0.483, S_{T} = 0.526) and D_{b} (0.347 / 0.390), matching A_{min} ∝ (α D_{b})^{2}. SEA exhibits large "
        "interaction gaps (S_{T} − S_{1} = 0.149 for H_{0}, 0.121 for D_{b}), indicating substantial higher-order "
        "interactions involving H_{0} and D_{b} (consistent with, though not uniquely proving via S_{T} − S_{1} alone, "
        "coupled slenderness H_{0}/D_{b} effects near the buckling boundary). CFE is dominated by "
        "α (S_{1} = 0.673, S_{T} = 0.794) because steeper tapers raise end-of-stroke P_{peak} at ε = 0.45."
    )

    # Table 7: Sobol Indices (Exact Direct-GPR indices matching Fig. 11)
    add_table_block(
        doc,
        "**Table 7.** Global first-order (S_{1}) and total-effect (S_{T}) Sobol indices on the winning Direct Matérn-5/2 GPR surrogate.",
        ["Metric", "D_{b} (S_{1} / S_{T})", "α (S_{1} / S_{T})", "H_{0} (S_{1} / S_{T})", "β (S_{1} / S_{T})"],
        [
            ["P_{init} (kN)", "0.347 / 0.390", "**0.483 / 0.526**", "0.002 / 0.002", "0.116 / 0.135"],
            ["EA (J)", "**0.418 / 0.481**", "0.154 / 0.180", "0.227 / 0.275", "0.120 / 0.144"],
            ["SEA (kJ/kg)", "0.201 / 0.322", "0.201 / 0.223", "**0.373 / 0.523**", "0.068 / 0.105"],
            ["CFE (−)", "0.021 / 0.144", "**0.673 / 0.794**", "0.085 / 0.254", "0.052 / 0.066"],
        ],
    )
    add_figure(
        doc, FIG_DIR / "fig3_shap_analysis.png",
        "**Fig. 11.** Unified GPR interpretability: (top) KernelSHAP beeswarm plots and (bottom) Sobol S_{1} and S_{T} "
        "sensitivity indices across all four crashworthiness outputs.",
    )

    add_heading(doc, "4.5. True P_{peak}-Constrained Mass-Capped Robust NSGA-II Verification and Equal-Height Controls", level=2)
    add_body_p(
        doc,
        "Fig. 12, Fig. 13, and Table 8 present the mass-capped (m ≤ 2.845 g, H_{0} ∈ [16, 24] mm, i.e., ±20% around the "
        "20 mm reference height, H_{0}/D_{b} ≤ 2.15) Direct-GPR Pareto front and direct Abaqus verification enforcing the "
        "**true stroke-peak force constraint** μ_{Ppeak} + 2σ_{Ppeak} ≤ 6.50 kN (below the H_{0} = 20 mm baseline's 6.514 kN "
        "peak). All three verified optima strictly satisfy P_{peak} ≤ 6.08 kN (5.60–6.08 kN), deform stably (sway ≤ 0.08 mm), "
        "and match Direct-GPR predictions within 0.20–1.98% on SEA and 0.52–1.53% on CFE (|GPR − FEA|/FEA × 100%; ML vs. FEA "
        "pairs are listed explicitly in Table 8). Note that Ppeak-MaxSEA sits active at the upper height bound "
        "(H_{0} = 23.99 mm). Comparing each optimum against its dedicated equal-mass, equal-height solid cylinder control "
        "isolates geometry effects relative to those specific matched controls (without implying universal dominance across "
        "all metrics): Ppeak-MaxSEA (2.845 g, H_{0} = 23.99 mm) beats its matched control by **+3.7% SEA** (17.92 vs. "
        "17.28 kJ/kg; CFE 0.807 vs. 0.806) while cutting sway 39× (0.08 vs. 3.10 mm, reflecting buckling-prone tall solid "
        "sway), and Ppeak-Knee (2.236 g, H_{0} = 17.60 mm) beats its matched control by **+4.8% SEA** (17.74 vs. 16.93 kJ/kg) "
        "at the cost of lower CFE (0.824 vs. 0.880 control), whereas the 26%-lighter Ppeak-MaxCFE (2.115 g, H_{0} = 16.00 mm) "
        "trades −2.6% SEA against its matched control (16.54 vs. 16.99 kJ/kg) with CFE = 0.867 (slightly below its control's "
        "0.875) and P_{peak} = 5.601 kN. Importantly, while all three optima cut P_{peak} by 6.7–14.0% relative to the "
        "H_{0} = 20 mm solid baseline (6.514 kN), against their own equal-height solid controls P_{peak} is higher on "
        "Ppeak-MaxSEA (+3.5%) and Ppeak-Knee (+11.9%) and lower only on Ppeak-MaxCFE (−1.8%; Table 8). Across 5 seeds, "
        "mass-capped robust NSGA-II hypervolume (25,200 evaluations/seed; HV = 0.7851 ± 0.0125 at fixed reference point "
        "(−14.0, −0.65)) [37] modestly exceeds the equal-budget 5-seed 25,200-evaluation uniform random-search benchmark "
        "(HV = 0.7748 ± 0.0066 across 9,452 feasible points/seed)—reflecting the smooth, compact 4D feasible front—while "
        "deterministic (μ-only) optimization yields HV = 0.8417 (a 6.7% hypervolume price of 2σ upper-confidence constraints)."
    )

    # Table 8: True P_peak <= 6.50 kN Mass-Capped Verification WITH Matched Equal-Height Solid Controls!
    add_table_block(
        doc,
        "**Table 8.** Direct Abaqus/Standard verification of true P_{peak}-constrained (≤ 6.50 kN) mass-capped Direct-GPR "
        "optima alongside Direct-GPR predictions and their dedicated equal-mass, equal-height solid cylinder controls.",
        ["Design", "(D_{b}, α, H_{0}, β)", "Mass (g)", "SEA: Opt / Ctrl (Δ)", "CFE: Opt / Ctrl", "P_{peak}: Opt / Ctrl (kN)", "Sway: Opt / Ctrl (mm)"],
        [
            ["Solid Baseline", "(12.12, 1.000, 20.00, 1.000)", "2.845", "17.00 / —", "0.825 / —", "6.514 / —", "0.69 / —"],
            ["Ppeak-MaxSEA", "(12.77, 0.835, 23.99, 0.668)", "2.845", "**17.92** / 17.28 (**+3.7%**)", "0.807 / 0.806", "5.849 / 5.652", "**0.08** / 3.10"],
            ["Ppeak-Knee", "(12.14, 0.924, 17.60, 0.803)", "2.236", "**17.74** / 16.93 (**+4.8%**)", "0.824 / 0.880", "6.077 / 5.429", "**0.05** / 0.34"],
            ["Ppeak-MaxCFE", "(14.40, 0.960, 16.00, 0.439)", "2.115", "16.54 / 16.99 (−2.6%)", "0.867 / 0.875", "5.601 / 5.704", "**0.02** / 0.15"],
        ],
        note_text="Note: Corresponding Direct-GPR predictions (SEA [kJ/kg] / CFE / P_{peak} [kN]) are 18.02 / 0.803 / 5.811 "
                  "(Ppeak-MaxSEA, 0.53% SEA error), 17.70 / 0.830 / 5.976 (Ppeak-Knee, 0.20% error), and 16.86 / 0.854 / 5.904 "
                  "(Ppeak-MaxCFE, 1.98% error). All three satisfy P_{peak} ≤ 6.50 kN (6.7–14.0% below the H_{0} = 20 mm solid "
                  "baseline), whereas P_{peak} exceeds matched controls on Ppeak-MaxSEA (+3.5%) and Ppeak-Knee (+11.9%), and "
                  "Ppeak-Knee CFE (0.824) trails its control (0.880).",
    )

    add_figure(
        doc, FIG_DIR / "fig5_pareto_front.png",
        "**Fig. 12.** Mass-capped (m ≤ 2.845 g) Direct-GPR Pareto front with Abaqus verification arrows, solid baseline, "
        "and equal-mass/equal-height solid control.",
    )
    add_figure(
        doc, FIG_DIR / "fig6_verification_curves.png",
        "**Fig. 13.** (a) Mass-capped Abaqus/Standard force–strain curves and (b) verified SEA and CFE against equal-height controls.",
    )

    add_heading(doc, "4.6. Robustness Under Bidirectional Oblique Platen Tilt and Untied End Friction", level=2)
    add_body_p(
        doc,
        "Robustness is evaluated in two separate analyses—tied-end oblique platen tilt (±5° at μ = 0.20) and untied "
        "frictional end sliding (μ = 0.10–0.30 at 0° tilt). Fig. 14 evaluates equal-mass performance under +2° and +5° "
        "top-platen tilt (tied ends), supplemented by an opposite-azimuth −5° check (Table 3). Under +5° tilt, "
        "SEA degrades slightly in both solid cylinders (17.00 → 16.89 kJ/kg for H_{0} = 20 mm; 17.42 → 17.03 kJ/kg for "
        "H_{0} = 22.8 mm), whereas the hollow tapered pin yields 18.19 kJ/kg (+6.8% over the tilted equal-height "
        "solid control; note that +1.1% over untilted 17.99 kJ/kg lies inside numerical uncertainty, and imposed platen tilt "
        "introduces rigid shear into centroidal sway); under opposite-azimuth −5° tilt (Table 3), the hollow taper retains "
        "+3.0% SEA (17.97 vs. 17.44 kJ/kg) and 5.6× lower sway (0.54 vs. 3.02 mm). In the separate **untied frictional "
        "end-contact** study (μ = 0.10, 0.20, 0.30; Table 3, Section 2.3), free radial end sliding raises SEA across all "
        "geometries at μ = 0.10–0.20, yet the hollow tapered pin consistently outperforms the equal-height solid control "
        "(+2.2% at μ = 0.10: 18.77 vs. 18.37 kJ/kg; +5.4% at μ = 0.20: 18.79 vs. 17.83 kJ/kg; +2.9% at μ = 0.30: 17.62 vs. "
        "17.13 kJ/kg with sway 0.09 vs. 1.53 mm)."
    )
    add_figure(
        doc, FIG_DIR / "fig11_oblique_robustness.png",
        "**Fig. 14.** Oblique-loading robustness (equal mass, 2.845 g, tied ends): (a) SEA retention and (b) centroidal "
        "lateral sway under 0°, 2°, and 5° top-platen tilt.",
    )

    add_heading(doc, "4.7. Equal-Mass Multi-Material Transferability and Material-Index Collapse", level=2)
    add_body_p(
        doc,
        "Fig. 15 compares equal-mass solid cylinders (H_{0} = 20 mm, 2.845 g) against the equal-mass hollow tapered pin "
        "(H_{0} = 19.72 mm, 2.836 g) across six polymer and short-fiber composite grades (Table 2; 100% Axial_Barreling). "
        "Absolute SEA reaches 31.6 kJ/kg in PLA/Carbon and 24.9 kJ/kg in PP/Glass. Adopting yield-stress-based specific-energy "
        "normalization σ_{y}/ρ (Fig. 15b, acknowledging that cross-material SEA ratios depend on the chosen constitutive "
        "index and hardening/softening behavior) is directly consistent with the homogeneous compression reference "
        "SEA_{hom} = (σ_{y}/ρ) ln[1/(1 − 0.45)] ≈ 0.598 σ_{y}/ρ (Eq. 3): all five EPP materials collapse onto "
        "SEA/(σ_{y}/ρ) ≈ 0.55–0.58—representing 92–97% of 0.598 σ_{y}/ρ—leaving only ~1–2% geometric headroom between solid "
        "and hollow pins, whereas strain-softening neat PLA sits lower (~0.40 → 0.424, where the +5.1% gain from 17.00 to "
        "17.87 kJ/kg vs. the H_{0} = 20 mm baseline combines aspect-ratio and taper effects, compared to +3.3% at equal height). "
        "As an external experimental benchmark, Saber et al. [43] reported SEA = 32.09 ± 0.19 kJ/kg (CFE = 0.745 ± 0.034) "
        "for their thickest tapered FDM PLA-CF tube (T3A7.5C) and 17.02–21.08 kJ/kg for thicker tapered PLA+ tubes, "
        "closely aligning in magnitude with our equal-mass PLA/Carbon (31.6 kJ/kg) and neat PLA (17.0–18.8 kJ/kg) FEA "
        "predictions despite differences in D/t and crush stroke."
    )
    add_figure(
        doc, FIG_DIR / "fig8_multimaterial_synergy.png",
        "**Fig. 15.** (a) Equal-mass SEA transferability across six polymer/composite grades; (b) dimensionless "
        "material-index collapse SEA/(σ_{y}/ρ) ≈ 0.55–0.58 for EPP grades versus strain-softening neat PLA (+5.1% on Opt. Knee vs. H_{0}=20 mm).",
    )

    # =========================================================================
    # SECTION 5: ENGINEERING DESIGN GUIDELINES & LIMITATIONS
    # =========================================================================
    add_heading(doc, "5. Engineering Design Guidelines and Scope Limitations", level=1)
    add_body_p(
        doc,
        "Synthesizing all 287 simulations yields four conditional design guidelines for the investigated PLA constitutive "
        "model and 4D design domain: (1) **Buckling avoidance:** enforce the empirical logistic boundary Eq. (7) fitted "
        "to the baseline PLA card, 10.00 ln(H_{0}/D_{b}) + 4.12 α + 3.63 β < 15.67 (95.9% LOO classification accuracy within "
        "the sampled PLA design space), to avoid global sway (recommended over the coarser 85.7%-accurate λ_{eff} scaling); "
        "(2) **Constitutive selection of geometry:** apply moderate hollow tapering (α ≈ 0.83–0.92, β ≈ 0.67–0.85) "
        "specifically to strain-softening polymers well above the 2D sign-change transition (s ≥ 0.38, beyond 0.15 < s < 0.30, "
        "Eq. 4), where pure tapering drives intrinsic plastic-hinge SEA recovery and 13–15× 3D sway reduction (10–14× "
        "combined) while the bore independently cuts cylinder sway 2.2–4.9× (without raising equal-mass SEA); for EPP "
        "composites, maximize σ_{y}/ρ directly; (3) **Peak-force control:** constrain true stroke peak P_{peak} rather than "
        "P_{init} alone whenever α < 0.90 induces rising load curves; and (4) **Surrogate choice:** map the 4D inputs "
        "(D_{b}, α, H_{0}, β) directly to scalar outputs (SEA, CFE, P_{peak}, s_{x}/D_{b}) using z-standardized Direct "
        "Matérn-5/2 GPR (MLE-tuned with 8 restarts), enforcing μ + 2σ upper-confidence surrogate constraints alongside "
        "H_{0}/D_{b} ≤ 2.15 inside NSGA-II rather than ratio surrogates."
    )
    add_body_p(
        doc,
        "**Limitations:** This study is purely numerical under axial and ±5° oblique quasi-static compression up to "
        "45% nominal strain using J_{2} isotropic continuum plasticity; future physical validation should compress "
        "3D-printed equal-mass H_{0} = 22.8 mm solid versus hollow-tapered pins in softening PLA and EPP PP at 0° and ±5° "
        "platen tilt, benchmarking measured SEA and lateral sway against the FE predictions. "
        "FDM raster anisotropy [33], layer delamination, pressure-sensitive yielding, brittle fiber fracture, strain-rate "
        "hardening, 2D untied-end decoupling, and curvilinear/graded-wall profiles (left for future work) are not modeled, "
        "and the five non-PLA composite cards serve as a screening-level EPP transferability comparison."
    )

    # =========================================================================
    # SECTION 6: CONCLUSIONS
    # =========================================================================
    add_heading(doc, "6. Conclusions", level=1)
    for c_item in [
        "Across 287 headless Abaqus 2024 runs (279 converged across 3D C3D8, 2D CAX4 with and without inner-bore "
        "self-contact, untied friction, and Explicit QS, with C3D8R matching C3D8 within 0.03% SEA but unsuitable for "
        "quantitative CFE due to 17.9% hourglass-induced CFE loss), an empirical logistic classifier fitted to the PLA "
        "design space achieves 95.9% LOO accuracy (83.3% buckling sensitivity, 100% specificity).",
        "Decoupled 2D CAX4 controls (energy closure 0.995–1.004) and 3D C3D8 sweeps show that, in 2D axisymmetry, the "
        "hollow-taper SEA advantage changes sign between s = 0.15 (−1.0%) and 0.30 (+0.3%), whereas 3D C3D8 shows no "
        "single crossover (+1.2–1.4% for s ≤ 0.15, −0.6% with −0.9 pt 3D-minus-2D differential at s = 0.30, and +3.2–5.8% "
        "for s ≥ 0.38). Self-contact 3× refined 2D CAX4 checks confirm open-bore gains (+1.33% at s = 0.38, r_{i,min} = "
        "0.34 mm) and preserve +1.96% (s = 0.46) and +3.87% (s = 0.60) under centerline contact. On the baseline PLA card, "
        "matched equal-height controls give +3.3% (base and fine-mesh C3D8), +3.4% (Explicit QS), +0.8% (re-hardening), "
        "+1.4% (EPP), +2.2–5.4% (untied friction), and +3.0–6.8% (±5° tilt). Factorials confirm tapering drives ~95% of "
        "intrinsic SEA gain and 13–15× pure-taper sway drop (10–14× combined), while the bore cuts cylinder sway 2.2–4.9× "
        "without raising equal-mass SEA.",
        "Direct Matérn-5/2 GPR achieved strong overall post-selection hold-out performance (0.17–3.15% MAPE across primary "
        "outputs; constraint R^{2} = 0.966 for P_{peak} and 0.755 for sway ratio). Mass-capped P_{peak} ≤ 6.50 kN NSGA-II "
        "(25,200 evals/seed, HV = 0.785 ± 0.013 vs. 0.775 ± 0.007 equal-budget random search) achieves 0.20–1.98% FEA "
        "SEA error, delivering +3.7% and +4.8% SEA over matched equal-height solid controls on Ppeak-MaxSEA and Ppeak-Knee "
        "(with lower CFE 0.824 vs. 0.880 on Ppeak-Knee) while trading −2.6% SEA on 26%-lighter Ppeak-MaxCFE.",
        "Under untied frictional end contact (μ = 0.20) and ±5° bidirectional oblique tilt, the equal-mass hollow tapered "
        "pin retains +5.4% and +3.0–6.8% SEA over equal-height solid controls. Within six tested polymer/composite grades, "
        "EPP materials collapse onto SEA/(σ_{y}/ρ) ≈ 0.55–0.58—92–97% of the homogeneous reference 0.598 σ_{y}/ρ—confirming "
        "that in this compact thick-walled pin regime, geometric SEA gains are governed primarily by post-yield strain softening. "
        "Finally, all conclusions rest on isotropic J_{2} continuum plasticity without pressure sensitivity or interlayer fracture, "
        "requiring future experimental crushing validation on physical FDM pins.",
    ]:
        add_bullet_p(doc, c_item)

    # =========================================================================
    # DECLARATIONS
    # =========================================================================
    add_heading(doc, "CRediT authorship contribution statement", level=1)
    add_body_p(
        doc,
        "**Ali Rezanejad:** Conceptualization, Methodology, Software, Formal analysis, Investigation, Visualization, "
        "Writing – original draft, Writing – review & editing. **Ehsan Pedram:** Supervision, Conceptualization, "
        "Validation, Writing – review & editing."
    )
    add_heading(doc, "Declaration of competing interest", level=1)
    add_body_p(
        doc,
        "The authors declare that there are no known competing financial interests or personal relationships that could "
        "have appeared to influence the work reported in this paper."
    )
    add_heading(doc, "Declaration of generative AI and AI-assisted technologies in the writing process", level=1)
    add_body_p(
        doc,
        "During the preparation of this work, the authors used AI coding and editorial assistants to help refactor Python "
        "post-processing/plotting scripts and polish manuscript grammar and formatting. After using these tools, the authors "
        "independently executed and verified all Abaqus finite-element simulations, statistical analyses, references, and "
        "scientific conclusions, and take full responsibility for the content of the published article."
    )
    add_heading(doc, "Funding", level=1)
    add_body_p(
        doc,
        "This research did not receive any specific grant from funding agencies in the public, commercial, or "
        "not-for-profit sectors."
    )
    add_heading(doc, "Data availability", level=1)
    add_body_p(
        doc,
        "All headless Python meshing scripts (src/mesher.py), Abaqus input builders (src/inp_builder.py), surrogate "
        "modeling and NSGA-II scripts (src/), Python dependency manifest (requirements.txt), and extracted CSV/JSON "
        "simulation datasets for all 287 runs (results/) are publicly archived at "
        "https://github.com/alirezanejad-mech/PIN-ML-Surrogate (a versioned Zenodo archival release DOI will be minted "
        "upon publication)."
    )

    # =========================================================================
    # REFERENCES (42 Verified References)
    # =========================================================================
    add_heading(doc, "References", level=1)
    refs = [
        "[1] Jones, N. (2011). *Structural Impact* (2nd ed.). Cambridge University Press.",
        "[2] Lu, G., & Yu, T. X. (2003). *Energy Absorption of Structures and Materials*. Woodhead Publishing.",
        "[3] Baroutaji, A., Sajjia, M., & Olabi, A. G. (2017). On the crashworthiness performance of thin-walled energy absorbers: Recent advances and future developments. *Thin-Walled Structures*, 118, 137–163.",
        "[4] Abramowicz, W., & Jones, N. (1984). Dynamic axial crushing of circular tubes. *International Journal of Impact Engineering*, 2(3), 263–281.",
        "[5] Guillow, S. R., Lu, G., & Grzebieta, R. H. (2001). Quasi-static axial compression of thin-walled circular aluminium tubes. *International Journal of Mechanical Sciences*, 43(9), 2103–2123.",
        "[6] Reid, S. R., & Reddy, T. Y. (1986). Static and dynamic crushing of tapered sheet metal tubes of rectangular cross-section. *International Journal of Mechanical Sciences*, 28(9), 623–637.",
        "[7] Nagel, G. M., & Thambiratnam, D. P. (2004). A numerical study on the impact response and energy absorption of tapered thin-walled tubes. *International Journal of Mechanical Sciences*, 46(2), 201–216.",
        "[8] Nagel, G. M., & Thambiratnam, D. P. (2005). Computer simulation and energy absorption of tapered thin-walled rectangular tubes. *Thin-Walled Structures*, 43(8), 1225–1242.",
        "[9] Nagel, G. M., & Thambiratnam, D. P. (2006). Dynamic simulation and energy absorption of tapered thin-walled tubes under oblique impact loading. *International Journal of Impact Engineering*, 32(10), 1595–1620.",
        "[10] Ahmad, Z., & Thambiratnam, D. P. (2009). Dynamic computer simulation and energy absorption of foam-filled conical tubes under axial impact loading. *Computers & Structures*, 87(3–4), 186–197.",
        "[11] Sun, G., Li, G., Hou, S., Zhou, S., Li, W., & Li, Q. (2010). Crashworthiness design for functionally graded foam-filled thin-walled structures. *Materials Science and Engineering: A*, 527(7–8), 1911–1919.",
        "[12] Bates, S. R. G., Farrow, I. R., & Trask, R. S. (2016). 3D printed polyurethane honeycombs for repeated tailored energy absorption. *Materials & Design*, 112, 172–183.",
        "[13] Habib, F. N., Iovenitti, P., Masood, S. H., & Nikzad, M. (2018). Fabrication of polymeric lattice structures for optimum energy absorption using Multi Jet Fusion technology. *Materials & Design*, 155, 86–98.",
        "[14] Al-Ketan, O., Rowshan, R., & Abu Al-Rub, R. K. (2018). Topology-mechanical property relationship of 3D printed strut, skeletal, and sheet based periodic metallic cellular materials. *Additive Manufacturing*, 19, 167–183.",
        "[15] Li, T., Deng, Q., & Li, X. (2023). Energy absorption and deformation modes of several thin-walled tubes under dynamic compression. *Structures*, 54, 890–897. https://doi.org/10.1016/j.istruc.2023.05.099",
        "[16] Andrew, J. J., Schneider, J., Ubaid, J., Velmurugan, R., Gupta, N. K., & Kumar, S. (2021). Energy absorption characteristics of additive manufactured plate-lattices under low-velocity impact loading. *International Journal of Impact Engineering*, 149, 103768.",
        "[17] Song, Y., Li, Y., Song, W., Yee, K., Lee, K. Y., & Tagarielli, V. L. (2017). Measurements of the mechanical response of unidirectional 3D-printed PLA. *Materials & Design*, 123, 154–164. https://doi.org/10.1016/j.matdes.2017.03.051",
        "[18] Nazari, A. R., & Taheri, F. (2021). A parametric study into the influence of strain hardening slope on the stability and collapse responses of steel tubes under compressive loading. *Structures*, 33, 2152–2165. https://doi.org/10.1016/j.istruc.2021.05.029",
        "[19] Cao, M., Cui, T., Yue, Y., Li, C., Xue, G., & Jia, X. (2022). Investigation of carbon fiber on the tensile property of FDM-produced PLA specimen. *Polymers*, 14(23), 5230. https://doi.org/10.3390/polym14235230",
        "[20] Cao, M., Cui, T., Yue, Y., Li, C., Xue, G., & Jia, X. (2023). Preparation and characterization for the thermal stability and mechanical property of PLA and PLA/CF samples built by FFF approach. *Materials*, 16(14), 5023. https://doi.org/10.3390/ma16145023",
        "[21] Ismail, K. I., Pang, R., Ahmed, R., & Yap, T. C. (2023). Tensile properties of in situ 3D printed glass fiber-reinforced PLA. *Polymers*, 15(16), 3436. https://doi.org/10.3390/polym15163436",
        "[22] Pedram, E., Ahmadi, H., Kabiri, A., Ghalami-Choobar, M., Razmkhah, O., & Fellows, N. (2023). Energy absorption and collapse behavior of PP-based pin-reinforced composite sandwich panels under quasi-static flatwise compression loading. *Polymer Composites*, 44(6), 3139–3152. https://doi.org/10.1002/pc.27307",
        "[23] Junaedi, H., Baig, M., Dawood, A., Al-Bahkali, E. A., & Almajid, A. A. (2020). Mechanical and physical properties of short carbon fiber and nanofiller-reinforced polypropylene hybrid nanocomposites. *Polymers*, 12(12), 2851. https://doi.org/10.3390/polym12122851",
        "[24] McKay, M. D., Beckman, R. J., & Conover, W. J. (1979). A comparison of three methods for selecting values of input variables in the analysis of output from a computer code. *Technometrics*, 21(2), 239–245.",
        "[25] Rasmussen, C. E., & Williams, C. K. I. (2006). *Gaussian Processes for Machine Learning*. MIT Press.",
        "[26] Chen, T., & Guestrin, C. (2016). XGBoost: A scalable tree boosting system. *Proc. 22nd ACM SIGKDD*, 785–794.",
        "[27] Saltelli, A., et al. (2010). Variance based sensitivity analysis of model output. Design and estimator for the total sensitivity index. *Computer Physics Communications*, 181(2), 259–270.",
        "[28] Lundberg, S. M., & Lee, S. I. (2017). A unified approach to interpreting model predictions. *Advances in Neural Information Processing Systems (NeurIPS)*, 30.",
        "[29] Deb, K., Pratap, A., Agarwal, S., & Meyarivan, T. (2002). A fast and elitist multiobjective genetic algorithm: NSGA-II. *IEEE Transactions on Evolutionary Computation*, 6(2), 182–197.",
        "[30] Blank, J., & Deb, K. (2020). pymoo: Multi-objective optimization in Python. *IEEE Access*, 8, 89497–89509.",
        "[31] Boyce, M. C., Parks, D. M., & Argon, A. S. (1988). Large inelastic deformation of glassy polymers. Part I: Rate dependent constitutive model. *Mechanics of Materials*, 7(1), 15–33.",
        "[32] Shanley, F. R. (1947). Inelastic column theory. *Journal of the Aeronautical Sciences*, 14(5), 261–268.",
        "[33] Ahn, S. H., Montero, M., Odell, D., Roundy, S., & Wright, P. K. (2002). Anisotropic material properties of fused deposition modeling ABS. *Rapid Prototyping Journal*, 8(4), 248–257.",
        "[34] Jones, D. R., Schonlau, M., & Welch, W. J. (1998). Efficient global optimization of expensive black-box functions. *Journal of Global Optimization*, 13(4), 455–492.",
        "[35] Kennedy, M. C., & O'Hagan, A. (2001). Bayesian calibration of computer models. *Journal of the Royal Statistical Society: Series B*, 63(3), 425–464.",
        "[36] Sobol, I. M. (2001). Global sensitivity indices for nonlinear mathematical models and their Monte Carlo estimates. *Mathematics and Computers in Simulation*, 55(1–3), 271–280.",
        "[37] Zitzler, E., & Thiele, L. (1999). Multiobjective evolutionary algorithms: A comparative case study and the strength Pareto approach. *IEEE Transactions on Evolutionary Computation*, 3(4), 257–271.",
        "[38] Hao, N., Guan, P., Xue, Z., Zhang, X., & Wang, P. (2026). Compressive behavior and GPR-assisted optimization of bio-inspired variable-gradient helicoidal structures. *Structures*, 89, 112187. https://doi.org/10.1016/j.istruc.2026.112187",
        "[39] Niu, H., & Yang, G. (2025). Machine learning prediction and SHAP interpretation of axial compression performance in multi-cell corrugated tubes. *Structures*, 80, 109967. https://doi.org/10.1016/j.istruc.2025.109967",
        "[40] Guo, Z., Hu, J., & Kong, Z. (2025). On the crashworthiness of bionic fractal multi-cell tubes under axial and oblique loadings – Numerical study, theoretical predication and Optimization. *Structures*, 78, 109355. https://doi.org/10.1016/j.istruc.2025.109355",
        "[41] Zhang, Z., Chen, J., Fang, H., He, W., & Zhao, Y. (2025). Crushing behavior and optimization of multi-support reinforced fiber composite cylinders under lateral compression. *Structures*, 80, 109783. https://doi.org/10.1016/j.istruc.2025.109783",
        "[42] Tamimi, M. F., Soliman, M., Shojaeikhah, S., Abu Qamar, M. I., & Alshannaq, A. A. (2026). Reliability-based design of concrete-filled stainless-steel tubular columns using machine learning. *Structures*, 85, 111193. https://doi.org/10.1016/j.istruc.2026.111193",
        "[43] Saber, A., Güler, M. A., Acar, E., ElSayed, O. S., Aldallal, H., Alsadi, A., & Aldousari, Y. (2025). Crash performance of additively manufactured tapered tube crash boxes: Influence of material and geometric parameters. *Designs*, 9(3), 72. https://doi.org/10.3390/designs9030072",
        "[44] Becque, J. (2016). The application of plastic flow theory to inelastic column buckling. *International Journal of Mechanical Sciences*, 111–112, 116–124. https://doi.org/10.1016/j.ijmecsci.2016.04.005",
    ]
    for r in refs:
        add_reference(doc, r)

    DOC_PATH.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(DOC_PATH))
    print(f"Saved full-length Q1 manuscript -> {DOC_PATH}")
    verify_docx(DOC_PATH)


def verify_docx(path: Path):
    d = Document(str(path))
    omaths = d.element.xpath(".//m:oMath")
    drawings = d.element.xpath(".//w:drawing")
    words = sum(len(p.text.split()) for p in d.paragraphs)
    bad_braces = bad_ascii = empty_spacers = 0
    for p in d.paragraphs:
        t = p.text
        if not t.strip() and not p._p.xpath(".//w:drawing") and not p._p.xpath(".//m:oMath"):
            empty_spacers += 1
        if "{" in t or "}" in t:
            bad_braces += 1
        if "<=" in t or ">=" in t:
            bad_ascii += 1
    for tbl in d.tables:
        for row in tbl.rows:
            for c in row.cells:
                if "{" in c.text or "}" in c.text:
                    bad_braces += 1
                if "<=" in c.text or ">=" in c.text:
                    bad_ascii += 1
    print(
        f"DOCX Verification: words={words}, tables={len(d.tables)}, figures={len(drawings)}, "
        f"OMML_eqs={len(omaths)}, empty_spacers={empty_spacers}, bad_braces={bad_braces}, bad_ascii={bad_ascii}"
    )
    assert len(omaths) == 7
    assert len(drawings) == 15
    assert len(d.tables) == 8
    assert empty_spacers == 0 and bad_braces == 0 and bad_ascii == 0
    print("ALL FULL-LENGTH DOCX HYGIENE & INTEGRITY CHECKS PASSED!")


if __name__ == "__main__":
    build_document()
