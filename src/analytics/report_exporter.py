"""Report exporter: Markdown + self-contained HTML (embedded PNG charts) + styled Power BI Excel workbook."""

from __future__ import annotations

import base64
import html
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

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
) -> Path:
    """Create a styled Power BI Documentation Excel workbook matching user's reference visuals."""
    wb = Workbook()
    # Remove default sheet
    wb.remove(wb.active)

    header_fill = PatternFill(start_color="0F2744", end_color="0F2744", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    alt_fill = PatternFill(start_color="D9EEF8", end_color="D9EEF8", fill_type="solid")
    white_fill = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    body_font = Font(name="Calibri", size=10.5, color="111827")
    thin_side = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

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


def _docx_set_table_borders(table, border_color: str = "CBD5E1") -> None:
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), "4")
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), border_color)
        borders.append(el)
    tbl_pr.append(borders)


def _docx_add_styled_table(
    doc: DocxDocument,
    records: List[Dict[str, Any]],
    max_rows: int = 60,
    font_size_pt: float = 8.5,
) -> None:
    if not records:
        p = doc.add_paragraph("_(Không có dữ liệu)_")
        p.runs[0].italic = True
        return

    headers = list(records[0].keys())
    display_rows = records[:max_rows]
    table = doc.add_table(rows=1 + len(display_rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    _docx_set_table_borders(table)

    # Header row (Dark Navy #0F2744)
    hdr_cells = table.rows[0].cells
    for col_idx, col_name in enumerate(headers):
        cell = hdr_cells[col_idx]
        _docx_set_cell_shading(cell, "0F2744")
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        run = p.add_run(str(col_name))
        run.bold = True
        run.font.name = "Calibri"
        run.font.size = Pt(font_size_pt)
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    # Body rows (alternating #E6F4FB and #FFFFFF)
    for row_idx, rec in enumerate(display_rows, start=1):
        row_cells = table.rows[row_idx].cells
        bg = "E6F4FB" if row_idx % 2 == 1 else "FFFFFF"
        for col_idx, col_name in enumerate(headers):
            cell = row_cells[col_idx]
            _docx_set_cell_shading(cell, bg)
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            val = rec.get(col_name, "")
            run = p.add_run("" if val is None else str(val))
            run.font.name = "Calibri"
            run.font.size = Pt(font_size_pt)
            run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    doc.add_paragraph()


def _strip_md_bold(text: str) -> str:
    return text.replace("**", "").replace("`", "")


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
) -> Path:
    """Export a professionally styled Microsoft Word (.docx) report with embedded EDA charts & Power BI tables."""
    doc = DocxDocument()

    # Configure clean page margins
    for section in doc.sections:
        section.top_margin = Inches(0.7)
        section.bottom_margin = Inches(0.7)
        section.left_margin = Inches(0.7)
        section.right_margin = Inches(0.7)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10.5)
    normal_style.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

    def add_section_heading(text: str, level: int = 1) -> None:
        h = doc.add_heading(text, level=level)
        for run in h.runs:
            run.font.name = "Calibri"
            run.font.color.rgb = RGBColor(0x0F, 0x27, 0x44) if level == 1 else RGBColor(0x1E, 0x40, 0xAF)

    # Title Banner
    title_p = doc.add_heading(f"BÁO CÁO PHÂN TÍCH DỮ LIỆU, EDA & POWER BI MODEL — {dataset_name}", level=0)
    for run in title_p.runs:
        run.font.name = "Calibri"
        run.font.color.rgb = RGBColor(0x0F, 0x27, 0x44)
        run.font.size = Pt(18)

    meta_p = doc.add_paragraph(
        f"Ngày tạo báo cáo: {generated_at}  |  Tự động hóa bởi AI Data Analyst Agent (LangChain + Google Gemini)"
    )
    meta_p.runs[0].italic = True
    meta_p.runs[0].font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
    meta_p.runs[0].font.size = Pt(9.5)

    # 1. Executive Insights
    add_section_heading("1. Tóm tắt điều hành & Insights chính (Executive Insights)", level=1)
    for bullet in insights.get("overview_bullets", []):
        p = doc.add_paragraph(style="List Bullet")
        p.add_run(_strip_md_bold(bullet))

    # 2. EDA Charts & Paired Insights
    add_section_heading("2. Kết quả EDA Trực quan hóa & Insights kèm Biểu đồ", level=1)
    for idx, item in enumerate(insights.get("chart_insights", []), start=1):
        add_section_heading(f"2.{idx}. {item['title']}", level=2)
        ins_p = doc.add_paragraph()
        lbl = ins_p.add_run("Insight rút ra: ")
        lbl.bold = True
        lbl.font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
        ins_p.add_run(_strip_md_bold(item.get("insight", "")))

        chart_file = Path(item.get("file_path", ""))
        if chart_file.exists():
            pic_p = doc.add_paragraph()
            pic_p.add_run().add_picture(str(chart_file), width=Inches(6.4))

    # 3. Data Cleaning & Outliers
    add_section_heading("3. Nhật ký Làm sạch Dữ liệu (Data Cleaning & Outliers)", level=1)
    summary_lines = [
        f"Dữ liệu gốc: {cleaning_report['rows_before']:,} dòng × {cleaning_report['cols_before']} cột",
        f"Sau làm sạch: {cleaning_report['rows_after']:,} dòng × {cleaning_report['cols_after']} cột",
        f"Trùng lặp đã xóa: {cleaning_report['duplicates_removed']} dòng | Null giả đã chuẩn hóa: {cleaning_report['fake_nulls_normalized']} ô | Null còn lại: {cleaning_report['remaining_null_cells']} ô",
    ]
    for line in summary_lines:
        doc.add_paragraph(line, style="List Bullet")

    add_section_heading("3.1. Chi tiết các bước làm sạch", level=2)
    _docx_add_styled_table(doc, cleaning_report.get("actions", []), font_size_pt=8.5)

    add_section_heading("3.2. Bảng thống kê Ngoại lai (IQR & Z-Score)", level=2)
    _docx_add_styled_table(doc, cleaning_report.get("outliers_detected", []), font_size_pt=7.5)

    # 4. Profiling (.info, .describe, .describe('O'))
    add_section_heading("4. Khám phá Cấu trúc Dữ liệu (.info(), .describe(), .describe('O'))", level=1)
    add_section_heading("4.1. df.info() (Sau làm sạch)", level=2)
    info_p = doc.add_paragraph()
    info_run = info_p.add_run(profile_clean.get("info_text", "").strip())
    info_run.font.name = "Consolas"
    info_run.font.size = Pt(8)

    add_section_heading("4.2. df.describe() (Biến định lượng)", level=2)
    _docx_add_styled_table(doc, profile_clean.get("describe_numeric", []), font_size_pt=8.0)

    add_section_heading("4.3. df.describe(include='O') (Biến phân loại / chuỗi)", level=2)
    _docx_add_styled_table(doc, profile_clean.get("describe_categorical", []), font_size_pt=7.5)

    # 5. Feature Grouping
    add_section_heading("5. Phân nhóm Cột phục vụ EDA (Feature Grouping)", level=1)
    for grp in feature_groups:
        add_section_heading(grp.get("group_name", "Nhóm cột"), level=2)
        if grp.get("purpose"):
            pp = doc.add_paragraph(grp["purpose"])
            pp.runs[0].italic = True
            pp.runs[0].font.color.rgb = RGBColor(0x47, 0x55, 0x69)
        for col_item in grp.get("columns", []):
            cp = doc.add_paragraph(style="List Bullet")
            r1 = cp.add_run(f"{col_item.get('column', '')}: ")
            r1.bold = True
            cp.add_run(str(col_item.get("meaning", "")))

    # 6. Power BI Data Dictionary
    add_section_heading("6. Data Dictionary (Chuẩn kiểu dữ liệu Power BI)", level=1)
    _docx_add_styled_table(doc, data_dictionary, font_size_pt=8.5)

    # 7. Star Schema & Model Relationship
    add_section_heading("7. Thiết kế Star Schema (Dim - Fact), DimDate & Model Relationship", level=1)
    doc.add_paragraph(
        f"Bảng Fact chính: {star_schema['fact_table']}  |  "
        f"DimDate (bắt buộc): {star_schema['dim_date_range']} "
        f"({', '.join(star_schema.get('dim_date_columns', []))})"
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
            f"- **Sau làm sạch**: `{cleaning_report['rows_after']:,}` dòng × `{cleaning_report['cols_after']}` cột",
            f"- **Trùng lặp đã xóa**: `{cleaning_report['duplicates_removed']}` dòng | **Null giả đã chuẩn hóa**: `{cleaning_report['fake_nulls_normalized']}` ô",
            f"- **Null còn lại**: `{cleaning_report['remaining_null_cells']}` ô",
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
    body {{
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      color: #1e293b;
      background: #f8fafc;
      margin: 0;
      padding: 28px;
      line-height: 1.65;
    }}
    .container {{
      max-width: 1120px;
      margin: 0 auto;
      background: #ffffff;
      padding: 36px 44px;
      border-radius: 14px;
      box-shadow: 0 8px 30px rgba(15, 39, 68, 0.08);
    }}
    h1 {{
      color: #0f2744;
      border-bottom: 3px solid #2563eb;
      padding-bottom: 12px;
      margin-top: 0;
    }}
    h2 {{
      color: #0f2744;
      margin-top: 34px;
      border-left: 5px solid #2563eb;
      padding-left: 12px;
    }}
    h3 {{
      color: #1e40af;
      margin-top: 22px;
    }}
    blockquote {{
      background: #eff6ff;
      border-left: 4px solid #2563eb;
      padding: 12px 16px;
      margin: 12px 0 18px 0;
      border-radius: 6px;
      color: #1e3a8a;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      margin: 16px 0 24px 0;
      font-size: 13.5px;
    }}
    th {{
      background: #0f2744;
      color: #ffffff;
      text-align: left;
      padding: 10px 12px;
      font-weight: 600;
    }}
    td {{
      padding: 9px 12px;
      border-bottom: 1px solid #cbd5e1;
      vertical-align: top;
    }}
    tr:nth-child(even) td {{
      background: #e6f4fb;
    }}
    code {{
      background: #f1f5f9;
      padding: 2px 6px;
      border-radius: 4px;
      font-family: Consolas, monospace;
      font-size: 0.92em;
      color: #0f172a;
    }}
    pre {{
      background: #0f172a;
      color: #e2e8f0;
      padding: 16px;
      border-radius: 8px;
      overflow-x: auto;
      font-size: 12.5px;
    }}
    pre code {{
      background: transparent;
      color: inherit;
      padding: 0;
    }}
    img {{
      max-width: 100%;
      height: auto;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      margin: 10px 0 22px 0;
      box-shadow: 0 3px 12px rgba(0, 0, 0, 0.06);
      display: block;
    }}
    @media print {{
      body {{ background: #fff; padding: 0; }}
      .container {{ box-shadow: none; padding: 10px; }}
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
    )

    return {
        "markdown_report": str(md_path),
        "html_report": str(html_path),
        "docx_report": str(docx_path),
        "excel_documentation": str(excel_path),
        "insights": insights,
    }
