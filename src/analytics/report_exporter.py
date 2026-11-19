"""Report exporter: Markdown + self-contained HTML (embedded PNG charts) + styled Power BI Excel workbook."""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import markdown as md_lib
import pandas as pd
from docx import Document as DocxDocument
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.llm.factory import get_pro_llm, has_valid_api_key

REPORT_FONT_FAMILY = "Adelaide"

# Editorial Monochrome Palette (Luxury Minimalist)
MONO_INK_HEX = "111111"        # Deep obsidian (Title, H1, table headers, bullets)
MONO_CHARCOAL_HEX = "262626"   # Charcoal (H2, strong labels)
MONO_BODY_HEX = "333333"       # Graphite body copy
MONO_MUTED_HEX = "666666"      # Muted ash (metadata, captions)
MONO_BORDER_HEX = "D9D9D9"     # Hairline border
MONO_SURFACE_HEX = "F5F5F5"    # Soft neutral tint (alternating rows, callouts)
MONO_WHITE_HEX = "FFFFFF"      # Pure white

MONO_INK_RGB = RGBColor(0x11, 0x11, 0x11)
MONO_CHARCOAL_RGB = RGBColor(0x26, 0x26, 0x26)
MONO_BODY_RGB = RGBColor(0x33, 0x33, 0x33)
MONO_MUTED_RGB = RGBColor(0x66, 0x66, 0x66)
MONO_WHITE_RGB = RGBColor(0xFF, 0xFF, 0xFF)


def _records_to_markdown(records: List[Dict[str, Any]], max_rows: int = 50) -> str:
    if not records:
        return "_(Không có dữ liệu)_"
    cols = list(records[0].keys())
    header = "| " + " | ".join(str(c) for c in cols) + " |"
    sep = "| " + " | ".join("---" for _ in cols) + " |"
    lines = [header, sep]
    for row in records[:max_rows]:
        vals = [str(row.get(c, "")).replace("\n", " ").replace("|", "\\|") for c in cols]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines)


def generate_executive_insights(
    dataset_name: str,
    profile_raw: Dict[str, Any],
    profile: Dict[str, Any],
    cleaning_report: Dict[str, Any],
    charts: List[Dict[str, Any]],
    star_schema: Dict[str, Any],
    use_llm: bool = True,
) -> Dict[str, Any]:
    """Generate executive summary & chart-paired insights using Gemini Pro (or deterministic fallback)."""
    # Build deterministic factual baseline first
    overview_bullets = [
        (
            f"**Quy mô & Chất lượng dữ liệu**: Tập dữ liệu `{dataset_name}` ban đầu gồm **{profile_raw['rows']:,} dòng × {profile_raw['columns']} cột**, "
            f"có **{cleaning_report['duplicates_removed']} dòng trùng lặp** và **{profile_raw['total_null_cells']:,} ô null**. "
            f"Sau làm sạch còn **{cleaning_report['rows_after']:,} dòng** và **{cleaning_report['remaining_null_cells']} ô null**."
        ),
        (
            f"**Kiểm tra Ngoại lai (Outliers)**: Phát hiện tổng cộng "
            f"**{sum(o['iqr_outlier_count'] for o in cleaning_report.get('outliers_detected', []))} điểm ngoại lai** theo quy tắc IQR "
            f"trên các biến định lượng; đã trực quan hóa rõ trên Boxplot để kiểm chứng nghiệp vụ."
        ),
        (
            f"**Mô hình Star Schema (Power BI)**: Đã tự động chuẩn hóa thành bảng Fact `{star_schema['fact_table']}`, "
            f"bảng `DimDate` bắt buộc ({star_schema['dim_date_range']}), cùng "
            f"**{len(star_schema['tables']) - 2} bảng Dimension** với quan hệ chuẩn `1 → * (Active; Single)`."
        ),
    ]

    chart_insights = [
        {
            "chart_id": c["id"],
            "title": c["title"],
            "filename": c["filename"],
            "file_path": c["file_path"],
            "insight": c["key_finding"],
        }
        for c in charts
    ]

    if use_llm and has_valid_api_key():
        try:
            llm = get_pro_llm(temperature=0.15)
            payload = {
                "dataset_name": dataset_name,
                "rows_before": cleaning_report["rows_before"],
                "rows_after": cleaning_report["rows_after"],
                "duplicates_removed": cleaning_report["duplicates_removed"],
                "describe_numeric": profile.get("describe_numeric", []),
                "describe_categorical": profile.get("describe_categorical", []),
                "outliers": cleaning_report.get("outliers_detected", []),
                "charts": [
                    {"id": c["id"], "title": c["title"], "key_finding": c["key_finding"]}
                    for c in charts
                ],
                "star_schema_tables": [t["table_name"] for t in star_schema.get("tables", [])],
            }
            prompt = (
                "Bạn là Senior Data Analyst. Dựa hoàn toàn vào số liệu thực tế từ `.info()`, `.describe()`, `.describe('O')` và các biểu đồ EDA dưới đây "
                "(tuyệt đối không bịa thêm số liệu), hãy viết:\n"
                "1. `overview_bullets`: 4-5 gạch đầu dòng tổng hợp các insights quan trọng nhất bằng tiếng Việt (có số liệu cụ thể, nêu rõ What -> Evidence -> So What).\n"
                "2. `chart_commentary`: dictionary ánh xạ `chart_id` -> 2-3 câu phân tích sâu sắc hơn gắn liền với biểu đồ đó.\n\n"
                f"Dữ liệu phân tích (JSON): {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"
                "CHỈ trả về JSON hợp lệ theo schema:\n"
                '{"overview_bullets": ["..."], "chart_commentary": {"correlation_heatmap": "..."}}'
            )
            resp = llm.invoke(prompt)
            text = str(resp.content).strip()
            start = text.find("{")
            end = text.rfind("}")
            if start != -1 and end != -1:
                parsed = json.loads(text[start : end + 1])
                if isinstance(parsed.get("overview_bullets"), list) and parsed["overview_bullets"]:
                    overview_bullets = [str(b) for b in parsed["overview_bullets"]]
                commentary_map = parsed.get("chart_commentary", {})
                if isinstance(commentary_map, dict):
                    for item in chart_insights:
                        if item["chart_id"] in commentary_map and commentary_map[item["chart_id"]]:
                            item["insight"] = str(commentary_map[item["chart_id"]])
        except Exception:
            pass

    return {
        "overview_bullets": overview_bullets,
        "chart_insights": chart_insights,
    }


def _export_excel_documentation(
    excel_path: Path,
    data_dictionary: List[Dict[str, str]],
    relationships: List[Dict[str, str]],
    feature_groups: List[Dict[str, Any]],
    cleaning_report: Dict[str, Any],
    profile: Dict[str, Any],
    dim_date_csv: Path | None = None,
    kpi_report: Optional[Dict[str, Any]] = None,
) -> Path:
    """Create a styled Power BI Documentation Excel workbook matching user's reference visuals."""
    wb = Workbook()
    # Remove default sheet
    wb.remove(wb.active)

    header_fill = PatternFill(start_color=MONO_INK_HEX, end_color=MONO_INK_HEX, fill_type="solid")
    header_font = Font(name=REPORT_FONT_FAMILY, size=10.5, bold=True, color=MONO_WHITE_HEX)
    alt_fill = PatternFill(start_color=MONO_SURFACE_HEX, end_color=MONO_SURFACE_HEX, fill_type="solid")
    white_fill = PatternFill(start_color=MONO_WHITE_HEX, end_color=MONO_WHITE_HEX, fill_type="solid")
    body_font = Font(name=REPORT_FONT_FAMILY, size=10, color=MONO_BODY_HEX)
    thin_side = Side(border_style="thin", color=MONO_BORDER_HEX)
    cell_border = Border(top=thin_side, bottom=thin_side)

    def write_styled_sheet(sheet_name: str, df_data: pd.DataFrame) -> None:
        ws = wb.create_sheet(title=sheet_name[:31])
        if df_data.empty:
            ws.append(["Không có dữ liệu"])
            return
        headers = df_data.columns.tolist()
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            c = ws.cell(row=1, column=col_idx)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            c.border = cell_border
        ws.row_dimensions[1].height = 24

        for row_idx, record in enumerate(df_data.itertuples(index=False), start=2):
            ws.append(["" if pd.isna(v) else v for v in record])
            fill = alt_fill if row_idx % 2 == 0 else white_fill
            for col_idx in range(1, len(headers) + 1):
                c = ws.cell(row=row_idx, column=col_idx)
                c.fill = fill
                c.font = body_font
                c.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                c.border = cell_border

        # Auto-fit column widths reasonably
        for col_idx, col_name in enumerate(headers, start=1):
            max_len = len(str(col_name))
            for val in df_data[col_name].astype(str).head(100):
                max_len = max(max_len, min(len(val), 58))
            ws.column_dimensions[get_column_letter(col_idx)].width = max(14, max_len + 4)
        ws.freeze_panes = "A2"

    write_styled_sheet("Data_Dictionary", pd.DataFrame(data_dictionary))
    write_styled_sheet("Model_Relationship", pd.DataFrame(relationships))

    fg_rows = []
    for grp in feature_groups:
        for col_item in grp.get("columns", []):
            fg_rows.append(
                {
                    "Nhóm cột (Feature Group)": grp.get("group_name", ""),
                    "Mục đích EDA": grp.get("purpose", ""),
                    "Tên cột": col_item.get("column", ""),
                    "Ý nghĩa & Ghi chú EDA": col_item.get("meaning", ""),
                }
            )
    write_styled_sheet("Feature_Groups", pd.DataFrame(fg_rows))

    if dim_date_csv and dim_date_csv.exists():
        write_styled_sheet("DimDate_Sample", pd.read_csv(dim_date_csv).head(60))

    write_styled_sheet("Cleaning_Log", pd.DataFrame(cleaning_report.get("actions", [])))
    write_styled_sheet("EDA_Describe_Numeric", pd.DataFrame(profile.get("describe_numeric", [])))
    write_styled_sheet("EDA_Describe_Categorical", pd.DataFrame(profile.get("describe_categorical", [])))
    if kpi_report:
        write_styled_sheet("Core_KPIs", pd.DataFrame(kpi_report.get("core_kpis", [])))
        write_styled_sheet("Recommended_New_KPIs", pd.DataFrame(kpi_report.get("recommended_derived_kpis", [])))

    wb.save(excel_path)
    return excel_path


def _embed_image_base64(image_path: str | Path) -> str:
    p = Path(image_path)
    if not p.exists():
        return ""
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _docx_set_cell_shading(cell, hex_color: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def _docx_set_cell_margins(cell, top: int = 90, bottom: int = 90, left: int = 120, right: int = 120) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def _docx_apply_font(
    run,
    font_name: str = REPORT_FONT_FAMILY,
    size_pt: float | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    color_rgb: RGBColor | None = None,
) -> None:
    """Explicitly apply font across ASCII, HAnsi, EastAsia and CS scripts for full Word compatibility."""
    run.font.name = font_name
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color_rgb is not None:
        run.font.color.rgb = color_rgb

    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        r_fonts.set(qn(attr), font_name)


def _docx_set_paragraph_bottom_border(paragraph, color_hex: str = MONO_INK_HEX, sz: str = "8") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color_hex)
    p_bdr.append(bottom)
    p_pr.append(p_bdr)


def _docx_set_editorial_table_borders(table, border_color: str = MONO_BORDER_HEX) -> None:
    """Minimalist editorial table borders: clean horizontal hairlines, no heavy vertical gridlines."""
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "bottom", "insideH"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "6" if edge in ("top", "bottom") else "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), MONO_INK_HEX if edge in ("top", "bottom") else border_color)
        borders.append(el)
    for edge in ("left", "right", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        borders.append(el)
    tbl_pr.append(borders)


def _docx_add_monochrome_bullet(
    doc: DocxDocument,
    text: str,
    lead_in: str = "",
    size_pt: float = 10.0,
) -> None:
    """Add a crisp monochrome editorial bullet with minimalist square marker and tight alignment."""
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.left_indent = Inches(0.24)
    pf.first_line_indent = Inches(-0.16)
    pf.space_before = Pt(1.5)
    pf.space_after = Pt(4)
    pf.line_spacing = 1.25

    marker = p.add_run("▪  ")
    _docx_apply_font(marker, REPORT_FONT_FAMILY, size_pt=size_pt - 1.5, bold=False, color_rgb=MONO_INK_RGB)

    if lead_in:
        r_lead = p.add_run(lead_in)
        _docx_apply_font(r_lead, REPORT_FONT_FAMILY, size_pt=size_pt, bold=True, color_rgb=MONO_INK_RGB)

    r_body = p.add_run(text)
    _docx_apply_font(r_body, REPORT_FONT_FAMILY, size_pt=size_pt, bold=False, color_rgb=MONO_BODY_RGB)


def _docx_add_insight_box(doc: DocxDocument, label: str, text: str) -> None:
    """Minimalist monochrome callout bar (soft neutral surface + thick obsidian left hairline)."""
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.rows[0].cells[0]
    _docx_set_cell_shading(cell, MONO_SURFACE_HEX)
    _docx_set_cell_margins(cell, top=110, bottom=110, left=180, right=160)

    # Thick obsidian left accent border, no other borders
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_bdr = OxmlElement("w:tcBorders")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "18")
    left.set(qn("w:space"), "0")
    left.set(qn("w:color"), MONO_INK_HEX)
    tc_bdr.append(left)
    for edge in ("top", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "none")
        tc_bdr.append(el)
    tc_pr.append(tc_bdr)

    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.28
    r_lbl = p.add_run(label)
    _docx_apply_font(r_lbl, REPORT_FONT_FAMILY, size_pt=9.5, bold=True, color_rgb=MONO_INK_RGB)
    r_txt = p.add_run(text)
    _docx_apply_font(r_txt, REPORT_FONT_FAMILY, size_pt=9.5, bold=False, color_rgb=MONO_BODY_RGB)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


def _docx_add_styled_table(
    doc: DocxDocument,
    records: List[Dict[str, Any]],
    max_rows: int = 60,
    font_size_pt: float = 8.5,
) -> None:
    if not records:
        p = doc.add_paragraph()
        r = p.add_run("(Không có dữ liệu)")
        _docx_apply_font(r, REPORT_FONT_FAMILY, size_pt=9.5, italic=True, color_rgb=MONO_MUTED_RGB)
        return

    headers = list(records[0].keys())
    display_rows = records[:max_rows]
    table = doc.add_table(rows=1 + len(display_rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_set_editorial_table_borders(table)

    # Header row (Obsidian #111111 + White Adelaide text)
    hdr_cells = table.rows[0].cells
    for col_idx, col_name in enumerate(headers):
        cell = hdr_cells[col_idx]
        _docx_set_cell_shading(cell, MONO_INK_HEX)
        _docx_set_cell_margins(cell, top=80, bottom=80, left=100, right=100)
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        run = p.add_run(str(col_name))
        _docx_apply_font(run, REPORT_FONT_FAMILY, size_pt=font_size_pt, bold=True, color_rgb=MONO_WHITE_RGB)

    # Body rows (alternating #F5F5F5 and #FFFFFF)
    for row_idx, rec in enumerate(display_rows, start=1):
        row_cells = table.rows[row_idx].cells
        bg = MONO_SURFACE_HEX if row_idx % 2 == 1 else MONO_WHITE_HEX
        for col_idx, col_name in enumerate(headers):
            cell = row_cells[col_idx]
            _docx_set_cell_shading(cell, bg)
            _docx_set_cell_margins(cell, top=65, bottom=65, left=100, right=100)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            val = rec.get(col_name, "")
            run = p.add_run("" if val is None else str(val))
            _docx_apply_font(run, REPORT_FONT_FAMILY, size_pt=font_size_pt, bold=False, color_rgb=MONO_BODY_RGB)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.space_after = Pt(4)


def _strip_md_bold(text: str) -> str:
    return text.replace("**", "").replace("`", "")


def _split_bullet_lead(bullet_md: str) -> tuple[str, str]:
    """Extract optional bold lead-in '**Title**: body' cleanly for crisp monochrome bullets."""
    clean = bullet_md.replace("`", "").strip()
    if clean.startswith("**") and "**" in clean[2:]:
        end_idx = clean.find("**", 2)
        lead = clean[2:end_idx].strip()
        rest = clean[end_idx + 2 :].lstrip(" :–—-").strip()
        return f"{lead}: ", rest
    return "", _strip_md_bold(clean)


def _export_docx_report(
    docx_path: Path,
    dataset_name: str,
    generated_at: str,
    insights: Dict[str, Any],
    profile_clean: Dict[str, Any],
    cleaning_report: Dict[str, Any],
    data_dictionary: List[Dict[str, str]],
    feature_groups: List[Dict[str, Any]],
    star_schema: Dict[str, Any],
    kpi_report: Optional[Dict[str, Any]] = None,
) -> Path:
    """Export a luxury minimalist monochrome Word (.docx) report in Adelaide font with embedded EDA charts."""
    doc = DocxDocument()

    # Balanced editorial page margins
    for section in doc.sections:
        section.top_margin = Inches(0.75)
        section.bottom_margin = Inches(0.75)
        section.left_margin = Inches(0.75)
        section.right_margin = Inches(0.75)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = REPORT_FONT_FAMILY
    normal_style.font.size = Pt(10)
    normal_style.font.color.rgb = MONO_BODY_RGB
    r_pr = normal_style._element.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        r_fonts.set(qn(attr), REPORT_FONT_FAMILY)

    def add_section_heading(text: str, level: int = 1) -> None:
        p = doc.add_paragraph()
        pf = p.paragraph_format
        if level == 1:
            pf.space_before = Pt(16)
            pf.space_after = Pt(8)
            pf.keep_with_next = True
            run = p.add_run(text.upper())
            _docx_apply_font(run, REPORT_FONT_FAMILY, size_pt=12.5, bold=True, color_rgb=MONO_INK_RGB)
            _docx_set_paragraph_bottom_border(p, color_hex=MONO_INK_HEX, sz="8")
        else:
            pf.space_before = Pt(11)
            pf.space_after = Pt(5)
            pf.keep_with_next = True
            run = p.add_run(text)
            _docx_apply_font(run, REPORT_FONT_FAMILY, size_pt=10.5, bold=True, color_rgb=MONO_CHARCOAL_RGB)

    # Editorial Title Header
    kicker_p = doc.add_paragraph()
    kicker_p.paragraph_format.space_before = Pt(0)
    kicker_p.paragraph_format.space_after = Pt(2)
    r_kicker = kicker_p.add_run("EXECUTIVE DATA & POWER BI MODEL REPORT")
    _docx_apply_font(r_kicker, REPORT_FONT_FAMILY, size_pt=8.5, bold=True, color_rgb=MONO_MUTED_RGB)

    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(6)
    r_title = title_p.add_run(f"Báo Cáo Phân Tích Dữ Liệu, EDA & Star Schema — {dataset_name}")
    _docx_apply_font(r_title, REPORT_FONT_FAMILY, size_pt=17.5, bold=True, color_rgb=MONO_INK_RGB)
    _docx_set_paragraph_bottom_border(title_p, color_hex=MONO_INK_HEX, sz="14")

    meta_p = doc.add_paragraph()
    meta_p.paragraph_format.space_before = Pt(2)
    meta_p.paragraph_format.space_after = Pt(12)
    r_meta = meta_p.add_run(
        f"Ngày xuất: {generated_at}   |   Hệ thống: AI Data Analyst Agent (LangChain · Google Gemini)"
    )
    _docx_apply_font(r_meta, REPORT_FONT_FAMILY, size_pt=9.0, italic=True, color_rgb=MONO_MUTED_RGB)

    # 1. Executive Insights
    add_section_heading("1. Tóm tắt điều hành & Insights chính", level=1)
    for bullet in insights.get("overview_bullets", []):
        lead, body = _split_bullet_lead(bullet)
        _docx_add_monochrome_bullet(doc, text=body, lead_in=lead)

    # 2. EDA Charts & Paired Insights
    add_section_heading("2. Kết quả EDA Trực quan hóa & Insights kèm Biểu đồ", level=1)
    for idx, item in enumerate(insights.get("chart_insights", []), start=1):
        add_section_heading(f"2.{idx}. {item['title']}", level=2)
        _docx_add_insight_box(doc, label="Insight chính — ", text=_strip_md_bold(item.get("insight", "")))

        chart_file = Path(item.get("file_path", ""))
        if chart_file.exists():
            pic_p = doc.add_paragraph()
            pic_p.paragraph_format.space_before = Pt(2)
            pic_p.paragraph_format.space_after = Pt(10)
            pic_p.add_run().add_picture(str(chart_file), width=Inches(6.4))

    # 3. Data Cleaning & Outliers
    add_section_heading("3. Nhật ký Làm sạch Dữ liệu & Kiểm tra Ngoại lai", level=1)
    _docx_add_monochrome_bullet(
        doc,
        lead_in="Quy mô dữ liệu gốc: ",
        text=f"{cleaning_report['rows_before']:,} dòng × {cleaning_report['cols_before']} cột",
    )
    _docx_add_monochrome_bullet(
        doc,
        lead_in="Sau khử trùng lặp hoàn toàn (Auto Pre-Dedup): ",
        text=(
            f"{cleaning_report.get('rows_after_dedup', cleaning_report['rows_after']):,} dòng × "
            f"{cleaning_report.get('cols_after_dedup', cleaning_report['cols_before'])} cột "
            f"(đã tự động xóa {cleaning_report.get('duplicate_columns_removed_count', 0)} cột trùng hoàn toàn & "
            f"{cleaning_report['duplicates_removed']} dòng trùng hoàn toàn)"
        ),
    )
    _docx_add_monochrome_bullet(
        doc,
        lead_in="Quy mô sau làm sạch hoàn chỉnh: ",
        text=(
            f"{cleaning_report['rows_after']:,} dòng × {cleaning_report['cols_after']} cột · "
            f"Chuẩn hóa {cleaning_report['fake_nulls_normalized']} ô null giả · "
            f"Còn lại {cleaning_report['remaining_null_cells']} ô null"
        ),
    )

    add_section_heading("3.1. Chi tiết các bước làm sạch", level=2)
    _docx_add_styled_table(doc, cleaning_report.get("actions", []), font_size_pt=8.5)

    add_section_heading("3.2. Bảng thống kê Ngoại lai (IQR & Z-Score)", level=2)
    _docx_add_styled_table(doc, cleaning_report.get("outliers_detected", []), font_size_pt=7.5)

    # 4. Profiling (.info, .describe, .describe('O'))
    add_section_heading("4. Khám phá Cấu trúc Dữ liệu (.info(), .describe(), .describe('O'))", level=1)
    add_section_heading("4.1. df.info() — Sau làm sạch", level=2)
    info_tbl = doc.add_table(rows=1, cols=1)
    info_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    info_cell = info_tbl.rows[0].cells[0]
    _docx_set_cell_shading(info_cell, MONO_SURFACE_HEX)
    _docx_set_cell_margins(info_cell, top=100, bottom=100, left=140, right=140)
    info_p = info_cell.paragraphs[0]
    info_p.paragraph_format.space_before = Pt(0)
    info_p.paragraph_format.space_after = Pt(0)
    info_run = info_p.add_run(profile_clean.get("info_text", "").strip())
    _docx_apply_font(info_run, "Consolas", size_pt=8.0, color_rgb=MONO_CHARCOAL_RGB)
    doc.add_paragraph()

    add_section_heading("4.2. df.describe() — Biến định lượng", level=2)
    _docx_add_styled_table(doc, profile_clean.get("describe_numeric", []), font_size_pt=8.0)

    add_section_heading("4.3. df.describe(include='O') — Biến phân loại / chuỗi", level=2)
    _docx_add_styled_table(doc, profile_clean.get("describe_categorical", []), font_size_pt=7.5)

    # 5. Feature Grouping
    add_section_heading("5. Phân nhóm Cột phục vụ EDA (Feature Grouping)", level=1)
    for grp in feature_groups:
        add_section_heading(grp.get("group_name", "Nhóm cột"), level=2)
        if grp.get("purpose"):
            pp = doc.add_paragraph()
            pp.paragraph_format.space_before = Pt(0)
            pp.paragraph_format.space_after = Pt(4)
            r_purp = pp.add_run(grp["purpose"])
            _docx_apply_font(r_purp, REPORT_FONT_FAMILY, size_pt=9.2, italic=True, color_rgb=MONO_MUTED_RGB)
        for col_item in grp.get("columns", []):
            _docx_add_monochrome_bullet(
                doc,
                lead_in=f"{col_item.get('column', '')}: ",
                text=str(col_item.get("meaning", "")),
                size_pt=9.5,
            )

    # 6. Power BI Data Dictionary
    add_section_heading("6. Data Dictionary (Chuẩn kiểu dữ liệu Power BI)", level=1)
    _docx_add_styled_table(doc, data_dictionary, font_size_pt=8.5)

    # 7. Star Schema & Model Relationship
    add_section_heading("7. Thiết kế Star Schema (Dim - Fact), DimDate & Model Relationship", level=1)
    _docx_add_monochrome_bullet(
        doc,
        lead_in="Bảng Fact trung tâm: ",
        text=str(star_schema["fact_table"]),
    )
    _docx_add_monochrome_bullet(
        doc,
        lead_in="Bảng DimDate bắt buộc: ",
        text=f"{star_schema['dim_date_range']} ({', '.join(star_schema.get('dim_date_columns', []))})",
    )

    add_section_heading("7.1. Danh sách các bảng Dim & Fact đã xuất", level=2)
    _docx_add_styled_table(
        doc,
        [
            {
                "Tên bảng": t["table_name"],
                "Loại bảng": t["table_type"],
                "Số dòng": t["rows"],
                "Các cột": ", ".join(t["columns"]),
            }
            for t in star_schema.get("tables", [])
        ],
        font_size_pt=8.0,
    )

    add_section_heading("7.2. Bảng cấu trúc Model Relationship (Power BI)", level=2)
    _docx_add_styled_table(doc, star_schema.get("relationships", []), font_size_pt=8.0)

    # 8. Core KPIs & Recommended Derived KPIs (RAG + AI)
    if kpi_report:
        add_section_heading("8. Hệ thống KPIs Cốt lõi & Đề xuất KPIs Tạo thêm (RAG + AI)", level=1)
        rag_srcs = kpi_report.get("rag_sources_consulted") or []
        if rag_srcs:
            _docx_add_monochrome_bullet(
                doc,
                lead_in="Nguồn tri thức RAG đã tham chiếu: ",
                text=", ".join(rag_srcs),
                size_pt=9.5,
            )
        _docx_add_monochrome_bullet(
            doc,
            lead_in="Tổng hợp nhanh: ",
            text=(
                f"Đã trích xuất {len(kpi_report.get('core_kpis', []))} KPI cốt lõi hiện có và "
                f"đề xuất {len(kpi_report.get('recommended_derived_kpis', []))} KPI tạo mới kèm công thức DAX / SQL & hướng dẫn chuyển hóa dữ liệu."
            ),
            size_pt=9.5,
        )

        add_section_heading("8.1. Các KPIs Cốt lõi hiện có trong dữ liệu", level=2)
        _docx_add_styled_table(doc, kpi_report.get("core_kpis", []), font_size_pt=7.8)

        add_section_heading("8.2. Đề xuất KPIs Tạo thêm (Công thức DAX / SQL & Chuyển hóa dữ liệu)", level=2)
        _docx_add_styled_table(doc, kpi_report.get("recommended_derived_kpis", []), font_size_pt=7.2)

    doc.save(str(docx_path))
    return docx_path


def export_full_report(
    output_dir: str | Path,
    dataset_name: str,
    profile_raw: Dict[str, Any],
    profile_clean: Dict[str, Any],
    cleaning_report: Dict[str, Any],
    data_dictionary: List[Dict[str, str]],
    feature_groups: List[Dict[str, Any]],
    star_schema: Dict[str, Any],
    charts: List[Dict[str, Any]],
    use_llm_insights: bool = True,
    kpi_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Export Markdown report, self-contained HTML report (embedded PNG charts), and Power BI Excel workbook."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    insights = generate_executive_insights(
        dataset_name=dataset_name,
        profile_raw=profile_raw,
        profile=profile_clean,
        cleaning_report=cleaning_report,
        charts=charts,
        star_schema=star_schema,
        use_llm=use_llm_insights,
    )

    # ------------------------------------------------------------------
    # 1. Build Markdown Report
    # ------------------------------------------------------------------
    md_sections: List[str] = [
        f"# Báo Cáo Phân Tích Dữ Liệu, EDA & Thiết Kế Power BI Data Model — `{dataset_name}`",
        f"_Ngày tạo báo cáo: {generated_at} | Tự động hóa bởi AI Data Analyst Agent (LangChain + Google Gemini)_",
        "",
        "## 1. Tóm tắt điều hành & Insights chính (Executive Insights)",
    ]
    for bullet in insights["overview_bullets"]:
        md_sections.append(f"- {bullet}")

    md_sections.extend(
        [
            "",
            "## 2. Kết quả EDA Trực quan hóa & Insights kèm Biểu đồ",
            "Mỗi insight dưới đây được chứng minh trực tiếp bằng biểu đồ Python tương ứng:",
            "",
        ]
    )
    for idx, item in enumerate(insights["chart_insights"], start=1):
        md_sections.extend(
            [
                f"### 2.{idx}. {item['title']}",
                f"> **Insight rút ra:** {item['insight']}",
                "",
                f"![{item['title']}](charts/{item['filename']})",
                "",
            ]
        )

    md_sections.extend(
        [
            "## 3. Nhật ký Làm sạch Dữ liệu (Data Cleaning & Outliers)",
            f"- **Dữ liệu gốc**: `{cleaning_report['rows_before']:,}` dòng × `{cleaning_report['cols_before']}` cột",
            (
                f"- **Sau khử trùng lặp hoàn toàn (Auto Pre-Dedup)**: "
                f"`{cleaning_report.get('rows_after_dedup', cleaning_report['rows_after']):,}` dòng × "
                f"`{cleaning_report.get('cols_after_dedup', cleaning_report['cols_before'])}` cột "
                f"(đã tự động xóa `{cleaning_report.get('duplicate_columns_removed_count', 0)}` cột trùng hoàn toàn & `{cleaning_report['duplicates_removed']}` dòng trùng hoàn toàn)"
            ),
            f"- **Sau làm sạch hoàn chỉnh**: `{cleaning_report['rows_after']:,}` dòng × `{cleaning_report['cols_after']}` cột",
            f"- **Null giả đã chuẩn hóa**: `{cleaning_report['fake_nulls_normalized']}` ô | **Null còn lại**: `{cleaning_report['remaining_null_cells']}` ô",
            "",
            _records_to_markdown(cleaning_report.get("actions", [])),
            "",
            "### 3.1. Bảng thống kê Ngoại lai (IQR & Z-Score)",
            _records_to_markdown(cleaning_report.get("outliers_detected", [])),
            "",
            "## 4. Khám phá Cấu trúc Dữ liệu (`.info()`, `.describe()`, `.describe('O')`)",
            "### 4.1. `df.info()` (Sau làm sạch)",
            "```text",
            profile_clean.get("info_text", "").strip(),
            "```",
            "",
            "### 4.2. `df.describe()` (Biến định lượng)",
            _records_to_markdown(profile_clean.get("describe_numeric", [])),
            "",
            "### 4.3. `df.describe(include='O')` (Biến phân loại / chuỗi)",
            _records_to_markdown(profile_clean.get("describe_categorical", [])),
            "",
            "## 5. Phân nhóm Cột phục vụ EDA (Feature Grouping)",
        ]
    )
    for grp in feature_groups:
        md_sections.append(f"### {grp.get('group_name', 'Nhóm cột')}")
        if grp.get("purpose"):
            md_sections.append(f"_{grp['purpose']}_")
        md_sections.append("")
        for c in grp.get("columns", []):
            md_sections.append(f"- **`{c.get('column')}`**: {c.get('meaning')}")
        md_sections.append("")

    md_sections.extend(
        [
            "## 6. Data Dictionary (Chuẩn kiểu dữ liệu Power BI)",
            _records_to_markdown(data_dictionary),
            "",
            "## 7. Thiết kế Star Schema (Dim - Fact), DimDate & Model Relationship",
            f"- **Bảng Fact chính**: `{star_schema['fact_table']}`",
            f"- **Bảng `DimDate` (Bắt buộc)**: Phủ khoảng `{star_schema['dim_date_range']}` gồm đầy đủ 8 cột chuẩn: "
            + ", ".join(f"`{c}`" for c in star_schema.get("dim_date_columns", [])),
            "",
            "### 7.1. Danh sách các bảng Dim & Fact đã xuất (CSV sẵn sàng nạp Power BI)",
            _records_to_markdown(
                [
                    {
                        "Tên bảng": t["table_name"],
                        "Loại bảng": t["table_type"],
                        "Số dòng": t["rows"],
                        "Các cột": ", ".join(t["columns"]),
                    }
                    for t in star_schema.get("tables", [])
                ]
            ),
            "",
            "### 7.2. Bảng cấu trúc Model Relationship (Power BI)",
            _records_to_markdown(star_schema.get("relationships", [])),
            "",
        ]
    )

    if kpi_report:
        rag_srcs = kpi_report.get("rag_sources_consulted") or []
        md_sections.extend(
            [
                "## 8. Hệ thống KPIs Cốt lõi & Đề xuất KPIs Tạo thêm (RAG + AI)",
                f"- **Nguồn tri thức RAG đã tham chiếu**: {', '.join(f'`{s}`' for s in rag_srcs) if rag_srcs else 'Phân tích tự động theo cấu trúc cột'}",
                f"- **Tổng hợp**: Đã trích xuất **{len(kpi_report.get('core_kpis', []))} KPI cốt lõi** và đề xuất **{len(kpi_report.get('recommended_derived_kpis', []))} KPI tạo mới** kèm công thức DAX / SQL & bước chuyển hóa dữ liệu.",
                "",
                "### 8.1. Các KPIs Cốt lõi hiện có trong dữ liệu",
                _records_to_markdown(kpi_report.get("core_kpis", [])),
                "",
                "### 8.2. Đề xuất KPIs Tạo thêm (Công thức DAX / SQL & Chuyển hóa dữ liệu)",
                _records_to_markdown(kpi_report.get("recommended_derived_kpis", [])),
                "",
            ]
        )

    markdown_text = "\n".join(md_sections)
    md_path = out_path / "report.md"
    md_path.write_text(markdown_text, encoding="utf-8")

    # ------------------------------------------------------------------
    # 2. Build Self-Contained HTML Report (base64-embedded charts)
    # ------------------------------------------------------------------
    html_body = md_lib.markdown(
        markdown_text,
        extensions=["tables", "fenced_code"],
    )
    # Replace relative chart img src with base64 embedded data URIs
    for c in charts:
        data_uri = _embed_image_base64(c["file_path"])
        if data_uri:
            html_body = html_body.replace(f'src="charts/{c["filename"]}"', f'src="{data_uri}"')

    html_doc = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Báo Cáo EDA & Power BI Model — {html.escape(dataset_name)}</title>
  <style>
    * {{
      box-sizing: border-box;
    }}
    body {{
      font-family: '{REPORT_FONT_FAMILY}', 'Segoe UI', system-ui, -apple-system, sans-serif;
      color: #333333;
      background: #f5f5f5;
      margin: 0;
      padding: 36px 24px;
      line-height: 1.68;
      -webkit-font-smoothing: antialiased;
    }}
    .container {{
      max-width: 1040px;
      margin: 0 auto;
      background: #ffffff;
      padding: 52px 58px;
      border: 1px solid #e5e5e5;
    }}
    h1 {{
      font-family: '{REPORT_FONT_FAMILY}', 'Segoe UI', system-ui, sans-serif;
      color: #111111;
      font-size: 26px;
      font-weight: 700;
      letter-spacing: -0.015em;
      border-bottom: 2px solid #111111;
      padding-bottom: 14px;
      margin: 0 0 10px 0;
    }}
    h2 {{
      font-family: '{REPORT_FONT_FAMILY}', 'Segoe UI', system-ui, sans-serif;
      color: #111111;
      font-size: 16px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      margin: 38px 0 14px 0;
      padding-bottom: 6px;
      border-bottom: 1px solid #111111;
    }}
    h3 {{
      font-family: '{REPORT_FONT_FAMILY}', 'Segoe UI', system-ui, sans-serif;
      color: #262626;
      font-size: 14.5px;
      font-weight: 700;
      margin: 24px 0 8px 0;
    }}
    p {{
      margin: 6px 0 12px 0;
    }}
    em {{
      color: #666666;
    }}
    ul {{
      list-style: none;
      padding-left: 0;
      margin: 8px 0 18px 0;
    }}
    ul li {{
      position: relative;
      padding-left: 18px;
      margin-bottom: 7px;
      color: #333333;
    }}
    ul li::before {{
      content: "▪";
      position: absolute;
      left: 0;
      top: 0;
      color: #111111;
      font-size: 11px;
    }}
    strong {{
      color: #111111;
      font-weight: 700;
    }}
    blockquote {{
      background: #f7f7f7;
      border-left: 3px solid #111111;
      padding: 12px 18px;
      margin: 12px 0 18px 0;
      color: #262626;
    }}
    blockquote p {{
      margin: 0;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 14px 0 24px 0;
      font-size: 13px;
      border-top: 1.5px solid #111111;
      border-bottom: 1.5px solid #111111;
    }}
    th {{
      background: #111111;
      color: #ffffff;
      text-align: left;
      padding: 9px 12px;
      font-weight: 600;
      letter-spacing: 0.02em;
    }}
    td {{
      padding: 8px 12px;
      border-bottom: 1px solid #e0e0e0;
      vertical-align: top;
      color: #333333;
    }}
    tr:nth-child(even) td {{
      background: #f7f7f7;
    }}
    code {{
      background: #f2f2f2;
      padding: 1px 5px;
      border: 1px solid #e5e5e5;
      font-family: Consolas, 'Courier New', monospace;
      font-size: 0.9em;
      color: #111111;
    }}
    pre {{
      background: #f7f7f7;
      color: #262626;
      border: 1px solid #d9d9d9;
      padding: 14px 16px;
      overflow-x: auto;
      font-size: 12px;
      line-height: 1.5;
    }}
    pre code {{
      background: transparent;
      border: none;
      color: inherit;
      padding: 0;
    }}
    img {{
      max-width: 100%;
      height: auto;
      border: 1px solid #e5e5e5;
      margin: 10px 0 26px 0;
      display: block;
    }}
    @media print {{
      body {{ background: #ffffff; padding: 0; }}
      .container {{ border: none; padding: 12px; }}
    }}
  </style>
</head>
<body>
  <div class="container">
    {html_body}
  </div>
</body>
</html>
"""
    html_path = out_path / "report.html"
    html_path.write_text(html_doc, encoding="utf-8")

    # ------------------------------------------------------------------
    # 3. Export Power BI Styled Excel Documentation Workbook
    # ------------------------------------------------------------------
    dim_date_csv = Path(star_schema["output_dir"]) / "DimDate.csv"
    excel_path = _export_excel_documentation(
        excel_path=out_path / "powerbi_data_model_docs.xlsx",
        data_dictionary=data_dictionary,
        relationships=star_schema.get("relationships", []),
        feature_groups=feature_groups,
        cleaning_report=cleaning_report,
        profile=profile_clean,
        dim_date_csv=dim_date_csv,
        kpi_report=kpi_report,
    )

    # ------------------------------------------------------------------
    # 4. Export Styled Word (.docx) Report (with embedded EDA charts)
    # ------------------------------------------------------------------
    docx_path = _export_docx_report(
        docx_path=out_path / "report.docx",
        dataset_name=dataset_name,
        generated_at=generated_at,
        insights=insights,
        profile_clean=profile_clean,
        cleaning_report=cleaning_report,
        data_dictionary=data_dictionary,
        feature_groups=feature_groups,
        star_schema=star_schema,
        kpi_report=kpi_report,
    )

    return {
        "markdown_report": str(md_path),
        "html_report": str(html_path),
        "docx_report": str(docx_path),
        "excel_documentation": str(excel_path),
        "insights": insights,
    }
