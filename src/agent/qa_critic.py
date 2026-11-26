"""Layer 2 QA / Critic Agent: Automated 7-Gate Reflection Verification + Optional Multimodal Vision Chart QA."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from src.core.llm_router import inspect_chart_with_vision
from src.core.state import QACheckItem, QAReviewReport

REQUIRED_DIMDATE_COLS = [
    "Date",
    "Year",
    "Quarter",
    "MonthNo",
    "MonthName",
    "YearMonth",
    "YearMonthSort",
    "DayofWeek",
]
REQUIRED_REL_COLS = [
    "Dimension",
    "One-side key",
    "Fact",
    "Many-side key",
    "Cardinality",
    "Status / direction",
    "Setup notes",
]
REQUIRED_DD_COLS = {
    "Tên cột - Column Name",
    "Kiểu dữ liệu (Power BI) - Data Type",
    "Mô tả - Description",
    "Ghi chú / Quy ước - Encoding / Notes",
}
VALID_PBI_TYPES = {
    "Whole Number",
    "Decimal Number",
    "Fixed Decimal Number",
    "Text",
    "Date",
    "Date/Time",
    "True/False",
}


def run_qa_critic_review(
    cleaning_report: Dict[str, Any],
    data_dictionary: List[Dict[str, str]],
    star_schema: Dict[str, Any],
    kpi_report: Dict[str, Any],
    charts: List[Dict[str, Any]],
    exported_report: Dict[str, Any],
    attempt_no: int = 1,
    enable_vision_qa: bool = False,
) -> QAReviewReport:
    """Audit every analytical deliverable produced by Specialist Agents before final release."""
    checks: List[QACheckItem] = []

    # QA-01: Cleaned CSV exists & has rows
    cleaned_csv = Path(str(cleaning_report.get("cleaned_csv_path", "")))
    qa1_ok = cleaned_csv.exists() and int(cleaning_report.get("rows_after", 0)) > 0
    checks.append(
        QACheckItem(
            code="QA-01",
            criterion="Dữ liệu sau làm sạch & khử trùng lặp hợp lệ",
            passed=qa1_ok,
            details=(
                f"Đã xuất `{cleaned_csv.name}` ({cleaning_report.get('rows_after', 0)} dòng × {cleaning_report.get('cols_after', 0)} cột)."
                if qa1_ok
                else "Thiếu file cleaned_data.csv hoặc bảng sau làm sạch bị rỗng."
            ),
        )
    )

    # QA-02: Data Dictionary 4 Power BI columns & valid data types
    qa2_ok = bool(data_dictionary) and all(
        REQUIRED_DD_COLS.issubset(set(row.keys()))
        and row.get("Kiểu dữ liệu (Power BI) - Data Type") in VALID_PBI_TYPES
        for row in data_dictionary
    )
    checks.append(
        QACheckItem(
            code="QA-02",
            criterion="Data Dictionary chuẩn 4 cột & đúng kiểu dữ liệu Power BI",
            passed=qa2_ok,
            details=(
                f"{len(data_dictionary)} cột đều khớp kiểu dữ liệu chuẩn Power BI."
                if qa2_ok
                else "Data Dictionary thiếu cột bắt buộc hoặc chứa kiểu dữ liệu ngoài chuẩn Power BI."
            ),
        )
    )

    # QA-03: Mandatory DimDate exact 8 columns & 3-char DayofWeek
    dim_date_path = Path(str(star_schema.get("output_dir", ""))) / "DimDate.csv"
    qa3_ok = False
    qa3_detail = "Không tìm thấy DimDate.csv."
    if dim_date_path.exists():
        dd_df = pd.read_csv(dim_date_path, nrows=14)
        valid_days = {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}
        qa3_ok = (
            dd_df.columns.tolist() == REQUIRED_DIMDATE_COLS
            and set(dd_df["DayofWeek"].astype(str).unique()).issubset(valid_days)
        )
        qa3_detail = (
            "DimDate đủ đúng 8 cột chuẩn (Date..DayofWeek 3 ký tự)."
            if qa3_ok
            else f"Cột DimDate thực tế không khớp chuẩn: {dd_df.columns.tolist()}"
        )
    checks.append(
        QACheckItem(
            code="QA-03",
            criterion="Bảng DimDate bắt buộc đủ 8 cột chuẩn Power BI",
            passed=qa3_ok,
            details=qa3_detail,
        )
    )

    # QA-04: Model Relationship exact 7 columns + DimDate marked
    rels = star_schema.get("relationships", [])
    qa4_ok = (
        bool(rels)
        and list(rels[0].keys()) == REQUIRED_REL_COLS
        and any(r.get("Dimension") == "DimDate" and "mark DimDate as date table" in r.get("Setup notes", "") for r in rels)
    )
    checks.append(
        QACheckItem(
            code="QA-04",
            criterion="Bảng Model Relationship chuẩn 7 cột & đánh dấu DimDate",
            passed=qa4_ok,
            details=(
                f"Đã kiểm chứng {len(rels)} quan hệ Star Schema (1 → *)."
                if qa4_ok
                else "Thiếu bảng Model Relationship 7 cột hoặc chưa có ghi chú mark DimDate as date table."
            ),
        )
    )

    # QA-05: EDA Charts exist & non-empty
    valid_charts = [c for c in charts if Path(str(c.get("file_path", ""))).exists() and Path(str(c["file_path"])).stat().st_size > 1024]
    qa5_ok = len(valid_charts) >= min(3, max(1, len(charts))) and len(valid_charts) > 0
    checks.append(
        QACheckItem(
            code="QA-05",
            criterion="Biểu đồ EDA Python được xuất đầy đủ & hợp lệ",
            passed=qa5_ok,
            details=f"Đã kiểm tra {len(valid_charts)}/{len(charts)} tệp ảnh PNG hợp lệ.",
        )
    )

    # QA-06: KPI Discovery & Derived KPI recommendations
    core_kpis = (kpi_report or {}).get("core_kpis", [])
    derived_kpis = (kpi_report or {}).get("recommended_derived_kpis", [])
    qa6_ok = len(core_kpis) >= 1 and len(derived_kpis) >= 1
    checks.append(
        QACheckItem(
            code="QA-06",
            criterion="Trích xuất KPIs cốt lõi & Đề xuất KPIs tạo thêm (DAX/SQL)",
            passed=qa6_ok,
            details=f"{len(core_kpis)} KPI cốt lõi + {len(derived_kpis)} KPI đề xuất tạo mới.",
        )
    )

    # QA-07: Report deliverables (.docx, .html, .md, .xlsx) + Adelaide font embedded in .docx
    docx_p = Path(str(exported_report.get("docx_report", "")))
    html_p = Path(str(exported_report.get("html_report", "")))
    md_p = Path(str(exported_report.get("markdown_report", "")))
    xlsx_p = Path(str(exported_report.get("excel_documentation", "")))
    files_ok = all(p.exists() and p.stat().st_size > 500 for p in (docx_p, html_p, md_p, xlsx_p))
    adelaide_ok = False
    if files_ok:
        try:
            with zipfile.ZipFile(docx_p, "r") as zf:
                adelaide_ok = 'w:ascii="Adelaide"' in zf.read("word/document.xml").decode("utf-8", errors="ignore")
        except Exception:
            adelaide_ok = False
    qa7_ok = files_ok and adelaide_ok
    checks.append(
        QACheckItem(
            code="QA-07",
            criterion="Bộ báo cáo 4 định dạng (.docx/.html/.md/.xlsx) chuẩn font Adelaide đơn sắc",
            passed=qa7_ok,
            details=(
                "Đủ 4 định dạng báo cáo & xác minh đúng font Adelaide trong report.docx."
                if qa7_ok
                else "Thiếu file báo cáo đầu ra hoặc chưa áp dụng đúng font Adelaide."
            ),
        )
    )

    # Optional Multimodal Vision QA on first EDA chart (when live LLM enabled)
    vision_reviews: List[Dict[str, str]] = []
    if enable_vision_qa and valid_charts:
        rev = inspect_chart_with_vision(valid_charts[0]["file_path"], chart_title=valid_charts[0].get("title", ""))
        if rev:
            vision_reviews.append(rev)

    passed_cnt = sum(1 for c in checks if c.passed)
    score_pct = round(passed_cnt / max(len(checks), 1) * 100, 1)
    failed_codes = [c.code for c in checks if not c.passed]
    all_passed = len(failed_codes) == 0

    return QAReviewReport(
        passed=all_passed,
        score_pct=score_pct,
        attempt_no=attempt_no,
        checks=checks,
        failed_codes=failed_codes,
        vision_reviews=vision_reviews,
        summary=(
            f"QA Critic ĐẠT {passed_cnt}/{len(checks)} tiêu chí ({score_pct}%) ở lần duyệt #{attempt_no}."
            if all_passed
            else f"QA Critic phát hiện {len(failed_codes)} lỗi ({', '.join(failed_codes)}) ở lần duyệt #{attempt_no}."
        ),
    )
