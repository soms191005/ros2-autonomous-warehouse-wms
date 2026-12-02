#!/usr/bin/env python3
"""Generate the matching Amrita Vishwa Vidyapeetham 23ECE436 End Semester Project Report
in LaTeX (.tex) + self-contained Overleaf .zip bundle (including amrita_logo.png, 6 live UI
screenshots, and 4 analytical charts).
"""
import os
import re
import zipfile

from report_content import (
    AUTHORS,
    BRANCH_NAME,
    CAMPUS_PIN,
    CONCLUSION_PARAS,
    COURSE_CODE_NAME,
    DISCUSSION_BLOCKS,
    EVALUATOR_LINES,
    IMPL_RESULTS_BLOCKS,
    INTRO_BLOCKS,
    LIT_SURVEY_BLOCKS,
    METHODOLOGY_BLOCKS,
    MONTH_YEAR,
    NOVELTY_BULLETS,
    OBJECTIVES_BULLETS,
    OBJECTIVES_INTRO,
    PROJECT_TITLE,
    REFERENCES,
    REPORT_TYPE,
    SEMESTER_TEXT,
)

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REPORT_DIR = os.path.join(ROOT_DIR, "docs", "report")
FIG_DIR = os.path.join(REPORT_DIR, "figures")
OUT_TEX = os.path.join(REPORT_DIR, "23ECE436_End_Semester_Project_Report.tex")
OUT_ZIP = os.path.join(REPORT_DIR, "Overleaf_Amrita_Report_Bundle.zip")


def escape_latex_prose(s: str) -> str:
    """Escape plain prose chunk (outside $...$ math and `...` code) for pdflatex."""
    replacements = [
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("~", r"\textasciitilde{}"),
        ("^", r"\textasciicircum{}"),
        ("–", "--"),
        ("—", "---"),
        ("±", r"$\pm$"),
        ("×", r"$\times$"),
        ("≥", r"$\ge$"),
        ("≤", r"$\le$"),
        ("°C", r"$^\circ$C"),
        ("°", r"$^\circ$"),
        ("▲", r"$\blacktriangle$"),
        ("▼", r"$\blacktriangledown$"),
        ("Δ", r"$\Delta$"),
        ("½", r"$\frac{1}{2}$"),
        ("²", r"$^2$"),
        ("🔋", ""),
    ]
    for k, v in replacements:
        s = s.replace(k, v)
    return s


def format_inline_latex(text: str) -> str:
    """Preserve $...$ math blocks, convert `code` to \\texttt{}, and **bold**/*italic* to LaTeX."""
    # Tokenize by $...$ or `...`
    tokens = re.split(r"(\$[^$]+\$|`[^`]+`)", text)
    out = []
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith("$") and tok.endswith("$"):
            out.append(tok)
        elif tok.startswith("`") and tok.endswith("`"):
            code_inner = escape_latex_prose(tok[1:-1])
            out.append(rf"\texttt{{{code_inner}}}")
        else:
            # Handle **bold** and *italic* inside prose
            sub_tokens = re.split(r"(\*\*[^*]+\*\*|\*[^*]+\*)", tok)
            for st in sub_tokens:
                if not st:
                    continue
                if st.startswith("**") and st.endswith("**"):
                    out.append(rf"\textbf{{{escape_latex_prose(st[2:-2])}}}")
                elif st.startswith("*") and st.endswith("*"):
                    out.append(rf"\textit{{{escape_latex_prose(st[1:-1])}}}")
                else:
                    out.append(escape_latex_prose(st))
    return "".join(out).strip()


def render_table_latex(tbl_no: int, caption: str, col_pcts, headers, rows) -> str:
    # Use p{width\textwidth} columns scaled slightly so tabcolsep fits inside \textwidth cleanly
    scale = 0.86
    col_specs = "".join(
        f">{{\\raggedright\\arraybackslash}}p{{{scale * (p / 100.0):.3f}\\textwidth}}"
        for p in col_pcts
    )
    hdr_tex = " & ".join(rf"\textbf{{{format_inline_latex(h)}}}" for h in headers) + r" \\"
    row_lines = []
    for r in rows:
        is_prop = "Proposed" in r[0]
        cells = []
        for idx, c in enumerate(r):
            formatted = format_inline_latex(c)
            if idx == 0 or is_prop:
                formatted = rf"\textbf{{{formatted}}}"
            cells.append(formatted)
        prefix = r"\rowcolor{teal!8} " if is_prop else ""
        row_lines.append(prefix + " & ".join(cells) + r" \\ \midrule")
    # Replace last \midrule with \bottomrule
    if row_lines:
        row_lines[-1] = row_lines[-1][: -len(r" \midrule")] + r" \bottomrule"

    return "\n".join([
        r"\begin{table}[!htbp]",
        r"\centering",
        rf"\caption{{{format_inline_latex(caption)}}}",
        rf"\label{{tab:t{tbl_no}}}",
        r"\footnotesize",
        r"\setlength{\tabcolsep}{4pt}",
        r"\renewcommand{\arraystretch}{1.22}",
        rf"\begin{{tabular}}{{{col_specs}}}",
        r"\toprule",
        r"\rowcolor{slateheader} " + " & ".join(
            rf"\textcolor{{white}}{{\textbf{{{format_inline_latex(h)}}}}}" for h in headers
        ) + r" \\",
        r"\midrule",
        *row_lines,
        r"\end{tabular}",
        r"\end{table}",
        "",
    ])


def render_blocks_latex(blocks) -> str:
    out = []
    for blk in blocks:
        kind = blk[0]
        if kind == "p":
            out.append(format_inline_latex(blk[1]) + "\n")
        elif kind == "h2":
            # Strip leading number like "3.1 " since \subsection numbers automatically
            title_clean = re.sub(r"^\d+\.\d+\s+", "", blk[1])
            out.append(rf"\subsection{{{format_inline_latex(title_clean)}}}" + "\n")
        elif kind == "bullet":
            out.append(
                r"\begin{itemize}\item \textbf{"
                + format_inline_latex(blk[1])
                + "} "
                + format_inline_latex(blk[2])
                + r"\end{itemize}"
            )
        elif kind == "eq":
            _, eq_num, _, latex_eq = blk
            out.append(
                "\\begin{equation}\n"
                f"\\label{{eq:e{eq_num}}}\n"
                f"{latex_eq}\n"
                "\\end{equation}\n"
            )
        elif kind == "tbl":
            _, tbl_no, cap, pcts, hdrs, rows = blk
            out.append(render_table_latex(tbl_no, cap, pcts, hdrs, rows))
        elif kind == "fig":
            _, fig_no, fname, cap, width_in = blk
            rel_w = min(0.98, round(width_in / 6.27, 2))
            out.append("\n".join([
                r"\begin{figure}[!htbp]",
                r"\centering",
                rf"\includegraphics[width={rel_w}\textwidth]{{figures/{fname}}}",
                rf"\caption{{{format_inline_latex(cap)}}}",
                rf"\label{{fig:f{fig_no}}}",
                r"\end{figure}",
                "",
            ]))
    return "\n".join(out)


def build_latex_and_zip():
    authors_tex = " \\\\[4pt]\n".join(
        f"{escape_latex_prose(reg)} -- {escape_latex_prose(name)}" for reg, name in AUTHORS
    )
    eval_tex = " \\\\\n".join(escape_latex_prose(line) for line in EVALUATOR_LINES)

    obj_items = "\n".join(
        rf"  \item \textbf{{{format_inline_latex(lead)}}} {format_inline_latex(body)}"
        for lead, body in OBJECTIVES_BULLETS
    )
    nov_items = "\n".join(
        rf"  \item \textbf{{{format_inline_latex(lead)}}} {format_inline_latex(body)}"
        for lead, body in NOVELTY_BULLETS
    )

    refs_items = []
    for idx, ref in enumerate(REFERENCES, start=1):
        clean_ref = re.sub(r"^\[\d+\]\s*", "", ref)
        refs_items.append(rf"\bibitem{{ref{idx}}} {format_inline_latex(clean_ref)}")

    concl_tex = "\n\n".join(format_inline_latex(p) for p in CONCLUSION_PARAS)

    tex_doc = rf"""\documentclass[12pt,a4paper]{{article}}
\usepackage[a4paper,top=1.0in,bottom=0.75in,left=1.0in,right=1.0in]{{geometry}}
\usepackage{{mathptmx}} % Times New Roman body & math font matching Amrita template
\usepackage[T1]{{fontenc}}
\usepackage[utf8]{{inputenc}}
\usepackage{{setspace}}
\usepackage{{graphicx}}
\usepackage{{amsmath,amssymb}}
\usepackage{{booktabs,array}}
\usepackage[table]{{xcolor}}
\usepackage[font=small,labelfont=bf]{{caption}}
\usepackage{{enumitem}}
\usepackage[hidelinks]{{hyperref}}

\definecolor{{slateheader}}{{HTML}}{{0F172A}}

\renewcommand{{\thesection}}{{\Roman{{section}}.}}
\renewcommand{{\thesubsection}}{{\arabic{{section}}.\arabic{{subsection}}}}

\setlength{{\parskip}}{{6pt}}
\setlength{{\parindent}}{{1.5em}}
\onehalfspacing

\begin{{document}}

% ============================================================================
% EXACT AMRITA VISHWA VIDYAPEETHAM COVER PAGE
% ============================================================================
\begin{{titlepage}}
\centering
\vspace*{{0.1cm}}
\includegraphics[width=3.95in]{{figures/amrita_logo.png}}\\[0.35cm]
{{\fontsize{{16}}{{20}}\selectfont \textbf{{Amrita Vishwa Vidyapeetham}}}}\\[0.15cm]
{{\fontsize{{14}}{{18}}\selectfont \textbf{{Amrita School of Engineering, Bengaluru}}}}\\[0.55cm]

{{\fontsize{{14}}{{18}}\selectfont \textbf{{{escape_latex_prose(BRANCH_NAME)}}}}}\\[0.15cm]
{{\fontsize{{14}}{{18}}\selectfont \textbf{{{escape_latex_prose(SEMESTER_TEXT)}}}}}\\[0.65cm]

{{\fontsize{{14}}{{18}}\selectfont \textbf{{{escape_latex_prose(COURSE_CODE_NAME)}}}}}\\[0.18cm]
{{\fontsize{{14}}{{18}}\selectfont \textbf{{{escape_latex_prose(REPORT_TYPE)}}}}}\\[0.75cm]

{{\fontsize{{15}}{{20}}\selectfont \textbf{{{escape_latex_prose(PROJECT_TITLE)}}}}}\\[0.85cm]

{{\fontsize{{14}}{{18}}\selectfont \textbf{{Submitted by}}}}\\[0.25cm]
{{\fontsize{{14}}{{19}}\selectfont
{authors_tex}
}}\\[0.95cm]

\renewcommand{{\arraystretch}}{{1.15}}
\begin{{tabular}}{{p{{0.42\textwidth}} p{{0.48\textwidth}}}}
\raggedleft {{\fontsize{{14}}{{18}}\selectfont \textbf{{Evaluated by:}}}} &
\raggedright {{\fontsize{{13}}{{17}}\selectfont
{eval_tex}
}}
\end{{tabular}}

\vfill
{{\fontsize{{12}}{{15}}\selectfont {escape_latex_prose(CAMPUS_PIN)}}}\\[0.12cm]
{{\fontsize{{12}}{{15}}\selectfont {escape_latex_prose(MONTH_YEAR)}}}
\end{{titlepage}}

\pagenumbering{{arabic}}
\setcounter{{page}}{{2}}

\begin{{center}}
{{\fontsize{{15}}{{20}}\selectfont \textbf{{{escape_latex_prose(PROJECT_TITLE)}}}}}
\end{{center}}
\vspace{{0.3cm}}

% ============================================================================
% 1. INTRODUCTION
% ============================================================================
\section{{Introduction}}
{render_blocks_latex(INTRO_BLOCKS)}

% ============================================================================
% 2. OBJECTIVES
% ============================================================================
\section{{Objectives}}
{format_inline_latex(OBJECTIVES_INTRO)}

\subsection{{Primary Technical Objectives}}
\begin{{itemize}}[leftmargin=1.8em,itemsep=4pt]
{obj_items}
\end{{itemize}}

\subsection{{Key Research \& Engineering Novelties of the Work}}
\begin{{itemize}}[leftmargin=1.8em,itemsep=4pt]
{nov_items}
\end{{itemize}}

% ============================================================================
% 3. LITERATURE SURVEY
% ============================================================================
\section{{Literature Survey}}
{render_blocks_latex(LIT_SURVEY_BLOCKS)}

% ============================================================================
% 4. METHODOLOGY
% ============================================================================
\section{{Methodology}}
{render_blocks_latex(METHODOLOGY_BLOCKS)}

% ============================================================================
% 5. IMPLEMENTATION AND RESULTS
% ============================================================================
\section{{Implementation and Results}}
{render_blocks_latex(IMPL_RESULTS_BLOCKS)}

% ============================================================================
% 6. DISCUSSION
% ============================================================================
\section{{Discussion}}
{render_blocks_latex(DISCUSSION_BLOCKS)}

% ============================================================================
% 7. CONCLUSIONS AND FUTURE SCOPE
% ============================================================================
\section{{Conclusions and Future Scope}}
{concl_tex}

% ============================================================================
% 8. REFERENCES
% ============================================================================
\section{{References}}
\begingroup
\renewcommand{{\section}}[2]{{}}
\begin{{thebibliography}}{{99}}
\setlength{{\itemsep}}{{4pt}}
""" + "\n".join(refs_items) + "\n\\end{thebibliography}\n\\endgroup\n\n\\end{document}\n"

    with open(OUT_TEX, "w", encoding="utf-8") as f:
        f.write(tex_doc)

    # Package self-contained Overleaf .zip bundle
    fig_files = [
        "amrita_logo.png",
        "chart_01_system_architecture.png",
        "chart_02_lifepo4_electrothermal.png",
        "chart_03_policy_benchmarks.png",
        "chart_04_conformal_and_regen.png",
        "ui_01_overview_3d.png",
        "ui_02_macro_zoom_golden.png",
        "ui_03_bms_microgrid_lab.png",
        "ui_04_fleet_pack_matrix.png",
        "ui_05_chaos_resilience.png",
        "ui_06_2d_cad_analytics.png",
    ]
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(OUT_TEX, arcname="main.tex")
        for fn in fig_files:
            p = os.path.join(FIG_DIR, fn)
            if not os.path.exists(p):
                raise FileNotFoundError(p)
            zf.write(p, arcname=f"figures/{fn}")

    print(f"Wrote LaTeX report: {OUT_TEX} ({os.path.getsize(OUT_TEX):,} bytes)")
    print(f"Wrote Overleaf ZIP: {OUT_ZIP} ({os.path.getsize(OUT_ZIP):,} bytes, {len(fig_files)+1} files)")


if __name__ == "__main__":
    build_latex_and_zip()
