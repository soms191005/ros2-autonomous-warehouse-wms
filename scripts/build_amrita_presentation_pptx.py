#!/usr/bin/env python3
"""Generate a 16-slide widescreen (16:9) Microsoft PowerPoint (.pptx) presentation
for Amrita Vishwa Vidyapeetham — 23ECE436 (Embedded Systems for Robotics),
heavily spotlighting the Embedded 16S LiFePO4 BMS, Electro-Thermal Modelling,
Mast-vs-Wheel Regenerative Physics, Right-Censored Conformal Battery Risk,
5-Stage PoNR Survival, and 4-Hub Microgrid Orchestration, alongside WMS/Kiva
routing, 3D Digital Twin UI screenshots, Chaos Resilience, and Benchmarks.
"""
import os
import re
import struct
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
FIG_DIR = os.path.join(ROOT_DIR, "docs", "report", "figures")
OUT_PPTX = os.path.join(ROOT_DIR, "docs", "report", "23ECE436_End_Semester_Presentation.pptx")

EMU_PER_IN = 914400
SLIDE_W_IN = 13.3333
SLIDE_H_IN = 7.5
SLIDE_CX = 12192000
SLIDE_CY = 6858000


def emu(inches: float) -> int:
    return int(round(inches * EMU_PER_IN))


def png_dims(path: str):
    with open(path, "rb") as f:
        hdr = f.read(24)
    if hdr[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid PNG: {path}")
    return struct.unpack(">II", hdr[16:24])


class SlideBuilder:
    def __init__(self, slide_no: int, total_slides: int, bg_hex: str = "F8FAFC"):
        self.slide_no = slide_no
        self.total_slides = total_slides
        self.bg_hex = bg_hex
        self.shapes_xml = []
        self.images = []  # (rId, media_filename, full_src_path)
        self._next_id = 2
        self.notes_text = ""

    def _alloc_id(self) -> int:
        i = self._next_id
        self._next_id += 1
        return i

    def set_notes(self, text: str):
        self.notes_text = text.strip()

    def add_rect(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        fill_hex: str = "FFFFFF",
        line_hex: str = None,
        line_pt: float = 1.0,
        round_rect: bool = False,
        adj: int = 8000,
    ):
        sid = self._alloc_id()
        geom = (
            f'<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val {adj}"/></a:avLst></a:prstGeom>'
            if round_rect
            else '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        )
        fill_xml = f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>' if fill_hex else "<a:noFill/>"
        ln_xml = (
            f'<a:ln w="{int(round(line_pt * 12700))}"><a:solidFill><a:srgbClr val="{line_hex}"/></a:solidFill></a:ln>'
            if line_hex
            else "<a:ln><a:noFill/></a:ln>"
        )
        self.shapes_xml.append(
            f"<p:sp>"
            f'<p:nvSpPr><p:cNvPr id="{sid}" name="Shape_{sid}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f"<p:spPr>"
            f'<a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>'
            f"{geom}{fill_xml}{ln_xml}"
            f"</p:spPr>"
            f"<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang=\"en-US\"/></a:p></p:txBody>"
            f"</p:sp>"
        )

    def add_textbox(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        paragraphs,
        fill_hex: str = None,
        line_hex: str = None,
        line_pt: float = 1.2,
        round_rect: bool = False,
        anchor: str = "t",
        pad_in=(0.10, 0.08, 0.10, 0.08),
        font_face: str = "Calibri",
    ):
        """paragraphs: list of dicts or strings.
        Dict keys: text (supports **bold**), sz (pt), color (hex), bold (bool), italic (bool),
                   align ('l','ctr','r'), bullet (bool), space_after (pt), space_before (pt), font (str)
        """
        sid = self._alloc_id()
        geom = (
            '<a:prstGeom prst="roundRect"><a:avLst><a:gd name="adj" fmla="val 6500"/></a:avLst></a:prstGeom>'
            if round_rect
            else '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
        )
        fill_xml = f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>' if fill_hex else "<a:noFill/>"
        ln_xml = (
            f'<a:ln w="{int(round(line_pt * 12700))}"><a:solidFill><a:srgbClr val="{line_hex}"/></a:solidFill></a:ln>'
            if line_hex
            else "<a:ln><a:noFill/></a:ln>"
        )
        lIns, tIns, rIns, bIns = [emu(v) for v in pad_in]
        p_xml_list = []
        for p in paragraphs:
            if isinstance(p, str):
                p = {"text": p}
            txt = p.get("text", "")
            sz_hundredths = int(round(p.get("sz", 14) * 100))
            col = p.get("color", "1E293B")
            def_bold = p.get("bold", False)
            def_ital = p.get("italic", False)
            algn = p.get("align", "l")
            is_bul = p.get("bullet", False)
            spc_bef = int(round(p.get("space_before", 0) * 100))
            spc_aft = int(round(p.get("space_after", 4) * 100))
            ff = p.get("font", font_face)

            ppr_inner = []
            if spc_bef > 0:
                ppr_inner.append(f'<a:spcBef><a:spcPts val="{spc_bef}"/></a:spcBef>')
            if spc_aft > 0:
                ppr_inner.append(f'<a:spcAft><a:spcPts val="{spc_aft}"/></a:spcAft>')
            ppr_inner.append('<a:lnSpc><a:spcPct val="115000"/></a:lnSpc>')

            if is_bul:
                marL = emu(0.22)
                indent = -emu(0.18)
                ppr_attrs = f'algn="{algn}" marL="{marL}" indent="{indent}"'
                ppr_inner.append(f'<a:buClr><a:srgbClr val="{p.get("bullet_color", "0D9488")}"/></a:buClr>')
                ppr_inner.append('<a:buChar char="•"/>')
            else:
                ppr_attrs = f'algn="{algn}"'
                ppr_inner.append("<a:buNone/>")

            # Strip markdown backticks cleanly for presentation readability
            txt = re.sub(r"`([^`]+)`", r"\1", txt)
            tokens = re.split(r"(\*\*(?:(?!\*\*).)+\*\*|\*(?:(?!\*).)+\*)", txt)
            runs = []
            for tok in tokens:
                if not tok:
                    continue
                b = def_bold
                it = def_ital
                chunk = tok
                if tok.startswith("**") and tok.endswith("**"):
                    b = True
                    chunk = tok[2:-2]
                elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
                    it = True
                    chunk = tok[1:-1]
                b_attr = ' b="1"' if b else ""
                i_attr = ' i="1"' if it else ""
                runs.append(
                    f"<a:r>"
                    f'<a:rPr lang="en-US" sz="{sz_hundredths}"{b_attr}{i_attr} dirty="0">'
                    f'<a:solidFill><a:srgbClr val="{col}"/></a:solidFill>'
                    f'<a:latin typeface="{ff}"/><a:cs typeface="{ff}"/>'
                    f"</a:rPr>"
                    f"<a:t>{escape(chunk)}</a:t>"
                    f"</a:r>"
                )
            if not runs:
                runs.append(f'<a:endParaRPr lang="en-US" sz="{sz_hundredths}"/>')
            p_xml_list.append(f'<a:p><a:pPr {ppr_attrs}>{"".join(ppr_inner)}</a:pPr>{"".join(runs)}</a:p>')

        self.shapes_xml.append(
            f"<p:sp>"
            f'<p:nvSpPr><p:cNvPr id="{sid}" name="TextBox_{sid}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            f"<p:spPr>"
            f'<a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm>'
            f"{geom}{fill_xml}{ln_xml}"
            f"</p:spPr>"
            f'<p:txBody><a:bodyPr wrap="square" lIns="{lIns}" tIns="{tIns}" rIns="{rIns}" bIns="{bIns}" anchor="{anchor}"/>'
            f'<a:lstStyle/>{"".join(p_xml_list)}</p:txBody>'
            f"</p:sp>"
        )

    def add_header(self, title: str, subtitle: str, golden_duck_tag: str = None):
        # Top dark navy banner
        self.add_rect(0, 0, SLIDE_W_IN, 0.92, fill_hex="0F172A")
        # Left Amrita crimson / teal accent bar
        accent_col = "F59E0B" if golden_duck_tag else "0D9488"
        self.add_rect(0, 0, 0.12, 0.92, fill_hex=accent_col)

        title_w = 8.9 if golden_duck_tag else 11.6
        title_sz = 17.5 if (golden_duck_tag and len(title) > 54) else (19.0 if len(title) > 62 else 20.5)
        self.add_textbox(
            0.26, 0.06, title_w, 0.46,
            [{"text": title, "sz": title_sz, "bold": True, "color": "FFFFFF", "space_after": 0}],
            pad_in=(0, 0, 0, 0), anchor="ctr"
        )
        self.add_textbox(
            0.26, 0.52, title_w, 0.34,
            [{"text": subtitle, "sz": 11.5, "color": "94A3B8", "space_after": 0}],
            pad_in=(0, 0, 0, 0), anchor="ctr"
        )
        if golden_duck_tag:
            self.add_textbox(
                9.25, 0.18, 2.75, 0.54,
                [{"text": f"★ {golden_duck_tag}", "sz": 10.5, "bold": True, "color": "0F172A", "align": "ctr", "space_after": 0}],
                fill_hex="FBBF24", line_hex="F59E0B", round_rect=True, anchor="ctr", pad_in=(0.05, 0.03, 0.05, 0.03)
            )
        # Slide number pill on far right
        self.add_textbox(
            12.12, 0.18, 0.98, 0.54,
            [{"text": f"{self.slide_no} / {self.total_slides}", "sz": 11, "bold": True, "color": "E2E8F0", "align": "ctr", "space_after": 0}],
            fill_hex="1E293B", line_hex="334155", round_rect=True, anchor="ctr", pad_in=(0.03, 0.03, 0.03, 0.03)
        )
        # Subtle bottom footer bar
        self.add_rect(0, 7.22, SLIDE_W_IN, 0.28, fill_hex="E2E8F0")
        self.add_textbox(
            0.26, 7.22, 8.5, 0.26,
            [{"text": "Amrita School of Engineering, Bengaluru  |  23ECE436 – Embedded Systems for Robotics", "sz": 9.5, "color": "475569", "space_after": 0}],
            pad_in=(0, 0, 0, 0), anchor="ctr"
        )
        self.add_textbox(
            8.8, 7.22, 4.3, 0.26,
            [{"text": "A Somesh Ayyappan  •  Hari Shankar N  •  Nandakrishna J", "sz": 9.5, "bold": True, "color": "334155", "align": "r", "space_after": 0}],
            pad_in=(0, 0, 0, 0), anchor="ctr"
        )

    def add_kpi_card(self, x: float, y: float, w: float, h: float, big_val: str, label: str, accent_hex: str = "0D9488", bg_hex: str = "FFFFFF"):
        self.add_rect(x, y, w, h, fill_hex=bg_hex, line_hex="CBD5E1", line_pt=1.2, round_rect=True)
        self.add_rect(x, y, w, 0.08, fill_hex=accent_hex)
        self.add_textbox(
            x + 0.08, y + 0.12, w - 0.16, h * 0.50,
            [{"text": big_val, "sz": 22, "bold": True, "color": accent_hex, "align": "ctr", "space_after": 0}],
            pad_in=(0.02, 0.02, 0.02, 0.02), anchor="ctr"
        )
        self.add_textbox(
            x + 0.08, y + h * 0.56, w - 0.16, h * 0.38,
            [{"text": label, "sz": 10.5, "bold": True, "color": "334155", "align": "ctr", "space_after": 0}],
            pad_in=(0.02, 0.01, 0.02, 0.02), anchor="ctr"
        )

    def add_picture(self, x: float, y: float, box_w: float, box_h: float, filename: str, border_hex: str = "CBD5E1"):
        src = os.path.join(FIG_DIR, filename)
        px_w, px_h = png_dims(src)
        aspect = px_w / float(px_h)
        box_aspect = box_w / float(box_h)
        if aspect >= box_aspect:
            draw_w = box_w
            draw_h = box_w / aspect
            draw_x = x
            draw_y = y + (box_h - draw_h) / 2.0
        else:
            draw_h = box_h
            draw_w = box_h * aspect
            draw_y = y
            draw_x = x + (box_w - draw_w) / 2.0

        rid = f"rIdImg{len(self.images) + 1}"
        media_name = f"s{self.slide_no:02d}_{len(self.images)+1}_{filename}"
        self.images.append((rid, media_name, src))
        pid = self._alloc_id()
        ln_xml = (
            f'<a:ln w="12700"><a:solidFill><a:srgbClr val="{border_hex}"/></a:solidFill></a:ln>'
            if border_hex
            else "<a:ln><a:noFill/></a:ln>"
        )
        self.shapes_xml.append(
            f"<p:pic>"
            f'<p:nvPicPr><p:cNvPr id="{pid}" name="{escape(filename)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
            f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f"<p:spPr>"
            f'<a:xfrm><a:off x="{emu(draw_x)}" y="{emu(draw_y)}"/><a:ext cx="{emu(draw_w)}" cy="{emu(draw_h)}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>{ln_xml}'
            f"</p:spPr>"
            f"</p:pic>"
        )

    def add_table(self, x: float, y: float, w: float, h: float, col_fracs, headers, rows, font_sz: float = 11.0):
        tid = self._alloc_id()
        col_emus = [emu(w * f) for f in col_fracs]
        col_emus[-1] = emu(w) - sum(col_emus[:-1])
        row_h = emu(h / float(len(rows) + 1))

        grid_cols = "".join(f'<a:gridCol w="{cw}"/>' for cw in col_emus)

        def cell_xml(txt: str, bg: str, fg: str, bold: bool = False, align: str = "ctr"):
            b_attr = ' b="1"' if bold else ""
            sz_h = int(round(font_sz * 100))
            return (
                f"<a:tc>"
                f"<a:txBody><a:bodyPr lIns=\"68580\" rIns=\"68580\" tIns=\"36576\" bIns=\"36576\" anchor=\"ctr\"/>"
                f"<a:lstStyle/>"
                f'<a:p><a:pPr algn="{align}"/>'
                f'<a:r><a:rPr lang="en-US" sz="{sz_h}"{b_attr}>'
                f'<a:solidFill><a:srgbClr val="{fg}"/></a:solidFill>'
                f'<a:latin typeface="Calibri"/>'
                f"</a:rPr><a:t>{escape(txt)}</a:t></a:r></a:p></a:txBody>"
                f"<a:tcPr anchor=\"ctr\">"
                f'<a:lnL w="9525"><a:solidFill><a:srgbClr val="CBD5E1"/></a:solidFill></a:lnL>'
                f'<a:lnR w="9525"><a:solidFill><a:srgbClr val="CBD5E1"/></a:solidFill></a:lnR>'
                f'<a:lnT w="9525"><a:solidFill><a:srgbClr val="CBD5E1"/></a:solidFill></a:lnT>'
                f'<a:lnB w="9525"><a:solidFill><a:srgbClr val="CBD5E1"/></a:solidFill></a:lnB>'
                f'<a:solidFill><a:srgbClr val="{bg}"/></a:solidFill>'
                f"</a:tcPr></a:tc>"
            )

        hdr_tr = f'<a:tr h="{row_h}">' + "".join(cell_xml(h_txt, "0F172A", "FFFFFF", True, "ctr") for h_txt in headers) + "</a:tr>"
        body_trs = []
        for r_i, row in enumerate(rows):
            is_hi = ("Proposed" in row[0]) or ("Tier-3 FORK" in row[0]) or ("Conformal + Censored" in row[0])
            bg = "CCFBF1" if is_hi else ("F8FAFC" if r_i % 2 == 1 else "FFFFFF")
            fg = "0F766E" if is_hi else "1E293B"
            tcs = []
            for c_i, val in enumerate(row):
                al = "l" if c_i == 0 else "ctr"
                tcs.append(cell_xml(val, bg, fg, bold=(c_i == 0 or is_hi), align=al))
            body_trs.append(f'<a:tr h="{row_h}">{"".join(tcs)}</a:tr>')

        self.shapes_xml.append(
            f"<p:graphicFrame>"
            f'<p:nvGraphicFramePr><p:cNvPr id="{tid}" name="Table_{tid}"/><p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
            f'<p:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></p:xfrm>'
            f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
            f"<a:tbl><a:tblPr firstRow=\"1\" bandRow=\"1\"/>"
            f"<a:tblGrid>{grid_cols}</a:tblGrid>"
            f"{hdr_tr}{''.join(body_trs)}"
            f"</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
        )

    def to_xml(self) -> str:
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            "<p:cSld>"
            f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{self.bg_hex}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
            "<p:spTree>"
            '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            f'{"".join(self.shapes_xml)}'
            "</p:spTree></p:cSld>"
            "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
            "</p:sld>"
        )


def build_all_slides():
    TOTAL = 16
    slides = []

    # =========================================================================
    # SLIDE 1: OFFICIAL AMRITA TITLE SLIDE
    # =========================================================================
    s1 = SlideBuilder(1, TOTAL, bg_hex="FFFFFF")
    s1.add_rect(0, 0, SLIDE_W_IN, 0.16, fill_hex="A4123F")  # Amrita Crimson Top Ribbon
    s1.add_rect(0, 7.34, SLIDE_W_IN, 0.16, fill_hex="0D9488")  # Embedded Teal Bottom Ribbon
    s1.add_picture(4.42, 0.36, 4.50, 1.02, "amrita_logo.png", border_hex=None)
    s1.add_textbox(
        1.0, 1.44, 11.33, 0.72,
        [
            {"text": "Amrita School of Engineering, Bengaluru  •  Dept. of Electronics & Communication Engineering", "sz": 14, "bold": True, "color": "334155", "align": "ctr", "space_after": 2},
            {"text": "VII Semester  |  23ECE436 – Embedded Systems for Robotics  |  End Semester Project Presentation", "sz": 13, "bold": True, "color": "A4123F", "align": "ctr", "space_after": 0},
        ],
        anchor="ctr"
    )
    s1.add_textbox(
        0.85, 2.28, 11.63, 1.65,
        [
            {"text": "Electro-Thermal BMS, Conformal Risk-Gated Auctioning, and Microgrid Orchestration for Zero-Stranding Autonomous Warehouse Robot Swarms",
             "sz": 23, "bold": True, "color": "0F172A", "align": "ctr", "space_after": 8},
            {"text": "Core Focus: 48V (16S LiFePO4) Electro-Thermal BMS  •  Mast vs. Wheel Regen Physics  •  Censored Conformal Battery Risk  •  5-Layer PoNR Survival",
             "sz": 12.5, "bold": True, "color": "0F766E", "align": "ctr", "space_after": 0},
        ],
        fill_hex="F0FDFA", line_hex="5EEAD4", line_pt=1.6, round_rect=True, anchor="ctr"
    )
    # Team Card Left
    s1.add_textbox(
        1.15, 4.18, 5.45, 2.15,
        [
            {"text": "SUBMITTED BY", "sz": 11.5, "bold": True, "color": "A4123F", "space_after": 6},
            {"text": "**BL.EN.U4ECE23102**  –  A Somesh Ayyappan", "sz": 14.5, "color": "0F172A", "space_after": 6},
            {"text": "**BL.EN.U4ECE23118**  –  Hari Shankar N", "sz": 14.5, "color": "0F172A", "space_after": 6},
            {"text": "**BL.EN.U4ECE23029**  –  Nandakrishna J", "sz": 14.5, "color": "0F172A", "space_after": 0},
        ],
        fill_hex="F8FAFC", line_hex="CBD5E1", round_rect=True, anchor="ctr", pad_in=(0.22, 0.14, 0.22, 0.14)
    )
    # Evaluator Card Right
    s1.add_textbox(
        6.85, 4.18, 5.33, 2.15,
        [
            {"text": "EVALUATED BY", "sz": 11.5, "bold": True, "color": "0F766E", "space_after": 6},
            {"text": "**Dr. Sreeja Kochuvila**", "sz": 16.5, "bold": True, "color": "0F172A", "space_after": 4},
            {"text": "Associate Professor, Department of ECE", "sz": 13.5, "color": "334155", "space_after": 4},
            {"text": "Amrita School of Engineering, Bengaluru - 560035  |  November 2026", "sz": 11.5, "color": "64748B", "space_after": 0},
        ],
        fill_hex="F8FAFC", line_hex="CBD5E1", round_rect=True, anchor="ctr", pad_in=(0.22, 0.14, 0.22, 0.14)
    )
    s1.add_kpi_card(1.15, 6.46, 2.60, 0.76, "16S LiFePO4", "Embedded 48V BMS Twin", "0D9488")
    s1.add_kpi_card(3.98, 6.46, 2.60, 0.76, "0.00 Dead", "Zero-Stranding Swarm", "059669")
    s1.add_kpi_card(6.81, 6.46, 2.60, 0.76, "29.2× Regen", "Mast mgΔh vs Wheel Stop", "2563EB")
    s1.add_kpi_card(9.63, 6.46, 2.55, 0.76, "-26.8% kW", "32 kW Hub Peak Shaving", "D97706")
    s1.set_notes("Greet Dr. Sreeja Kochuvila. Emphasize right from Slide 1 that our central engineering contribution for 23ECE436 is bridging low-level embedded 16S LiFePO4 electro-thermal BMS & regenerative motor physics with fleet-level statistical battery awareness in ROS 2.")
    slides.append(s1)

    # =========================================================================
    # SLIDE 2: WHY LINEAR "% BATTERY" MODELS FAIL IN REAL WAREHOUSES
    # =========================================================================
    s2 = SlideBuilder(2, TOTAL)
    s2.add_header(
        "Motivation: Why Naive '% Battery' Models Fail in Autonomous Warehouses",
        "Treating an industrial AMR pack as a linear 0–100% counter triggers cascading cyber-physical failures",
        "BATTERY AWARENESS NEED"
    )
    cards_s2 = [
        (0.40, 1.15, "E11D48", "FFF1F2", "1. Nonlinear Sag & Thermal Stress",
         [
             "**16S LiFePO4 (48V)** packs exhibit steep voltage knees (<20% & >85%) and aged **I·R_int(SoH)** load sag.",
             "Heavy pallet lifts generate **I²R_int Joule heating**; ignoring cell temp (>42°C) accelerates degradation.",
         ]),
        (6.80, 1.15, "EA580C", "FFF7ED", "2. Heavy-Tailed Drain & Survivorship Bias",
         [
             "Floor spills, expansion joints & aisle queues cause **2.35× skewed energy drain** spikes mid-mission.",
             "When safety guards abort risky runs early, naive ML predictors suffer **right-censoring survivorship bias**!",
         ]),
        (0.40, 3.35, "2563EB", "EFF6FF", "3. Misunderstood Warehouse Regen Physics",
         [
             "ISO 3691-4 caps indoor AMR speeds to **≤2.5 m/s** — wheel kinetic energy (**½mv²**) is tiny (~0.064 Wh).",
             "Ignoring **3-tier vertical mast lowering (mgΔh)** misses **29.2× larger** gravitational energy recovery!",
         ]),
        (6.80, 3.35, "7C3AED", "F5F3FF", "4. Charger Herd Stampedes & Aisle Deadlocks",
         [
             "Static 'charge at 20%' rules synchronize fleet docking, spiking hub transformers to **43.7 kW (>32 kW limit)**.",
             "Even **one 0% dead 145 kg FORK AMR** inside a narrow aisle blocks pick faces and collapses throughput by **56.5%**.",
         ]),
    ]
    for cx, cy, col, bg, heading, buls in cards_s2:
        s2.add_rect(cx, cy, 6.12, 1.98, fill_hex=bg, line_hex=col, line_pt=1.5, round_rect=True)
        s2.add_textbox(
            cx + 0.14, cy + 0.08, 5.84, 1.82,
            [{"text": heading, "sz": 15.5, "bold": True, "color": col, "space_after": 6}] +
            [{"text": b, "sz": 13, "color": "1E293B", "bullet": True, "bullet_color": col, "space_after": 5} for b in buls]
        )
    s2.add_textbox(
        0.40, 5.58, 12.52, 1.42,
        [
            {"text": "OUR 23ECE436 THESIS  —  CLOSED-LOOP EMBEDDED BATTERY AWARENESS", "sz": 12.5, "bold": True, "color": "0F766E", "space_after": 4},
            {"text": "Couple a physics-faithful **16S LiFePO4 Electro-Thermal BMS + Dual-Channel Regen Twin** at 10 Hz on every ROS 2 robot node with **Right-Censored Split Conformal Auctioning**, a **5-Layer PoNR Survival State Machine**, and **2-Tier 32 kW Microgrid Demand-Response** to guarantee **0.00 Stranded Robots**.",
             "sz": 13.5, "color": "0F172A", "space_after": 0},
        ],
        fill_hex="ECFDF5", line_hex="0D9488", line_pt=1.8, round_rect=True, anchor="ctr"
    )
    s2.set_notes("Walk through the 4 failure modes of standard fleet managers. Point out that Battery-Blind Greedy loses 15.2 out of 30 robots mid-aisle, proving battery awareness is the primary bottleneck in warehouse robotics.")
    slides.append(s2)

    # =========================================================================
    # SLIDE 3: CLOSED-LOOP SYSTEM ARCHITECTURE
    # =========================================================================
    s3 = SlideBuilder(3, TOTAL)
    s3.add_header(
        "Closed-Loop ROS 2 Humble Cyber-Physical Swarm Architecture",
        "Six tightly coupled subsystems bridged via 16.6 Hz DDS telemetry & 5 Hz risk-gated auctions"
    )
    s3.add_picture(0.35, 1.06, 9.15, 5.95, "chart_01_system_architecture.png")
    s3.add_textbox(
        9.68, 1.10, 3.30, 5.88,
        [
            {"text": "Two Real-Time Execution Planes", "sz": 15, "bold": True, "color": "0F172A", "space_after": 8},
            {"text": "**Embedded Robot Plane (30 Nodes @ 10 Hz):** Runs 16S LiFePO4 BMS ODEs, wheel + mast regen, local A* kinematics & PoNR survival ladder.", "sz": 12.2, "bullet": True, "space_after": 6},
            {"text": "**Central Coordinator Plane (5 Hz / 16.6 Hz):** Stateful ABC WMS, Censored Conformal auctioneer, 3s ACK reconciler & 4-Hub Microgrid controller.", "sz": 12.2, "bullet": True, "space_after": 8},
            {"text": "**Heterogeneous 30-AMR Fleet:**", "sz": 13.5, "bold": True, "color": "0F766E", "space_after": 4},
            {"text": "**10 FORK** (145 kg, 420 Wh, Pallets)", "sz": 12, "bullet": True, "bullet_color": "D97706", "space_after": 3},
            {"text": "**12 GRIP** (82 kg, 300 Wh, Totes/Bins)", "sz": 12, "bullet": True, "bullet_color": "0D9488", "space_after": 3},
            {"text": "**8 VISN** (42 kg, 210 Wh, EO/LiDAR Audit)", "sz": 12, "bullet": True, "bullet_color": "2563EB", "space_after": 8},
            {"text": "**60 FPS WebGL/Canvas Twin:** Live FastAPI + WebSocket bridge with `/explain_task` XAI.", "sz": 12, "bullet": True, "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s3.set_notes("Give a 45-second overview of how the 6 blocks connect before diving deep into Blocks 5 & 6 (our Embedded BMS & Battery-Awareness core) over the next 6 slides.")
    slides.append(s3)

    # =========================================================================
    # SLIDE 4: GOLDEN DUCK #1 — EMBEDDED 16S LiFePO4 BMS SIGNAL CHAIN
    # =========================================================================
    s4 = SlideBuilder(4, TOTAL)
    s4.add_header(
        "Embedded 16S LiFePO4 BMS Architecture & ROS 2 Signal Chain",
        "Hardware-equivalent sensing, estimation, protection & 33-field DDS telemetry on every AMR",
        "GOLDEN DUCK: BMS CORE"
    )
    s4.add_picture(0.32, 1.04, 9.55, 5.05, "ppt_bms_hardware_twin.png")
    s4.add_textbox(
        10.02, 1.06, 3.00, 5.02,
        [
            {"text": "Why 16S LiFePO4?", "sz": 15, "bold": True, "color": "047857", "space_after": 6},
            {"text": "**48V–51.2V Industrial Bus:** Lower I²R busbar losses than 24V for heavy 520 kg pallet lifts.", "sz": 12, "bullet": True, "space_after": 6},
            {"text": "**Thermal Stability:** Olivine FePO4 cathode resists thermal runaway vs NMC.", "sz": 12, "bullet": True, "space_after": 6},
            {"text": "**33-Field RobotState.msg:** Streams `pack_voltage_v`, `pack_current_a`, `cell_temp_c`, `pack_soh_pct`, `thermal_derate`, `wheel_regen_wh`, `mast_regen_wh` at **16.6 Hz**.", "sz": 12, "bullet": True, "space_after": 6},
            {"text": "**HIL Ready:** Maps 1:1 to **TI BQ76952 (16S AFE) + STM32G4** over SPI & CAN-FD.", "sz": 12, "bullet": True, "bullet_color": "EA580C", "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s4.add_kpi_card(0.32, 6.20, 3.05, 0.88, "48V / 16-Cell", "Series LiFePO4 Topology", "047857")
    s4.add_kpi_card(3.55, 6.20, 3.05, 0.88, "42 mΩ → 63.5 mΩ", "SoH-Coupled Resistance R_int", "EA580C")
    s4.add_kpi_card(6.78, 6.20, 3.05, 0.88, "≥42°C Guard", "Active BMS Thermal Derating", "E11D48")
    s4.add_kpi_card(10.02, 6.20, 3.00, 0.88, "16.6 Hz DDS", "33-Field Embedded Telemetry", "0D9488")
    s4.set_notes("HIGH-SCORING SLIDE FOR 23ECE436: Explain how our BMS model mirrors a real TI BQ76952 16-series cell monitor + STM32 microcontroller: shunt Coulomb counting, internal resistance growth with cycle aging, voltage sag, and NTC thermal protection.")
    slides.append(s4)

    # =========================================================================
    # SLIDE 5: GOLDEN DUCK #2 — ELECTRO-THERMAL LiFePO4 EQUATIONS & CURVES
    # =========================================================================
    s5 = SlideBuilder(5, TOTAL)
    s5.add_header(
        "Electro-Thermal Pack Modelling: OCV Plateau, Load Sag & Joule ODE",
        "First-principles electrochemical & thermal governing equations executed at 10 Hz per robot",
        "GOLDEN DUCK: BMS PHYSICS"
    )
    s5.add_picture(0.35, 1.05, 12.63, 3.72, "chart_02_lifepo4_electrothermal.png")
    eq_cards = [
        (0.35, 4.90, 4.08, "0284C7", "EFF6FF", "1. Piecewise OCV & Ohmic Load Sag",
         [
             "**Flat Plateau (20–85% SoC):** V_ocv = 51.2 + 0.028(s − 20) V; steep knees below 20% & above 85%.",
             "**Aged Impedance:** R_int(h) = 42mΩ · [1 + 0.032(100 − SoH)]; SoH drops **0.018% / full cycle**.",
             "**Terminal Sag:** V_term = clip(V_ocv − I_pack·R_int, 40V, 58.4V).",
         ]),
        (4.62, 4.90, 4.08, "EA580C", "FFF7ED", "2. Lumped Joule Thermal ODE & Derate",
         [
             "**Energy Balance:** C_th (dT_cell/dt) = I_pack² · R_int(h) − h_conv · (T_cell − T_amb).",
             "**Traction Protection:** When **T_cell ≥ 42°C**, BMS sets `thermal_derate=True` (-22% peak speed).",
             "**Charge Taper:** Scales fast-charge kW linearly above **40°C**.",
         ]),
        (8.90, 4.90, 4.08, "0D9488", "F0FDFA", "3. CC–CV Knee & 78% Sweet-Spot",
         [
             "**CC–CV Boundary:** Full Constant-Current up to **80% SoC**, then linear CV taper down to **22%**.",
             "**Fleet Impact:** Auctioneer + 64% wave-undock keep AMRs inside the **20–82% flat plateau 78.0% of time** (vs **3.8%** in Greedy!).",
         ]),
    ]
    for cx, cy, cw, col, bg, hd, buls in eq_cards:
        s5.add_rect(cx, cy, cw, 2.15, fill_hex=bg, line_hex=col, line_pt=1.4, round_rect=True)
        s5.add_textbox(
            cx + 0.10, cy + 0.06, cw - 0.20, 2.02,
            [{"text": hd, "sz": 13, "bold": True, "color": col, "space_after": 4}] +
            [{"text": b, "sz": 11.2, "color": "1E293B", "bullet": True, "bullet_color": col, "space_after": 3} for b in buls],
            pad_in=(0.05, 0.04, 0.05, 0.04)
        )
    s5.set_notes("Point to Panel (a) on the left: show how an aged 84% SoH pack under 35A pallet acceleration sags ~2.2V lower than OCV. Point to Panel (b): explain why charging above 80% SoC wastes bay time in slow CV taper, motivating our 64% wave-undock policy.")
    slides.append(s5)

    # =========================================================================
    # SLIDE 6: GOLDEN DUCK #3 — WHEEL KINETIC vs 3-TIER MAST GRAVITY REGEN
    # =========================================================================
    s6 = SlideBuilder(6, TOTAL)
    s6.add_header(
        "Regenerative Actuation Physics: Wheel Braking (½mv²) vs. Mast Lowering (mgΔh)",
        "Why indoor warehouse regeneration is physically dominated by 3-tier vertical payload descent",
        "GOLDEN DUCK: REGEN PHYSICS"
    )
    # Left formula comparison box
    s6.add_textbox(
        0.38, 1.08, 6.10, 2.85,
        [
            {"text": "First-Principles Joule → Watt-Hour Derivation (1 Wh = 3600 J)", "sz": 14.5, "bold": True, "color": "0F172A", "space_after": 6},
            {"text": "**Channel A — BLDC Wheel Service Braking:**\nE_wheel = η_regen · [ ½ · (m_chassis + m_load) · v_phys² ] / 3600\n• ISO 3691-4 caps indoor AMR speed to **v ≤ 2.0–2.5 m/s** → specific kinetic energy is only **2.0 J/kg**!",
             "sz": 12, "color": "0369A1", "space_after": 8},
            {"text": "**Channel B — 3-Tier Vertical Lift-Mast Gravity Regen:**\nE_mast = η_regen · [ (m_load,eff + m_carriage) · g · Δh ] / 3600\n• Tier-3 rack height **Δh = 3.20 m** yields **g·Δh = 31.4 J/kg** (~16× higher specific energy/kg + up to 520 kg pallet mass!).",
             "sz": 12, "color": "047857", "space_after": 4},
        ],
        fill_hex="FFFFFF", line_hex="94A3B8", round_rect=True
    )
    # Right single-event table
    s6.add_table(
        6.68, 1.08, 6.28, 2.85,
        [0.42, 0.25, 0.17, 0.16],
        ["Actuation Maneuver (η = 0.30)", "Physics Channel", "Energy / Event", "vs. Wheel"],
        [
            ["Unloaded FORK Stop (2.0 m/s)", "Wheel (½mv²)", "0.064 Wh", "1.0×"],
            ["Loaded FORK Sprint Stop", "Wheel (½mv²)", "0.181 Wh", "2.8×"],
            ["Tier-3 GRIP Tote Lower (3.2m)", "Mast (mgΔh)", "0.349 Wh", "5.5×"],
            ["Tier-2 FORK Pallet Lower (1.55m)", "Mast (mgΔh)", "0.908 Wh", "14.2×"],
            ["Tier-3 FORK Pallet Lower (3.2m)", "Mast (mgΔh)", "1.874 Wh", "29.2×!"],
        ],
        font_sz=11.0
    )
    # Bottom insight cards + fleet shift numbers
    s6.add_kpi_card(0.38, 4.14, 3.00, 1.12, "1.874 Wh", "Single Tier-3 FORK Descent (6,746 J)", "0D9488")
    s6.add_kpi_card(3.56, 4.14, 3.00, 1.12, "29.2× Larger", "Tier-3 Mast vs Unloaded Wheel Stop", "2563EB")
    s6.add_kpi_card(6.74, 4.14, 3.00, 1.12, "72.3 Wh / Run", "35.2 Wh Mast + 37.1 Wh Wheel", "059669")
    s6.add_kpi_card(9.92, 4.14, 3.04, 1.12, ">96% Cutoff", "BMS Over-Voltage Regen Clamp", "E11D48")

    s6.add_textbox(
        0.38, 5.44, 12.58, 1.56,
        [
            {"text": "KEY MECHATRONICS INSIGHT FOR WAREHOUSE ROBOTICS", "sz": 12.5, "bold": True, "color": "1D4ED8", "space_after": 4},
            {"text": "In electric cars at 100 km/h, wheel kinetic braking dominates. In indoor AMRs at **2 m/s**, single wheel stops yield <0.2 Wh, but **frequent stop-and-go aisle intersections** accumulate **37.1 Wh** across 30 robots, while **fewer high-bay pallet/tote descents** contribute nearly half of all recuperated energy (**35.2 Wh = 48.7%**) via 4-quadrant lift servo inverters!",
             "sz": 12.8, "color": "0F172A", "space_after": 0},
        ],
        fill_hex="EFF6FF", line_hex="3B82F6", line_pt=1.6, round_rect=True, anchor="ctr"
    )
    s6.set_notes("This is a standout talking point for viva questions: explain clearly with numbers why ½mv² is small at 2 m/s (0.064 Wh) whereas lowering a heavy pallet from Tier-3 (3.2 m) recovers 1.874 Wh (29.2x more in one event!).")
    slides.append(s6)

    # =========================================================================
    # SLIDE 7: GOLDEN DUCK #4 — BAYESIAN + RIGHT-CENSORED CONFORMAL BATTERY GATE
    # =========================================================================
    s7 = SlideBuilder(7, TOTAL)
    s7.add_header(
        "Statistical Battery Risk Gate: Right-Censored Split Conformal Prediction",
        "Eliminating both Gaussian light-tail optimism AND PoNR abort survivorship bias",
        "GOLDEN DUCK: RISK GATE"
    )
    s7.add_textbox(
        0.38, 1.08, 6.20, 5.92,
        [
            {"text": "1. Online Bayesian Drain Learning (Per Robot)", "sz": 14.5, "bold": True, "color": "1D4ED8", "space_after": 4},
            {"text": "Normal-Normal conjugate posterior **N(μ_i, σ_i²)** learns each AMR's specific drain rate (% SoC / distance) as battery/tire wear evolves.", "sz": 12.2, "bullet": True, "space_after": 8},
            {"text": "2. Distribution-Free Split Conformal Quantile", "sz": 14.5, "bold": True, "color": "0F766E", "space_after": 4},
            {"text": "Sliding window **R** (N = 500) of normalized drain residuals; empirical order statistic **k* = ⌈(n+1)(1−ε)⌉** guarantees finite-sample tail coverage without Gaussian assumptions.", "sz": 12.2, "bullet": True, "space_after": 8},
            {"text": "3. Core Novelty: Right-Censored Abort Bounds", "sz": 14.5, "bold": True, "color": "C2410C", "space_after": 4},
            {"text": "When high-friction tasks trigger PoNR aborts early, **exact-only learners ignore them (7.27% violations — survivorship bias!)**.", "sz": 12.2, "bullet": True, "bullet_color": "EA580C", "space_after": 4},
            {"text": "We inject conservative nominal lower bound **Δs_LB = Δs_partial + d_rem·λ(w)·μ_i** + filter discrete **>2.25×** manual chaos step-faults → **2.98% violations (-59.0% error!)**.", "sz": 12.2, "bullet": True, "bullet_color": "EA580C", "space_after": 8},
            {"text": "4. Strict CRUISE (1.0×) Admission Gate", "sz": 14.5, "bold": True, "color": "047857", "space_after": 4},
            {"text": "**s_i − [ d_mission·λ(w)·(μ_i + q_{1-ε}) + d_hub·μ_i + M_safety ] ≥ s_floor**\n(`ECO_CONSERVE` 0.72× withheld strictly for on-board emergencies!)", "sz": 11.8, "color": "0F172A", "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s7.add_table(
        6.78, 1.08, 6.18, 2.55,
        [0.42, 0.28, 0.30],
        ["Risk Gate (20 Seeds, Target ε=2%)", "Floor Violations", "Diagnosis"],
        [
            ["Bayesian Gaussian (μ + z·σ)", "7.00%", "3.5× Light-Tail Error"],
            ["Conformal (Exact Completions)", "7.27%", "Survivorship Bias!"],
            ["Conformal + Censored (Ours)", "2.98%", "-59.0% Tail Error"],
        ],
        font_sz=11.5
    )
    s7.add_textbox(
        6.78, 3.84, 6.18, 3.16,
        [
            {"text": "Why Survivorship Bias Happens in Safe Robotics", "sz": 14.5, "bold": True, "color": "B91C1C", "space_after": 6},
            {"text": "• Suppose 10% of warehouse aisles have oil spills causing **2.2× battery drain**.", "sz": 12.5, "color": "1E293B", "space_after": 5},
            {"text": "• Our 10 Hz PoNR Guardian **saves the robot** by aborting the task halfway!", "sz": 12.5, "color": "1E293B", "space_after": 5},
            {"text": "• If the central allocator only trains on *completed* tasks, it **never sees the oil-spill runs** and keeps dispatching low-SoC robots into danger.", "sz": 12.5, "color": "1E293B", "space_after": 6},
            {"text": "• **Our Right-Censored Lower Bound** closes this statistical blind spot while filtering synthetic `BatteryOverride` step drops.", "sz": 12.5, "bold": True, "color": "0F766E", "space_after": 0},
        ],
        fill_hex="FFF1F2", line_hex="FDA4AF", line_pt=1.5, round_rect=True
    )
    s7.set_notes("Explain our statistical research novelty clearly: in a self-preserving robot fleet, the local safety controller censors the worst realizations! Reconstructing Δs_LB cuts safety violations by 59%.")
    slides.append(s7)

    # =========================================================================
    # SLIDE 8: GOLDEN DUCK #5 — 5-STAGE PoNR SURVIVAL LADDER
    # =========================================================================
    s8 = SlideBuilder(8, TOTAL)
    s8.add_header(
        "On-Board Battery-Awareness: 5-Stage Point-of-No-Return (PoNR) Ladder",
        "10 Hz embedded survival state machine guaranteeing 0.00 mid-aisle strandings under 5× drain spikes",
        "GOLDEN DUCK: PoNR SURVIVAL"
    )
    s8.add_picture(0.32, 1.04, 12.68, 6.06, "ppt_ponr_survival_ladder.png")
    s8.set_notes("Walk top-to-bottom down the 5 stages on the thermometer bar: Stage 1 Sprint + 64% Wave-Undock -> Stage 2 Conformal Gate -> Stage 3 Coprime Anti-Herd Stagger + Eco Gear -> Stage 4 Safe Aisle Payload Set-Down & P5 Rescue -> Stage 5 <32% Kiva Counter-Flow Bypass + Nearest-Hub Lock + Apron Trickle Hold.")
    slides.append(s8)

    # =========================================================================
    # SLIDE 9: GOLDEN DUCK #6 — 4-HUB MICROGRID & SMART CHARGER ORCHESTRATION
    # =========================================================================
    s9 = SlideBuilder(9, TOTAL)
    s9.add_header(
        "Two-Tier 4-Hub Charging Microgrid & Anti-Herd Demand Response",
        "Shaving peak warehouse transformer load by -26.8% (43.7 kW → 32.0 kW) without starving depleted AMRs",
        "GOLDEN DUCK: BMS + GRID"
    )
    s9.add_picture(0.35, 1.08, 7.35, 4.58, "ui_03_bms_microgrid_lab.png")
    s9.add_textbox(
        7.88, 1.08, 5.10, 4.58,
        [
            {"text": "Electrochemistry-Aware Power Allocation", "sz": 15, "bold": True, "color": "047857", "space_after": 6},
            {"text": "**4 Distributed Hubs × 2 Inductive Bays** (5.2 kW max/bay) sharing per-hub transformer cap **P_max = 32.0 kW**.", "sz": 12.2, "bullet": True, "space_after": 6},
            {"text": "**Tier-1 Survival Priority (SoC < 42%):** Deeply depleted AMRs in high-efficiency Constant-Current region get **α_1 = 100% unthrottled power**.", "sz": 12.2, "bullet": True, "bullet_color": "E11D48", "space_after": 6},
            {"text": "**Tier-2 Top-Up Taper (SoC ≥ 42%):** Remaining kW headroom shared proportionally (**α_2 ∈ [0.25, 1.0]**) across high-SoC bays.", "sz": 12.2, "bullet": True, "bullet_color": "D97706", "space_after": 6},
            {"text": "**Coprime Anti-Herd Staggering:** `s_trig = 24 + (7·id mod 13)%` spreads docking across **[24%, 36%]**.", "sz": 12.2, "bullet": True, "space_after": 6},
            {"text": "**≥64% Wave-Undock:** Docked AMRs rejoin active picking during order waves (`queue ≥ 6`), keeping **29/30 AMRs active**.", "sz": 12.2, "bullet": True, "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s9.add_kpi_card(0.35, 5.84, 3.02, 1.18, "32.0 kW Exact", "Peak Hub Draw (vs 43.7 kW)", "0D9488")
    s9.add_kpi_card(3.55, 5.84, 3.02, 1.18, "-26.8% Peak", "Transformer Demand Shaving", "059669")
    s9.add_kpi_card(6.75, 5.84, 3.02, 1.18, "29 / 30 Active", "Steady-State Fleet Utilization", "2563EB")
    s9.add_kpi_card(9.95, 5.84, 3.03, 1.18, "100% Protected", "Tier-1 (<42% SoC) Fast-CC", "E11D48")
    s9.set_notes("Point to our live UI screenshot of the BMS & Grid Lab! Show the live LiFePO4 OCV locus, the Mast vs. Wheel Regen bar, and the interactive Transformer Cap slider.")
    slides.append(s9)

    # =========================================================================
    # SLIDE 10: LIVE 30-AMR ELECTRO-THERMAL PACK MATRIX
    # =========================================================================
    s10 = SlideBuilder(10, TOTAL)
    s10.add_header(
        "Real-Time 30-AMR Electro-Thermal Pack Matrix & Diagnostics",
        "Single-glance embedded BMS observability across heterogeneous FORK, GRIP, and VISN classes",
        "GOLDEN DUCK: LIVE BMS UI"
    )
    s10.add_picture(0.35, 1.08, 7.45, 4.65, "ui_04_fleet_pack_matrix.png")
    s10.add_table(
        7.96, 1.08, 5.02, 3.05,
        [0.28, 0.24, 0.24, 0.24],
        ["Spec", "FORK (10)", "GRIP (12)", "VISN (8)"],
        [
            ["Pack Wh", "420 Wh", "300 Wh", "210 Wh"],
            ["Curb Mass", "145 kg", "82 kg", "42 kg"],
            ["Max Cargo", "520 kg eq", "85 kg eq", "15 kg eq"],
            ["Cruise v", "1.75 m/s", "2.10 m/s", "2.50 m/s"],
            ["Regen η", "30%", "34%", "28%"],
        ],
        font_sz=10.8
    )
    s10.add_textbox(
        7.96, 4.30, 5.02, 2.72,
        [
            {"text": "Per-Cell / Per-Pack Live Diagnostics", "sz": 14, "bold": True, "color": "0F172A", "space_after": 5},
            {"text": "• **Signed Pack Current:** `+A` traction/mast discharge vs. `-A` inductive charge & regen bursts.", "sz": 11.8, "color": "334155", "space_after": 4},
            {"text": "• **Thermal & Aging Badges:** Instant visual flags when **T_cell ≥ 42°C** (`DERATE`) or **SoH < 92%**.", "sz": 11.8, "color": "334155", "space_after": 4},
            {"text": "• **Operator Ambient Stress Test:** Live `18°C–48°C` warehouse ambient slider tests fleet thermal throttling in real time.", "sz": 11.8, "color": "334155", "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s10.add_textbox(
        0.35, 5.90, 7.45, 1.12,
        [
            {"text": "**Live Screenshot (`ui_04`):** Left viewport focuses on Goods-to-Person Put-Walls **P1–P4** while right drawer streams all **30 embedded 16S LiFePO4 packs** (SoC %, Terminal V, Current A, Temp °C, SoH %).",
             "sz": 12, "color": "0F172A", "space_after": 0},
        ],
        fill_hex="F0FDFA", line_hex="5EEAD4", round_rect=True, anchor="ctr"
    )
    s10.set_notes("Show how operators can inspect every single robot's voltage, signed current, temperature, and state of health at 16.6 Hz.")
    slides.append(s10)

    # =========================================================================
    # SLIDE 11: BMS-WEIGHTED AUCTION, BACKHAUL & CONFORMAL RELAY SPLITTING
    # =========================================================================
    s11 = SlideBuilder(11, TOTAL)
    s11.add_header(
        "BMS-Weighted Auction, Dual-Command Backhaul & Relay Splitting",
        "Translating pack health & spatial proximity into optimal 5 Hz multi-robot task dispatch"
    )
    s11.add_textbox(
        0.38, 1.08, 12.58, 1.18,
        [
            {"text": "COMPOSITE AUCTION BID FUNCTIONAL  (Minimized at 5 Hz over Conformal-Admissible Idle Peers)", "sz": 11.5, "bold": True, "color": "0F766E", "align": "ctr", "space_after": 4},
            {"text": "J(i, j)  =  w_d · (d_pick / D_diag)   +   w_e · (Ê_95 / 100)   +   w_r · Ψ_BMS(s_rem, SoH_i, T_i)   −   w_p · Φ_prio(p_j, τ_j)   −   B_backhaul(i, j)",
             "sz": 15, "bold": True, "color": "0F172A", "align": "ctr", "space_after": 0},
        ],
        fill_hex="ECFDF5", line_hex="0D9488", line_pt=1.6, round_rect=True, anchor="ctr"
    )
    cols_s11 = [
        (0.38, 2.46, "0D9488", "FFFFFF", "1. BMS Health Term Ψ_BMS",
         [
             "Penalizes bids pushing post-task SoC below the **35% LiFePO4 knee**.",
             "Scales bid cost upward for **aged packs (SoH < 92%)** and **warm packs (T > 38°C)** to equalize fleet wear.",
             "Enforces strict end-effector match (**FORK / GRIP / VISN**).",
         ]),
        (4.62, 2.46, "2563EB", "FFFFFF", "2. Dual-Command Backhaul",
         [
             "**B_backhaul = 0.22·(1 − d_pick/260)** rewards AMRs finishing a Put-Wall drop for grabbing a nearby return/replenish task.",
             "Eliminates empty deadhead travel across the `1800×1000` floor (**9.4 chained pickups / run**).",
         ]),
        (8.86, 2.46, "D97706", "FFFFFF", "3. Conformal Relay & Fault Safety",
         [
             "**Auto 2-Leg Relay Split:** Cross-floor orders failing `is_serviceable_for` even at 90% SoC split at a staging midpoint (**20.6 relays / run**).",
             "**3.0s Lost-ACK Reconciler** + crash-safe **atomic `.tmp` + `os.replace`** queue persistence.",
             "**`/explain_task` XAI Service** explains every accepted/rejected robot bid.",
         ]),
    ]
    for cx, cy, col, bg, hd, buls in cols_s11:
        s11.add_rect(cx, cy, 4.10, 4.52, fill_hex=bg, line_hex=col, line_pt=1.5, round_rect=True)
        s11.add_rect(cx, cy, 4.10, 0.09, fill_hex=col)
        s11.add_textbox(
            cx + 0.14, cy + 0.16, 3.82, 4.24,
            [{"text": hd, "sz": 15, "bold": True, "color": col, "space_after": 8}] +
            [{"text": b, "sz": 12.5, "color": "1E293B", "bullet": True, "bullet_color": col, "space_after": 7} for b in buls]
        )
    s11.set_notes("Explain how battery awareness doesn't just block unsafe tasks—it actively equalizes SoH aging across the 30 robots, splits long cross-dock hauls into safe 2-leg relays, and chains backhaul pickups.")
    slides.append(s11)

    # =========================================================================
    # SLIDE 12: STATEFUL ABC WMS & KIVA ONE-WAY AISLE ROUTING
    # =========================================================================
    s12 = SlideBuilder(12, TOTAL)
    s12.add_header(
        "Stateful ABC Warehouse Engine & Kiva One-Way Aisle Routing",
        "3.3× analytical cursor-targeted macro zoom on Golden Zone-A racks & alternating ▲/▼ aisles"
    )
    s12.add_picture(0.35, 1.08, 7.55, 4.65, "ui_02_macro_zoom_golden.png")
    s12.add_textbox(
        8.08, 1.08, 4.90, 5.92,
        [
            {"text": "1. Stateful ABC Slotting (120 Slots)", "sz": 15, "bold": True, "color": "1D4ED8", "space_after": 5},
            {"text": "**12 Three-Tier Racks** (0.25m, 1.55m, 3.20m) across `1800 × 1000` floor; **Golden Zone-A** drives ~65% of picks.", "sz": 12.2, "bullet": True, "space_after": 5},
            {"text": "Depleted Zone-A slots auto-trigger **Zone-C → Zone-A REPLENISH** tasks; 4 Recv Docks (**W1–W4**), 4 Put-Walls (**P1–P4**), 4 Ship Docks (**E1–E4**).", "sz": 12.2, "bullet": True, "space_after": 8},
            {"text": "2. Kiva Alternating ▲/▼ One-Way Aisles", "sz": 15, "bold": True, "color": "4338CA", "space_after": 5},
            {"text": "**4.2× Counter-Flow Edge Penalty** across all 8 narrow rack aisles eliminates head-on robot standoffs & livelocks by construction.", "sz": 12.2, "bullet": True, "bullet_color": "4338CA", "space_after": 5},
            {"text": "**Battery-Emergency Bypass (<32% SoC):** Critical low-battery AMRs unlock direct shortest-path counter-flow escape to reach chargers immediately!", "sz": 12.2, "bullet": True, "bullet_color": "E11D48", "space_after": 5},
            {"text": "**Dynamic A* Spill Re-Routing:** Real-time visibility-graph rebuilds around mid-aisle hazmat obstacles.", "sz": 12.2, "bullet": True, "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s12.add_textbox(
        0.35, 5.88, 7.55, 1.12,
        [
            {"text": "**Live 3.3× Macro Zoom (`ui_02`):** Analytical ray-plane zoom (`0.48×–7.5×`) showing 3-tier totes/pallets, animated **▲/▼ Kiva floor chevrons**, and floating **SoC / V / A** AMR badges.",
             "sz": 12, "color": "0F172A", "space_after": 0},
        ],
        fill_hex="EEF2FF", line_hex="818CF8", round_rect=True, anchor="ctr"
    )
    s12.set_notes("Highlight the close-up UI photo: point out the 3 rack tiers, the cyan/indigo Kiva one-way floor arrows, and how <32% SoC robots get an ambulance-style emergency bypass.")
    slides.append(s12)

    # =========================================================================
    # SLIDE 13: 3D MISSION CONTROL UI & ADVERSARIAL CHAOS RESILIENCE
    # =========================================================================
    s13 = SlideBuilder(13, TOTAL)
    s13.add_header(
        "60 FPS 3D Digital Twin & Multi-Fault Chaos Resilience",
        "Live interactive Mission Control UI tested under simultaneous 5× Drain + 20 kW Grid Cap + Aisle Spills"
    )
    s13.add_picture(0.35, 1.08, 6.18, 3.82, "ui_01_overview_3d.png")
    s13.add_picture(6.80, 1.08, 6.18, 3.82, "ui_05_chaos_resilience.png")
    s13.add_textbox(
        0.35, 5.04, 6.18, 1.98,
        [
            {"text": "Full 3D Isometric Digital Twin (`ui_01`)", "sz": 14, "bold": True, "color": "0F766E", "space_after": 4},
            {"text": "• **4-Card Plain-English Story Strip:** Summarizes WMS flow, Conformal auction, PoNR shield & 48V BMS/Grid at a glance.", "sz": 11.8, "color": "1E293B", "space_after": 3},
            {"text": "• **Free-Roam 3D Camera:** Cursor-targeted zoom, yaw-aligned pan, double-click AMR tracking & 2D CAD heatmap view.", "sz": 11.8, "color": "1E293B", "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="CBD5E1", round_rect=True
    )
    s13.add_textbox(
        6.80, 5.04, 6.18, 1.98,
        [
            {"text": "Compound Chaos Stress Test (`ui_05` → 0 Dead!)", "sz": 14, "bold": True, "color": "B91C1C", "space_after": 4},
            {"text": "• Injected **5× Battery Brownout + Tightened 20 kW Transformer Cap + Mid-Aisle Hazmat Spills** simultaneously.", "sz": 11.8, "color": "1E293B", "space_after": 3},
            {"text": "• AMRs safely set down cargo, trigger **P5 peer rescue**, route around spills, and dock under Tier-1 priority (**0 stranded**).", "sz": 11.8, "color": "1E293B", "space_after": 0},
        ],
        fill_hex="FFF1F2", line_hex="FDA4AF", round_rect=True
    )
    s13.set_notes("Contrast steady-state operation on the left with compound adversarial chaos testing on the right—even under 5x drain + 20kW cap + spills, zero robots die on the warehouse floor.")
    slides.append(s13)

    # =========================================================================
    # SLIDE 14: MULTI-SEED QUANTITATIVE BENCHMARK RESULTS
    # =========================================================================
    s14 = SlideBuilder(14, TOTAL)
    s14.add_header(
        "Empirical Evaluation: 5-Seed × 360s × 30-AMR Policy Benchmark",
        "Evaluated under 22% heavy-tailed floor-friction/congestion anomalies & 32.0 kW hub transformer limit"
    )
    s14.add_picture(0.35, 1.04, 12.63, 3.62, "chart_03_policy_benchmarks.png")
    s14.add_table(
        0.35, 4.78, 12.63, 2.24,
        [0.25, 0.13, 0.11, 0.12, 0.14, 0.13, 0.12],
        ["Policy (5 Seeds × 360s)", "Orders Done", "Dead AMRs", "Floor Viol.", "Peak Hub kW", "Regen Wh", "20–82% SoC"],
        [
            ["1. Battery-Blind Greedy", "85.0 ± 14.0", "15.20", "12.78%", "42.6 kW", "39.4 Wh", "3.8%"],
            ["2. Fixed 20% SoC Reserve", "195.6 ± 5.6", "0.00", "0.00%", "43.7 kW (+37%)", "74.1 Wh", "78.0%"],
            ["3. Bayesian Gaussian Risk", "195.0 ± 7.2", "0.00", "0.00%", "42.5 kW (+33%)", "74.8 Wh", "87.4%"],
            ["4. Proposed Full System", "182.0 ± 6.0*", "0.00", "0.00%", "32.0 kW (-26.8%)", "72.3 Wh", "78.0%"],
        ],
        font_sz=10.8
    )
    s14.set_notes("Explain the benchmark table clearly: Greedy loses half the fleet (15.20 dead); Fixed-20% and Gaussian overload the 32 kW hub transformer by ~35% and allow head-on bidirectional collisions; Proposed achieves 0.00 dead, exact 32.0 kW peak shaving (-26.8%), 72.3 Wh regen, and deadlock-free Kiva flow (*+18% one-way loop distance accounts for the 6.9% order difference).")
    slides.append(s14)

    # =========================================================================
    # SLIDE 15: SUBSYSTEM VALIDATION & 74-TEST SUITE
    # =========================================================================
    s15 = SlideBuilder(15, TOTAL)
    s15.add_header(
        "Tail-Risk & Regen Physics Validation + Automated Test Suite",
        "Isolating the 59% survivorship-bias error reduction, 29.2× mast regen advantage & 74/74 unit tests"
    )
    s15.add_picture(0.35, 1.05, 12.63, 4.35, "chart_04_conformal_and_regen.png")
    s15.add_kpi_card(0.35, 5.58, 3.02, 1.40, "-59.0% Error", "Censored vs Uncensored Conformal (20 Seeds)", "0D9488")
    s15.add_kpi_card(3.55, 5.58, 3.02, 1.40, "1.874 Wh", "Tier-3 FORK Mast Regen (29.2× Wheel Stop)", "059669")
    s15.add_kpi_card(6.75, 5.58, 3.02, 1.40, "74 / 74 PASS", "Automated pytest Core & BMS Invariants", "2563EB")
    s15.add_kpi_card(9.95, 5.58, 3.03, 1.40, "smoke.sh PASS", "Live ROS 2 8% SoC Drop Rescue RPC Test", "D97706")
    s15.set_notes("Summarize our rigorous engineering verification: 20-seed statistical validation on the left, mechanistic Joule/Wh audit on the right, plus 74 unit tests and containerized ROS 2 smoke testing.")
    slides.append(s15)

    # =========================================================================
    # SLIDE 16: CONCLUSIONS & EMBEDDED HARDWARE DEPLOYMENT ROADMAP
    # =========================================================================
    s16 = SlideBuilder(16, TOTAL)
    s16.add_header(
        "Conclusions & Physical Embedded Hardware Roadmap (23ECE436)",
        "From verified ROS 2 cyber-physical digital twin to STM32G4 + BQ76952 CAN-FD hardware deployment"
    )
    s16.add_textbox(
        0.38, 1.10, 6.15, 5.88,
        [
            {"text": "Key Engineering Achievements", "sz": 16, "bold": True, "color": "0F766E", "space_after": 8},
            {"text": "**Embedded 16S LiFePO4 BMS Twin:** Modeled nonlinear OCV knees, aged `I·R_int(SoH)` voltage sag, `I²R` Joule heating, `≥42°C` thermal derating & CC–CV taper across 30 AMRs.", "sz": 12.5, "bullet": True, "space_after": 7},
            {"text": "**First-Principles Regen Separation:** Proved 3-tier vertical mast lowering (`mgΔh = 1.874 Wh`) exceeds indoor wheel braking (`½mv² = 0.064 Wh`) by **29.2×**.", "sz": 12.5, "bullet": True, "space_after": 7},
            {"text": "**Right-Censored Conformal Safety:** Solved PoNR survivorship bias, cutting heavy-tailed safety violations by **-59.0%** (`7.27% → 2.98%`).", "sz": 12.5, "bullet": True, "space_after": 7},
            {"text": "**Zero-Stranding Microgrid Swarm:** Achieved **0.00 dead robots**, **-26.8% peak kW shaving** (`32.0 kW` cap), **29/30 active fleet**, and deadlock-free Kiva aisles.", "sz": 12.5, "bullet": True, "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="0D9488", line_pt=1.6, round_rect=True
    )
    s16.add_textbox(
        6.78, 1.10, 6.18, 4.35,
        [
            {"text": "Physical Hardware Migration Scope", "sz": 16, "bold": True, "color": "A4123F", "space_after": 8},
            {"text": "**1. Custom 16S BMS PCB (TI BQ76952 + STM32G4):** Replace software BMS ODEs with real SPI cell-tap monitoring, 100 µΩ shunt Coulomb counting & NTC thermistors over **CAN-FD / micro-ROS**.", "sz": 12.2, "bullet": True, "bullet_color": "A4123F", "space_after": 6},
            {"text": "**2. 4-Quadrant BLDC Drives (VESC / ODrive):** Measure real DC-link regenerative current spikes during ball-screw mast lowering vs. wheel braking.", "sz": 12.2, "bullet": True, "bullet_color": "A4123F", "space_after": 6},
            {"text": "**3. ROS 2 `Nav2` + `ros2_control` AMRs:** Deploy `/task_assignment` & PoNR guardian directly onto physical differential-drive prototypes.", "sz": 12.2, "bullet": True, "bullet_color": "A4123F", "space_after": 6},
            {"text": "**4. Adaptive Conformal Inference (ACI) & V2G:** Time-varying tariff optimization and pack-to-microgrid peak buffering.", "sz": 12.2, "bullet": True, "bullet_color": "A4123F", "space_after": 0},
        ],
        fill_hex="FFFFFF", line_hex="A4123F", line_pt=1.6, round_rect=True
    )
    s16.add_textbox(
        6.78, 5.62, 6.18, 1.36,
        [
            {"text": "Thank You!  |  Questions & Live Digital Twin Demo", "sz": 16.5, "bold": True, "color": "FFFFFF", "align": "ctr", "space_after": 4},
            {"text": "74/74 Unit Tests Passing  •  ROS 2 Humble Docker Stack Ready", "sz": 12, "color": "99F6E4", "align": "ctr", "space_after": 0},
        ],
        fill_hex="0F172A", line_hex="0D9488", line_pt=1.8, round_rect=True, anchor="ctr"
    )
    s16.set_notes("Conclude by connecting our verified ROS 2 software architecture directly to physical ECE embedded hardware (TI BQ76952 16S AFE + STM32G4 over CAN-FD + VESC 4-quadrant BLDC drives) and invite questions.")
    slides.append(s16)

    return slides


# =============================================================================
# OPENXML PPTX PACKAGING BOILERPLATE
# =============================================================================
THEME_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="AmritaSwarmTheme">
  <a:themeElements>
    <a:clrScheme name="Custom">
      <a:dk1><a:srgbClr val="0F172A"/></a:dk1>
      <a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>
      <a:dk2><a:srgbClr val="1E293B"/></a:dk2>
      <a:lt2><a:srgbClr val="F8FAFC"/></a:lt2>
      <a:accent1><a:srgbClr val="0D9488"/></a:accent1>
      <a:accent2><a:srgbClr val="A4123F"/></a:accent2>
      <a:accent3><a:srgbClr val="2563EB"/></a:accent3>
      <a:accent4><a:srgbClr val="D97706"/></a:accent4>
      <a:accent5><a:srgbClr val="059669"/></a:accent5>
      <a:accent6><a:srgbClr val="7C3AED"/></a:accent6>
      <a:hlink><a:srgbClr val="2563EB"/></a:hlink>
      <a:folHlink><a:srgbClr val="7C3AED"/></a:folHlink>
    </a:clrScheme>
    <a:fontScheme name="CalibriScheme">
      <a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>
      <a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>
    </a:fontScheme>
    <a:fmtScheme name="Standard">
      <a:fillStyleLst>
        <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
        <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
        <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
      </a:fillStyleLst>
      <a:lnStyleLst>
        <a:ln w="9525" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
        <a:ln w="25400" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
        <a:ln w="38100" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:prstDash val="solid"/></a:ln>
      </a:lnStyleLst>
      <a:effectStyleLst>
        <a:effectStyle><a:effectLst/></a:effectStyle>
        <a:effectStyle><a:effectLst/></a:effectStyle>
        <a:effectStyle><a:effectLst/></a:effectStyle>
      </a:effectStyleLst>
      <a:bgFillStyleLst>
        <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
        <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
        <a:solidFill><a:schemeClr val="phClr"/></a:solidFill>
      </a:bgFillStyleLst>
    </a:fmtScheme>
  </a:themeElements>
  <a:objectDefaults/>
  <a:extraClrSchemeLst/>
</a:theme>"""

SLIDE_MASTER_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
             xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    </p:spTree>
  </p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst>
    <p:sldLayoutId id="2147483649" r:id="rId1"/>
  </p:sldLayoutIdLst>
  <p:txStyles>
    <p:titleStyle><a:lvl1pPr algn="l"><a:defRPr sz="3200" b="1"/></a:lvl1pPr></p:titleStyle>
    <p:bodyStyle><a:lvl1pPr algn="l"><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle>
    <p:otherStyle><a:lvl1pPr algn="l"><a:defRPr sz="1400"/></a:lvl1pPr></p:otherStyle>
  </p:txStyles>
</p:sldMaster>"""

SLIDE_LAYOUT_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
             xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
             xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
             type="blank" preserve="1">
  <p:cSld name="Blank">
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    </p:spTree>
  </p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>"""

NOTES_MASTER_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notesMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
               xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
               xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    </p:spTree>
  </p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
</p:notesMaster>"""


def make_notes_slide_xml(notes_text: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
        '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
        '<p:spPr><a:xfrm><a:off x="685800" y="1143000"/><a:ext cx="5486400" cy="6858000"/></a:xfrm></p:spPr>'
        f'<p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="en-US" sz="1200"/><a:t>{escape(notes_text)}</a:t></a:r></a:p></p:txBody>'
        "</p:sp></p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>"
    )


def write_pptx(slides):
    os.makedirs(os.path.dirname(OUT_PPTX), exist_ok=True)
    files = {}

    # 1. Root _rels/.rels
    files["_rels/.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>"
    )

    files["docProps/core.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        "<dc:title>23ECE436 End Semester Presentation — Battery-Aware Autonomous Warehouse Swarm</dc:title>"
        "<dc:creator>A Somesh Ayyappan, Hari Shankar N, Nandakrishna J</dc:creator>"
        "</cp:coreProperties>"
    )

    files["docProps/app.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>Microsoft Office PowerPoint</Application>"
        "<PresentationFormat>Widescreen</PresentationFormat>"
        f"<Slides>{len(slides)}</Slides>"
        f"<Notes>{len(slides)}</Notes>"
        "</Properties>"
    )

    # 2. Presentation & Master/Layout/Theme
    sld_id_entries = "".join(
        f'<p:sldId id="{256 + i}" r:id="rId{10 + i}"/>' for i in range(1, len(slides) + 1)
    )
    files["ppt/presentation.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        '<p:notesMasterIdLst><p:notesMasterId id="2147483660" r:id="rId2"/></p:notesMasterIdLst>'
        f"<p:sldIdLst>{sld_id_entries}</p:sldIdLst>"
        f'<p:sldSz cx="{SLIDE_CX}" cy="{SLIDE_CY}"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        "<p:defaultTextStyle/>"
        "</p:presentation>"
    )

    pres_rels = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="notesMasters/notesMaster1.xml"/>',
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/presProps" Target="presProps.xml"/>',
        '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/viewProps" Target="viewProps.xml"/>',
        '<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/tableStyles" Target="tableStyles.xml"/>',
        '<Relationship Id="rId6" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>',
    ] + [
        f'<Relationship Id="rId{10 + i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        for i in range(1, len(slides) + 1)
    ]
    files["ppt/_rels/presentation.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{"".join(pres_rels)}</Relationships>'
    )

    files["ppt/presProps.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:presentationPr xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>'
    )
    files["ppt/viewProps.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<p:viewPr xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>'
    )
    files["ppt/tableStyles.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>'
    )
    files["ppt/theme/theme1.xml"] = THEME_XML
    files["ppt/slideMasters/slideMaster1.xml"] = SLIDE_MASTER_XML
    files["ppt/slideMasters/_rels/slideMaster1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )
    files["ppt/slideLayouts/slideLayout1.xml"] = SLIDE_LAYOUT_XML
    files["ppt/slideLayouts/_rels/slideLayout1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        "</Relationships>"
    )
    files["ppt/notesMasters/notesMaster1.xml"] = NOTES_MASTER_XML
    files["ppt/notesMasters/_rels/notesMaster1.xml.rels"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )

    content_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/ppt/presProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presProps+xml"/>',
        '<Override PartName="/ppt/viewProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml"/>',
        '<Override PartName="/ppt/tableStyles.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.tableStyles+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    ]

    media_bytes = {}
    for idx, sld in enumerate(slides, start=1):
        files[f"ppt/slides/slide{idx}.xml"] = sld.to_xml()
        sld_rels = [
            '<Relationship Id="rIdLayout" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>',
            f'<Relationship Id="rIdNotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>',
        ]
        for rid, media_name, src_path in sld.images:
            sld_rels.append(
                f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{media_name}"/>'
            )
            with open(src_path, "rb") as mf:
                media_bytes[f"ppt/media/{media_name}"] = mf.read()

        files[f"ppt/slides/_rels/slide{idx}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{"".join(sld_rels)}</Relationships>'
        )
        files[f"ppt/notesSlides/notesSlide{idx}.xml"] = make_notes_slide_xml(sld.notes_text)
        files[f"ppt/notesSlides/_rels/notesSlide{idx}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
            f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{idx}.xml"/>'
            "</Relationships>"
        )
        content_overrides.append(
            f'<Override PartName="/ppt/slides/slide{idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
        content_overrides.append(
            f'<Override PartName="/ppt/notesSlides/notesSlide{idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
        )

    files["[Content_Types].xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        f'{"".join(content_overrides)}</Types>'
    )

    # Validate every XML part before writing ZIP!
    for name, xml_str in files.items():
        ET.fromstring(xml_str.encode("utf-8"))

    with zipfile.ZipFile(OUT_PPTX, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, xml_str in files.items():
            zout.writestr(name, xml_str.encode("utf-8"))
        for mname, raw in media_bytes.items():
            zout.writestr(mname, raw)

    print(f"Built {OUT_PPTX} ({os.path.getsize(OUT_PPTX):,} bytes, {len(slides)} slides, {len(media_bytes)} embedded images)")


if __name__ == "__main__":
    write_pptx(build_all_slides())
