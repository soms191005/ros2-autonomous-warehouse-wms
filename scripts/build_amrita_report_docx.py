#!/usr/bin/env python3
"""Build the official Amrita Vishwa Vidyapeetham 23ECE436 End Semester Project Report (.docx)
directly on top of the uploaded template so the official Amrita logo (word/media/image1.png),
cover-page typography, and Dr. Sreeja Kochuvila evaluator table remain 100% intact.
"""
import os
import re
import struct
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from report_content import (
    AUTHORS,
    BRANCH_NAME,
    CONCLUSION_PARAS,
    DISCUSSION_BLOCKS,
    IMPL_RESULTS_BLOCKS,
    INTRO_BLOCKS,
    LIT_SURVEY_BLOCKS,
    METHODOLOGY_BLOCKS,
    NOVELTY_BULLETS,
    OBJECTIVES_BULLETS,
    OBJECTIVES_INTRO,
    PROJECT_TITLE,
    REFERENCES,
)

TEMPLATE_DOCX = (
    "/Users/asomeshayyappan/.gemini/antigravity/brain/"
    "477f39f2-7824-490d-96a8-6ddc2fcbb72d/.user_uploaded/media_1796196529203_689600a5.docx"
)
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIG_DIR = os.path.join(ROOT_DIR, "docs", "report", "figures")
OUT_DOCX = os.path.join(ROOT_DIR, "docs", "report", "23ECE436_End_Semester_Project_Report.docx")

# Total printable width on A4 (11906 twips) with 1440 left + 1440 right margins = 9026 twips (~6.27 in)
TABLE_TOTAL_DXA = 9026


def png_dimensions(path: str):
    with open(path, "rb") as f:
        hdr = f.read(24)
    if hdr[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a valid PNG: {path}")
    w, h = struct.unpack(">II", hdr[16:24])
    return w, h


LATEX_TO_UNICODE_MAP = [
    (r"\frac{1}{2}mv^2", "½mv²"),
    (r"\frac{1}{2}", "½"),
    (r"I^2 R_{\mathrm{int}}", "I²R_int"),
    (r"R_{\mathrm{int}}(\mathrm{SoH})", "R_int(SoH)"),
    (r"R_{\mathrm{int}}", "R_int"),
    (r"V_{\mathrm{term}}", "V_term"),
    (r"V_{\mathrm{ocv}}", "V_ocv"),
    (r"I_{\mathrm{pack}}^2", "I_pack²"),
    (r"I_{\mathrm{pack}}", "I_pack"),
    (r"N_{\mathrm{cyc}}", "N_cyc"),
    (r"E_{\mathrm{dis,Wh}}", "E_dis,Wh"),
    (r"C_{\mathrm{nom,Wh}}", "C_nom,Wh"),
    (r"T_{\mathrm{cell}}", "T_cell"),
    (r"T_{\mathrm{amb}}", "T_amb"),
    (r"m_{\mathrm{chassis}}", "m_chassis"),
    (r"m_{\mathrm{load}}", "m_load"),
    (r"v_{\mathrm{phys}}", "v_phys"),
    (r"N_{\max}", "N_max"),
    (r"P_{\max,\mathrm{hub}}", "P_max,hub"),
    (r"P_{\max}", "P_max"),
    (r"P_i^{\mathrm{raw}}", "P_i,raw"),
    (r"q_{1-\varepsilon}", "q_(1−ε)"),
    (r"z_{1-\varepsilon}\sigma", "z_(1−ε)·σ"),
    (r"\mathcal{N}(\mu_i, \sigma_i^2)", "N(μ_i, σ_i²)"),
    (r"\mathcal{R}", "R"),
    (r"\mathcal{B}_1", "B_1"),
    (r"\mathcal{B}_2", "B_2"),
    (r"\mathrm{FePO_4 / LiFePO_4}", "FePO4 / LiFePO4"),
    (r"\mathrm{Hub}_m", "Hub_m"),
    (r"\mathrm{SoC}", "SoC"),
    (r"\mathrm{SoH}", "SoH"),
    (r"\mathbb{P}(Y_{\mathrm{new}} \le \hat{y} + q_{1-\varepsilon}) \ge 1 - \varepsilon",
     "P(Y_new ≤ ŷ + q_(1−ε)) ≥ 1 − ε"),
    (r"\mathbb{I}_{\mathrm{loaded}}", "I_loaded"),
    (r"\Delta s_{\mathrm{actual},k}", "Δs_actual,k"),
    (r"\Delta \hat{s}_{\mathrm{pred},k}", "Δŝ_pred,k"),
    (r"\Delta \hat{s}_{\mathrm{pred}}", "Δŝ_pred"),
    (r"\Delta s_{\mathrm{partial}}", "Δs_partial"),
    (r"\Delta s_{\mathrm{LB}}", "Δs_LB"),
    (r"d_{\mathrm{eff},k}", "d_eff,k"),
    (r"d_{\mathrm{partial}}", "d_partial"),
    (r"d_{\mathrm{plan}}", "d_plan"),
    (r"d_{\mathrm{rem}}", "d_rem"),
    (r"d_{\mathrm{pick}}", "d_pick"),
    (r"d_{\mathrm{hub}}^{\star}", "d*_hub"),
    (r"e_{\mathrm{cens}}", "e_cens"),
    (r"\mu_{\mathrm{nom}}", "μ_nom"),
    (r"\mu_{\mathrm{local}}", "μ_local"),
    (r"M_{\mathrm{safety}}", "M_safety"),
    (r"E_{\mathrm{esc}}", "E_esc"),
    (r"\Psi_{\mathrm{BMS}}", "Ψ_BMS"),
    (r"B_{\mathrm{backhaul}}", "B_backhaul"),
    (r"s_{\mathrm{rem}}", "s_rem"),
    (r"s_{\mathrm{trig}}", "s_trig"),
    (r"\eta_{\mathrm{regen}}", "η_regen"),
    (r"mg\Delta h", "m·g·Δh"),
    (r"g\Delta h", "g·Δh"),
    (r"\Delta h", "Δh"),
    (r"\Delta s", "Δs"),
    (r"\kappa_h", "κ_h"),
    (r"\lambda(w)", "λ(w)"),
    (r"\varepsilon", "ε"),
    (r"\alpha_i", "α_i"),
    (r"\mu_i", "μ_i"),
    (r"\sigma_i", "σ_i"),
    (r"\mu", "μ"),
    (r"\sigma^2", "σ²"),
    (r"\sigma", "σ"),
    (r"\ell", "ℓ"),
    (r"\;^\circ\text{C}", " °C"),
    (r"\text{ m}\Omega", " mΩ"),
    (r"\text{ kW}", " kW"),
    (r"\text{ Wh}", " Wh"),
    (r"\text{ m/s}", " m/s"),
    (r"\text{ km/h}", " km/h"),
    (r"\text{ m}", " m"),
    (r"\text{ kg}", " kg"),
    (r"\text{ J/kg}", " J/kg"),
    (r"\text{ J}", " J"),
    (r"\times", "×"),
    (r"\cdot", "·"),
    (r"\le", "≤"),
    (r"\ge", "≥"),
    (r"\in", "∈"),
    (r"\dots", "…"),
    (r"\{", "{"),
    (r"\}", "}"),
    (r"\%", "%"),
    (r"\,", " "),
]


def clean_math_for_docx(text: str) -> str:
    """Convert inline $...$ LaTeX expressions and backtick code spans into clean Word text."""
    def repl_math(m):
        expr = m.group(1)
        for k, v in LATEX_TO_UNICODE_MAP:
            expr = expr.replace(k, v)
        expr = re.sub(r"\\mathrm\{([^}]*)\}", r"\1", expr)
        expr = re.sub(r"\\text\{([^}]*)\}", r"\1", expr)
        expr = expr.replace("^2", "²").replace("\\", "")
        return expr

    text = re.sub(r"\$([^$]+)\$", repl_math, text)
    # Strip markdown backticks cleanly while keeping identifier text
    text = re.sub(r"`([^`]+)`", r"\1", text)
    return text


def rpr_xml(sz_half_pt=24, bold=False, italic=False, color=None, font="Times New Roman"):
    b_tag = "<w:b/><w:bCs/>" if bold else ""
    i_tag = "<w:i/><w:iCs/>" if italic else ""
    c_tag = f'<w:color w:val="{color}"/>' if color else ""
    return (
        f'<w:rPr><w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
        f"{b_tag}{i_tag}{c_tag}"
        f'<w:sz w:val="{sz_half_pt}"/><w:szCs w:val="{sz_half_pt}"/></w:rPr>'
    )


def inline_runs_xml(text: str, sz_half_pt=24, default_bold=False, default_italic=False, color=None) -> str:
    """Parse **bold** and *italic* markers into <w:r> runs."""
    text = clean_math_for_docx(text)
    tokens = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", text)
    out = []
    for tok in tokens:
        if not tok:
            continue
        b = default_bold
        it = default_italic
        content = tok
        if tok.startswith("**") and tok.endswith("**"):
            b = True
            content = tok[2:-2]
        elif tok.startswith("*") and tok.endswith("*"):
            it = True
            content = tok[1:-1]
        out.append(f"<w:r>{rpr_xml(sz_half_pt, b, it, color)}<w:t xml:space=\"preserve\">{escape(content)}</w:t></w:r>")
    return "".join(out)


def para_xml(
    text: str,
    jc="both",
    sz=24,
    bold=False,
    italic=False,
    before=0,
    after=140,
    line=360,
    keep_next=False,
    page_break_before=False,
    left_ind=0,
    hanging=0,
    color=None,
    first_line=0,
) -> str:
    kn = "<w:keepNext/>" if keep_next else ""
    pbb = "<w:pageBreakBefore/>" if page_break_before else ""
    ind = ""
    if left_ind or hanging or first_line:
        attrs = []
        if left_ind:
            attrs.append(f'w:left="{left_ind}"')
        if hanging:
            attrs.append(f'w:hanging="{hanging}"')
        if first_line:
            attrs.append(f'w:firstLine="{first_line}"')
        ind = f"<w:ind {' '.join(attrs)}/>"
    ppr = (
        f"<w:pPr>{pbb}{kn}"
        f'<w:spacing w:before="{before}" w:after="{after}" w:line="{line}" w:lineRule="auto"/>'
        f"{ind}"
        f'<w:jc w:val="{jc}"/>'
        f"{rpr_xml(sz, bold, italic, color)}</w:pPr>"
    )
    return f"<w:p>{ppr}{inline_runs_xml(text, sz, bold, italic, color)}</w:p>"


ROMAN_NUMERALS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]


def section_heading_xml(num: int, title: str) -> str:
    roman = ROMAN_NUMERALS[num - 1]
    return para_xml(
        f"{roman}. {title}",
        jc="left",
        sz=28,  # 14pt bold
        bold=True,
        before=260,
        after=120,
        line=300,
        keep_next=True,
    )


def subheading_xml(title: str) -> str:
    return para_xml(
        title,
        jc="left",
        sz=25,  # 12.5pt bold
        bold=True,
        before=200,
        after=80,
        line=288,
        keep_next=True,
    )


def bullet_xml(lead: str, body: str) -> str:
    return para_xml(
        f"•  **{lead}** {body}",
        jc="both",
        sz=24,
        before=40,
        after=100,
        line=340,
        left_ind=420,
        hanging=240,
    )


def equation_xml(eq_num: str, eq_text: str) -> str:
    # Render a clean 2-column borderless formula table (90% centered formula in Cambria Math/Times + 10% right (Eq. N))
    w1 = int(TABLE_TOTAL_DXA * 0.88)
    w2 = TABLE_TOTAL_DXA - w1
    return (
        "<w:tbl>"
        f'<w:tblPr><w:tblW w:w="{TABLE_TOTAL_DXA}" w:type="dxa"/>'
        '<w:tblBorders>'
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        "</w:tblBorders></w:tblPr>"
        f'<w:tblGrid><w:gridCol w:w="{w1}"/><w:gridCol w:w="{w2}"/></w:tblGrid>'
        "<w:tr>"
        f'<w:tc><w:tcPr><w:tcW w:w="{w1}" w:type="dxa"/><w:vAlign w:val="center"/>'
        '<w:shd w:val="clear" w:color="auto" w:fill="F8FAFC"/></w:tcPr>'
        f'{para_xml(eq_text, jc="center", sz=22, italic=True, before=80, after=80, line=260)}'
        "</w:tc>"
        f'<w:tc><w:tcPr><w:tcW w:w="{w2}" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>'
        f'{para_xml(f"({eq_num})", jc="right", sz=24, bold=True, before=80, after=80, line=260)}'
        "</w:tc>"
        "</w:tr></w:tbl>"
    )


def table_xml(tbl_no: int, caption: str, col_pcts, headers, rows) -> str:
    cap_p = para_xml(
        f"**Table {tbl_no}:** {caption}",
        jc="center",
        sz=22,
        before=180,
        after=80,
        line=260,
        keep_next=True,
    )
    col_dxa = [int(round(TABLE_TOTAL_DXA * p / 100.0)) for p in col_pcts]
    col_dxa[-1] = TABLE_TOTAL_DXA - sum(col_dxa[:-1])
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in col_dxa)

    borders = (
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="8" w:space="0" w:color="1E293B"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="94A3B8"/>'
        '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="1E293B"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="94A3B8"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
        "</w:tblBorders>"
    )

    # Header row
    hdr_cells = []
    for w, h_text in zip(col_dxa, headers):
        hdr_cells.append(
            f"<w:tc><w:tcPr><w:tcW w:w=\"{w}\" w:type=\"dxa\"/>"
            '<w:shd w:val="clear" w:color="auto" w:fill="0F172A"/>'
            '<w:tcMar><w:top w:w="70" w:type="dxa"/><w:bottom w:w="70" w:type="dxa"/>'
            '<w:left w:w="90" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tcMar>'
            '<w:vAlign w:val="center"/></w:tcPr>'
            f'{para_xml(h_text, jc="center", sz=20, bold=True, before=20, after=20, line=240, color="FFFFFF")}'
            "</w:tc>"
        )
    hdr_tr = f"<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>{''.join(hdr_cells)}</w:tr>"

    body_trs = []
    for r_idx, row in enumerate(rows):
        is_last_highlight = ("Proposed" in row[0])
        fill = "ECFDF5" if is_last_highlight else ("F8FAFC" if r_idx % 2 == 1 else "FFFFFF")
        cells = []
        for c_idx, (w, val) in enumerate(zip(col_dxa, row)):
            jc = "left" if c_idx == 0 or len(val) > 32 else "center"
            cells.append(
                f"<w:tc><w:tcPr><w:tcW w:w=\"{w}\" w:type=\"dxa\"/>"
                f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
                '<w:tcMar><w:top w:w="55" w:type="dxa"/><w:bottom w:w="55" w:type="dxa"/>'
                '<w:left w:w="85" w:type="dxa"/><w:right w:w="85" w:type="dxa"/></w:tcMar>'
                '<w:vAlign w:val="center"/></w:tcPr>'
                f'{para_xml(val, jc=jc, sz=19, bold=(c_idx == 0 or is_last_highlight), before=15, after=15, line=235)}'
                "</w:tc>"
            )
        body_trs.append(f"<w:tr><w:trPr><w:cantSplit/></w:trPr>{''.join(cells)}</w:tr>")

    spacer = para_xml("", jc="left", sz=12, before=0, after=80, line=120)
    return (
        f"{cap_p}<w:tbl><w:tblPr><w:tblW w:w=\"{TABLE_TOTAL_DXA}\" w:type=\"dxa\"/>"
        f"{borders}</w:tblPr><w:tblGrid>{grid}</w:tblGrid>"
        f"{hdr_tr}{''.join(body_trs)}</w:tbl>{spacer}"
    )


def figure_xml(fig_no: int, rel_id: str, doc_pr_id: int, img_path: str, caption: str, width_in: float) -> str:
    px_w, px_h = png_dimensions(img_path)
    cx = int(round(width_in * 914400))
    cy = int(round(cx * (px_h / float(px_w))))
    name = f"Figure_{fig_no}"
    descr = escape(caption)
    drawing = (
        f'<w:p><w:pPr><w:keepNext/><w:spacing w:before="160" w:after="60" w:line="240" w:lineRule="auto"/>'
        f'<w:jc w:val="center"/></w:pPr>'
        f"<w:r><w:rPr><w:noProof/></w:rPr>"
        f'<w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        f'<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        f'<wp:docPr id="{doc_pr_id}" name="{name}" descr="{descr}"/>'
        f"<wp:cNvGraphicFramePr>"
        f'<a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/>'
        f"</wp:cNvGraphicFramePr>"
        f'<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f'<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
        f'<pic:nvPicPr><pic:cNvPr id="{doc_pr_id}" name="{name}" descr="{descr}"/>'
        f'<pic:cNvPicPr><a:picLocks noChangeAspect="1" noChangeArrowheads="1"/></pic:cNvPicPr></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rel_id}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr bwMode="auto"><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
        f'<a:ln w="9525"><a:solidFill><a:srgbClr val="CBD5E1"/></a:solidFill></a:ln>'
        f"</pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    )
    cap = para_xml(
        f"**Figure {fig_no}:** {caption}",
        jc="center",
        sz=21,  # 10.5pt caption
        italic=True,
        before=20,
        after=180,
        line=260,
    )
    return drawing + cap


def build_cover_page_xml(orig_doc_xml: str) -> str:
    """Extract and populate cover-page tokens [00]..[30] from the uploaded template XML verbatim,
    keeping word/media/image1.png (rId5) and Dr. Sreeja Kochuvila's evaluator table intact."""
    b_start = orig_doc_xml.index("<w:body>") + len("<w:body>")
    idx_nov = orig_doc_xml.index("November")
    pe_nov = orig_doc_xml.index("</w:p>", idx_nov) + len("</w:p>")
    cover_slice = orig_doc_xml[b_start:pe_nov]
    tokens = re.findall(r"<w:tbl>.*?</w:tbl>|<w:p[ >].*?</w:p>", cover_slice, flags=re.S)
    assert len(tokens) == 31, f"Expected 31 cover tokens, got {len(tokens)}"

    # [04] Branch
    tokens[4] = para_xml(BRANCH_NAME, jc="center", sz=28, bold=True, before=0, after=0, line=276)
    # [12] Project Title (15pt = sz 30 bold centered)
    tokens[12] = para_xml(PROJECT_TITLE, jc="center", sz=30, bold=True, before=40, after=80, line=300)

    # [18], [19], [20] -> 3 Student Reg. No. – Name lines (14pt = sz 28 centered)
    for idx_offset, (reg_no, student_name) in enumerate(AUTHORS):
        tokens[18 + idx_offset] = para_xml(
            f"{reg_no} – {student_name}",
            jc="center",
            sz=28,
            bold=False,
            before=0,
            after=40,
            line=276,
        )

    # Drop 2 blank spacer lines ([11], [15]) to offset our 3-line title so November 2026 sits right at bottom of Page 1
    keep_tokens = [tok for i, tok in enumerate(tokens) if i not in (11, 15)]
    return "".join(keep_tokens)


def render_blocks(blocks, image_registry) -> str:
    out = []
    for blk in blocks:
        kind = blk[0]
        if kind == "p":
            out.append(para_xml(blk[1], jc="both", sz=24, before=0, after=140, line=360, first_line=360))
        elif kind == "h2":
            out.append(subheading_xml(blk[1]))
        elif kind == "bullet":
            out.append(bullet_xml(blk[1], blk[2]))
        elif kind == "eq":
            out.append(equation_xml(blk[1], blk[2]))
        elif kind == "tbl":
            _, tbl_no, cap, pcts, hdrs, rows = blk
            out.append(table_xml(tbl_no, cap, pcts, hdrs, rows))
        elif kind == "fig":
            _, fig_no, fname, cap, width_in = blk
            img_path = os.path.join(FIG_DIR, fname)
            rel_id = f"rId{10 + fig_no}"
            media_name = f"media/fig_{fig_no:02d}_{fname}"
            image_registry.append((rel_id, media_name, img_path))
            out.append(figure_xml(fig_no, rel_id, 1000 + fig_no, img_path, cap, width_in))
        else:
            raise ValueError(f"Unknown block kind: {kind}")
    return "".join(out)


def build_docx():
    os.makedirs(os.path.dirname(OUT_DOCX), exist_ok=True)
    with zipfile.ZipFile(TEMPLATE_DOCX, "r") as zin:
        orig_doc_xml = zin.read("word/document.xml").decode("utf-8")
        orig_rels_xml = zin.read("word/_rels/document.xml.rels").decode("utf-8")
        template_files = {name: zin.read(name) for name in zin.namelist()}

    doc_prefix = orig_doc_xml[: orig_doc_xml.index("<w:body>") + len("<w:body>")]
    sect_pr = orig_doc_xml[orig_doc_xml.index("<w:sectPr") :]  # includes </w:body></w:document>

    cover_xml = build_cover_page_xml(orig_doc_xml)
    image_registry = []
    body_parts = [cover_xml]

    # Page 2 Top: Title of the Project (starts cleanly on Page 2 via w:pageBreakBefore)
    body_parts.append(
        para_xml(PROJECT_TITLE, jc="center", sz=30, bold=True, before=40, after=220, line=300, page_break_before=True)
    )

    # 1. Introduction
    body_parts.append(section_heading_xml(1, "Introduction"))
    body_parts.append(render_blocks(INTRO_BLOCKS, image_registry))

    # 2. Objectives
    body_parts.append(section_heading_xml(2, "Objectives"))
    body_parts.append(para_xml(OBJECTIVES_INTRO, jc="both", sz=24, before=0, after=120, line=360))
    body_parts.append(subheading_xml("2.1 Primary Technical Objectives"))
    for lead, text in OBJECTIVES_BULLETS:
        body_parts.append(bullet_xml(lead, text))
    body_parts.append(subheading_xml("2.2 Key Research & Engineering Novelties of the Work"))
    for lead, text in NOVELTY_BULLETS:
        body_parts.append(bullet_xml(lead, text))

    # 3. Literature Survey
    body_parts.append(section_heading_xml(3, "Literature Survey"))
    body_parts.append(render_blocks(LIT_SURVEY_BLOCKS, image_registry))

    # 4. Methodology
    body_parts.append(section_heading_xml(4, "Methodology"))
    body_parts.append(render_blocks(METHODOLOGY_BLOCKS, image_registry))

    # 5. Implementation and Results
    body_parts.append(section_heading_xml(5, "Implementation and Results"))
    body_parts.append(render_blocks(IMPL_RESULTS_BLOCKS, image_registry))

    # 6. Discussion
    body_parts.append(section_heading_xml(6, "Discussion"))
    body_parts.append(render_blocks(DISCUSSION_BLOCKS, image_registry))

    # 7. Conclusions and Future Scope
    body_parts.append(section_heading_xml(7, "Conclusions and Future Scope"))
    for p in CONCLUSION_PARAS:
        body_parts.append(para_xml(p, jc="both", sz=24, before=0, after=140, line=360, first_line=360))

    # 8. References
    body_parts.append(section_heading_xml(8, "References"))
    for ref in REFERENCES:
        body_parts.append(
            para_xml(ref, jc="both", sz=22, before=0, after=90, line=300, left_ind=460, hanging=460)
        )

    new_doc_xml = doc_prefix + "".join(body_parts) + sect_pr
    # Sanity-parse XML before writing!
    ET.fromstring(new_doc_xml.encode("utf-8"))

    # Add Relationship entries for fig_01..fig_10 into word/_rels/document.xml.rels
    rel_entries = "".join(
        f'<Relationship Id="{rid}" '
        f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
        f'Target="{target}"/>'
        for rid, target, _ in image_registry
    )
    new_rels_xml = orig_rels_xml.replace("</Relationships>", rel_entries + "</Relationships>")
    ET.fromstring(new_rels_xml.encode("utf-8"))

    template_files["word/document.xml"] = new_doc_xml.encode("utf-8")
    template_files["word/_rels/document.xml.rels"] = new_rels_xml.encode("utf-8")
    for _, media_target, src_img_path in image_registry:
        with open(src_img_path, "rb") as f:
            template_files[f"word/{media_target}"] = f.read()

    with zipfile.ZipFile(OUT_DOCX, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for arcname, data in template_files.items():
            zout.writestr(arcname, data)

    # Compute word & page diagnostics
    root = ET.fromstring(new_doc_xml.encode("utf-8"))
    all_text = " ".join(root.itertext())
    word_count = len(all_text.split())
    print(f"Built {OUT_DOCX}")
    print(f"Size: {os.path.getsize(OUT_DOCX):,} bytes | Words: {word_count:,} | Figures: {len(image_registry) + 1} (incl. Amrita logo)")


if __name__ == "__main__":
    build_docx()
