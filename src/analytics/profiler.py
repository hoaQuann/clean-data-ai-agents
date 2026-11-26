"""Dataset profiler: .info(), .describe(), .describe('O'), Power BI Data Dictionary & Feature Grouping."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.core.guardrails import mask_pii_dataframe_preview
from src.llm.factory import get_pro_llm, has_valid_api_key

CURRENCY_HINTS = (
    "price", "cost", "revenue", "sales", "amount", "salary", "budget",
    "profit", "fee", "discount", "tax", "payment", "spend", "value", "gia", "doanh_thu", "chi_phi", "luong",
)
DATE_HINTS = ("date", "ngay", "created", "updated", "hired", "timestamp", "time", "dob", "birth")
ID_HINTS = ("_id", "id_", "key", "code", "ma_", "ticket_id", "order_id", "employee_id", "customer_id")
BOOL_STRINGS = {"true", "false", "yes", "no", "y", "n", "0", "1", "có", "không"}


def load_csv_robust(csv_path: str | Path) -> pd.DataFrame:
    """Load CSV handling common encodings (UTF-8-SIG, UTF-8, cp1252, latin1)."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy file CSV: {path}")

    last_err: Exception | None = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin1"):
        try:
            df = pd.read_csv(path, encoding=enc)
            df.columns = [str(c).strip() for c in df.columns]
            return df
        except Exception as exc:
            last_err = exc
    raise ValueError(f"Không thể đọc file CSV {path}: {last_err}")


def is_date_like_series(series: pd.Series, col_name: str) -> tuple[bool, bool]:
    """Return (is_date, has_time_component) for a column."""
    if pd.api.types.is_datetime64_any_dtype(series):
        non_null = series.dropna()
        has_time = bool((non_null.dt.hour != 0).any() or (non_null.dt.minute != 0).any()) if len(non_null) else False
        return True, has_time

    if not (pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series)):
        return False, False

    col_lower = col_name.lower()
    non_null = series.dropna().astype(str).str.strip()
    non_null = non_null[non_null != ""]
    if len(non_null) == 0:
        return False, False

    sample = non_null.head(200)
    # Require either date hint in name OR strong date pattern in values
    date_pattern = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}|^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}")
    pattern_ratio = sample.map(lambda x: bool(date_pattern.match(x))).mean()
    has_name_hint = any(h in col_lower for h in DATE_HINTS)

    if not has_name_hint and pattern_ratio < 0.7:
        return False, False

    parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
    valid_ratio = parsed.notna().mean()
    if valid_ratio >= 0.8:
        valid = parsed.dropna()
        has_time = bool((valid.dt.hour != 0).any() or (valid.dt.minute != 0).any()) if len(valid) else False
        return True, has_time
    return False, False


def is_boolean_like_series(series: pd.Series) -> bool:
    if pd.api.types.is_bool_dtype(series):
        return True
    non_null = series.dropna()
    if len(non_null) == 0:
        return False
    unique_vals = {str(v).strip().lower() for v in non_null.unique()}
    return len(unique_vals) <= 2 and unique_vals.issubset(BOOL_STRINGS) and not unique_vals.issubset({"0", "1"})


def is_id_column(series: pd.Series, col_name: str, total_rows: int) -> bool:
    col_lower = col_name.lower().strip()
    has_id_name = (
        col_lower == "id"
        or col_lower.endswith("id")
        or any(col_lower.endswith(h) or col_lower.startswith(h) or h in col_lower for h in ID_HINTS)
    )
    if has_id_name:
        if total_rows > 0 and series.nunique(dropna=True) / max(total_rows, 1) >= 0.85:
            return True
    return False


def infer_powerbi_type(series: pd.Series, col_name: str) -> str:
    """Map pandas Series to official Power BI Desktop Data Type."""
    col_lower = col_name.lower()

    if is_boolean_like_series(series):
        return "True/False"

    is_date, has_time = is_date_like_series(series, col_name)
    if is_date:
        return "Date/Time" if has_time else "Date"

    if pd.api.types.is_integer_dtype(series):
        return "Whole Number"

    if pd.api.types.is_float_dtype(series):
        non_null = series.dropna()
        if len(non_null) > 0 and np.all(np.isclose(non_null % 1, 0)):
            return "Whole Number"
        if any(h in col_lower for h in CURRENCY_HINTS):
            return "Fixed Decimal Number"
        return "Decimal Number"

    return "Text"


def detect_outliers_summary(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """Compute IQR and Z-score outlier statistics for every numeric non-ID column."""
    results: List[Dict[str, Any]] = []
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()

    for col in numeric_cols:
        if is_id_column(df[col], col, len(df)):
            continue
        s = df[col].dropna()
        if len(s) < 4 or s.nunique() <= 2:
            continue

        q1 = float(s.quantile(0.25))
        q3 = float(s.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - 1.5 * iqr
        upper = q3 + 1.5 * iqr
        iqr_mask = (s < lower) | (s > upper)
        iqr_count = int(iqr_mask.sum())

        std = float(s.std(ddof=1)) if len(s) > 1 else 0.0
        if std > 0:
            z_scores = ((s - float(s.mean())) / std).abs()
            z_count = int((z_scores > 3.0).sum())
        else:
            z_count = 0

        results.append(
            {
                "column": col,
                "q1": round(q1, 4),
                "q3": round(q3, 4),
                "iqr": round(iqr, 4),
                "lower_bound": round(lower, 4),
                "upper_bound": round(upper, 4),
                "iqr_outlier_count": iqr_count,
                "iqr_outlier_pct": round(iqr_count / len(s) * 100, 2),
                "zscore_outlier_count": z_count,
                "min_val": round(float(s.min()), 4),
                "max_val": round(float(s.max()), 4),
            }
        )
    return results


def profile_dataframe(
    df: pd.DataFrame,
    dataset_name: str = "dataset",
    auto_deduplicate: bool = True,
) -> Dict[str, Any]:
    """Run .info(), .describe(), .describe('O'), null check, and outlier scan.

    When `auto_deduplicate=True` (default), exact duplicate columns (100% identical values)
    and exact duplicate rows are automatically removed FIRST so all overview statistics
    reflect the post-deduplication table.
    """
    dedup_summary: Dict[str, Any] = {
        "rows_before_dedup": int(df.shape[0]),
        "cols_before_dedup": int(df.shape[1]),
        "rows_after_dedup": int(df.shape[0]),
        "cols_after_dedup": int(df.shape[1]),
        "dropped_duplicate_columns": [],
        "dropped_duplicate_columns_count": 0,
        "dropped_duplicate_rows": 0,
    }
    work_df = df
    if auto_deduplicate:
        from src.analytics.cleaner import deduplicate_exact_structure

        work_df, dedup_summary = deduplicate_exact_structure(df)

    info_buf = io.StringIO()
    work_df.info(buf=info_buf)
    info_str = info_buf.getvalue()

    num_cols = work_df.select_dtypes(include=[np.number]).columns.tolist()
    obj_cols = work_df.select_dtypes(include=["object", "string", "category", "bool"]).columns.tolist()

    describe_numeric = (
        work_df[num_cols].describe().round(4).reset_index().rename(columns={"index": "stat"}).to_dict(orient="records")
        if num_cols
        else []
    )
    describe_categorical = (
        work_df[obj_cols].astype(str).describe().reset_index().rename(columns={"index": "stat"}).to_dict(orient="records")
        if obj_cols
        else []
    )

    null_summary = []
    for col in work_df.columns:
        null_cnt = int(work_df[col].isna().sum())
        null_summary.append(
            {
                "column": col,
                "dtype": str(work_df[col].dtype),
                "powerbi_type": infer_powerbi_type(work_df[col], col),
                "non_null": int(work_df[col].notna().sum()),
                "null_count": null_cnt,
                "null_pct": round(null_cnt / max(len(work_df), 1) * 100, 2),
                "nunique": int(work_df[col].nunique(dropna=True)),
            }
        )

    date_columns = [c for c in work_df.columns if is_date_like_series(work_df[c], c)[0]]
    id_columns = [c for c in work_df.columns if is_id_column(work_df[c], c, len(work_df))]
    outliers = detect_outliers_summary(work_df)

    return {
        "dataset_name": dataset_name,
        "stats_basis": "post_deduplication" if auto_deduplicate else "raw",
        "deduplication_summary": dedup_summary,
        "rows": int(work_df.shape[0]),
        "columns": int(work_df.shape[1]),
        "column_names": work_df.columns.tolist(),
        "duplicate_rows": int(dedup_summary["dropped_duplicate_rows"]),
        "duplicate_columns_removed": dedup_summary["dropped_duplicate_columns"],
        "total_null_cells": int(work_df.isna().sum().sum()),
        "info_text": info_str,
        "describe_numeric": describe_numeric,
        "describe_categorical": describe_categorical,
        "null_summary": null_summary,
        "date_columns": date_columns,
        "id_columns": id_columns,
        "numeric_columns": num_cols,
        "categorical_columns": obj_cols,
        "outliers": outliers,
    }


def _heuristic_description_and_notes(df: pd.DataFrame, col: str, pbi_type: str) -> tuple[str, str]:
    """Generate sensible Vietnamese Data Dictionary description & encoding notes without LLM."""
    s = df[col]
    col_lower = col.lower()
    null_cnt = int(s.isna().sum())
    nunique = int(s.nunique(dropna=True))
    total = len(df)
    notes_parts: List[str] = []

    if col_lower == "attention_tag":
        desc = "Nhãn cảnh báo chất lượng dữ liệu (Attention Tag)"
        notes_parts.append(
            "Gắn cờ các dòng cần Data Analyst kiểm tra: ngoại lai tiền tệ/KPI (bản chất nghiệp vụ), "
            "giá trị âm đã lấy abs(), hoặc lỗi nhập liệu ngoài ngưỡng. Giá trị 'OK' là bình thường."
        )
    elif is_id_column(s, col, total):
        desc = f"Mã định danh duy nhất ({col})"
        notes_parts.append("Khóa chính (Primary Key). Tuyệt đối không được null hay trùng lặp.")
    elif pbi_type in ("Date", "Date/Time"):
        desc = f"Mốc thời gian / ngày ({col})"
        notes_parts.append("Định dạng chuẩn YYYY-MM-DD. Dùng để nối với bảng DimDate trong Power BI.")
    elif pbi_type == "True/False":
        desc = f"Trạng thái nhị phân ({col})"
        vals = [str(v) for v in s.dropna().unique()[:4]]
        notes_parts.append(f"Giá trị nhị phân: {', '.join(vals)}.")
    elif pbi_type in ("Whole Number", "Decimal Number", "Fixed Decimal Number"):
        non_null = s.dropna()
        if any(h in col_lower for h in CURRENCY_HINTS):
            desc = f"Chỉ số tài chính / tiền tệ ({col})"
        elif any(k in col_lower for k in ("score", "rating", "csat", "rank", "diem")):
            desc = f"Điểm đánh giá / thang đo ({col})"
        elif any(k in col_lower for k in ("hour", "time", "day", "duration", "minute", "sla")):
            desc = f"Thời lượng / thời gian xử lý ({col})"
        else:
            desc = f"Biến định lượng ({col})"
        if len(non_null) > 0:
            notes_parts.append(
                f"Khoảng giá trị: {round(float(non_null.min()), 2)} đến {round(float(non_null.max()), 2)} "
                f"(Median: {round(float(non_null.median()), 2)})."
            )
    else:
        if "email" in col_lower:
            desc = "Địa chỉ email liên hệ"
            notes_parts.append("Cần kiểm tra định dạng email hợp lệ.")
        elif "name" in col_lower:
            desc = f"Tên đối tượng ({col})"
            notes_parts.append("Chuẩn hóa khoảng trắng và quy tắc viết hoa/thường.")
        else:
            desc = f"Thuộc tính phân loại ({col})"
            top_vals = [str(v) for v in s.dropna().value_counts().head(5).index.tolist()]
            if top_vals:
                preview = ", ".join(top_vals)
                suffix = "..." if nunique > 5 else ""
                notes_parts.append(f"Các giá trị phổ biến ({nunique} nhóm): {preview}{suffix}.")

    if null_cnt > 0:
        notes_parts.append(f"Có {null_cnt} giá trị null ({round(null_cnt / max(total, 1) * 100, 1)}%).")

    return desc, " ".join(notes_parts)


def build_data_dictionary(
    df: pd.DataFrame,
    dataset_name: str = "dataset",
    use_llm: bool = True,
) -> List[Dict[str, str]]:
    """Build Power BI Data Dictionary matching exact columns:
    Tên cột - Column Name | Kiểu dữ liệu (Power BI) - Data Type | Mô tả - Description | Ghi chú / Quy ước - Encoding / Notes.
    """
    rows: List[Dict[str, str]] = []
    for col in df.columns:
        pbi_type = infer_powerbi_type(df[col], col)
        desc, notes = _heuristic_description_and_notes(df, col, pbi_type)
        rows.append(
            {
                "Tên cột - Column Name": col,
                "Kiểu dữ liệu (Power BI) - Data Type": pbi_type,
                "Mô tả - Description": desc,
                "Ghi chú / Quy ước - Encoding / Notes": notes,
            }
        )

    if use_llm and has_valid_api_key():
        try:
            llm = get_pro_llm(temperature=0.1)
            sample_preview = mask_pii_dataframe_preview(df, max_rows=5)
            prompt = (
                "Bạn là chuyên gia Data Analyst & Power BI. Dựa vào danh sách cột, kiểu dữ liệu Power BI và 5 dòng mẫu dưới đây, "
                "hãy viết lại cột 'Mô tả - Description' và 'Ghi chú / Quy ước - Encoding / Notes' bằng tiếng Việt thật rõ ràng, "
                "chuyên nghiệp, thực tế nghiệp vụ (giống Data Dictionary chuẩn Power BI: nêu rõ khóa chính, quy ước giá trị, chuẩn hóa, thang đo).\n"
                f"Dataset: {dataset_name}\n"
                f"Bảng hiện tại (JSON): {json.dumps(rows, ensure_ascii=False)}\n"
                f"5 dòng mẫu: {json.dumps(sample_preview, ensure_ascii=False, default=str)}\n\n"
                "CHỈ trả về một JSON array hợp lệ giữ nguyên chính xác 4 key cho mỗi object:\n"
                '["Tên cột - Column Name", "Kiểu dữ liệu (Power BI) - Data Type", "Mô tả - Description", "Ghi chú / Quy ước - Encoding / Notes"]. '
                "Không kèm giải thích thừa."
            )
            resp = llm.invoke(prompt)
            text = str(resp.content).strip()
            match = re.search(r"\[.*\]", text, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, list) and len(parsed) == len(rows):
                    return parsed
        except Exception:
            pass

    return rows


def build_feature_groups(
    df: pd.DataFrame,
    data_dictionary: List[Dict[str, str]],
    dataset_name: str = "dataset",
    use_llm: bool = True,
) -> List[Dict[str, Any]]:
    """Group columns semantically for structured EDA (matching user reference image 3)."""
    dict_map = {r["Tên cột - Column Name"]: r for r in data_dictionary}

    if use_llm and has_valid_api_key():
        try:
            llm = get_pro_llm(temperature=0.1)
            prompt = (
                "Bạn là chuyên gia EDA. Hãy gom toàn bộ các cột của bảng dữ liệu vào 3-6 nhóm nghiệp vụ trực quan để dễ thực hiện EDA "
                "(ví dụ: Nhóm Định danh & Thời gian, Nhóm Phân khúc Khách hàng, Nhóm Sản phẩm / Kênh, Biến định lượng (Numerical), Nhóm Đánh giá & Rủi ro...).\n"
                f"Dataset: {dataset_name}\n"
                f"Data Dictionary: {json.dumps(data_dictionary, ensure_ascii=False)}\n\n"
                "CHỈ trả về JSON array theo schema:\n"
                '[{"group_name": "Tên nhóm (English Subtitle)", "purpose": "Mục đích EDA của nhóm này", '
                '"columns": [{"column": "ten_cot", "meaning": "Giải thích ý nghĩa và tác động EDA ngắn gọn"}]}]'
            )
            resp = llm.invoke(prompt)
            text = str(resp.content).strip()
            match = re.search(r"\[.*\]", text, re.DOTALL)
            if match:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, list) and parsed:
                    return parsed
        except Exception:
            pass

    # Deterministic smart grouping fallback
    groups: Dict[str, List[Dict[str, str]]] = {
        "Nhóm Định danh & Thời gian (Identification & Time)": [],
        "Nhóm Phân loại & Thuộc tính nghiệp vụ (Categorical Dimensions)": [],
        "Nhóm Biến định lượng & Chỉ số hiệu suất (Numerical Measures & KPIs)": [],
        "Nhóm Trạng thái & Đánh giá (Status, Risk & Ratings)": [],
    }

    for col in df.columns:
        info = dict_map.get(col, {})
        pbi_type = info.get("Kiểu dữ liệu (Power BI) - Data Type", "Text")
        desc = info.get("Mô tả - Description", col)
        notes = info.get("Ghi chú / Quy ước - Encoding / Notes", "")
        col_lower = col.lower()
        meaning = f"{desc}. {notes}".strip()

        if is_id_column(df[col], col, len(df)) or pbi_type in ("Date", "Date/Time"):
            groups["Nhóm Định danh & Thời gian (Identification & Time)"].append(
                {"column": col, "meaning": meaning}
            )
        elif pbi_type == "True/False" or any(
            k in col_lower for k in ("status", "priority", "risk", "sla", "score", "rating", "csat", "symbol", "level")
        ):
            groups["Nhóm Trạng thái & Đánh giá (Status, Risk & Ratings)"].append(
                {"column": col, "meaning": meaning}
            )
        elif pbi_type in ("Whole Number", "Decimal Number", "Fixed Decimal Number"):
            groups["Nhóm Biến định lượng & Chỉ số hiệu suất (Numerical Measures & KPIs)"].append(
                {"column": col, "meaning": meaning}
            )
        else:
            groups["Nhóm Phân loại & Thuộc tính nghiệp vụ (Categorical Dimensions)"].append(
                {"column": col, "meaning": meaning}
            )

    purposes = {
        "Nhóm Định danh & Thời gian (Identification & Time)": "Xác định grain dữ liệu, kiểm tra trùng lặp khóa chính và phân tích xu hướng theo thời gian (Line chart / DimDate).",
        "Nhóm Phân loại & Thuộc tính nghiệp vụ (Categorical Dimensions)": "Làm trục phân nhóm (Dimension) cho biểu đồ cột, biểu đồ kết hợp và thiết kế các bảng Dim trong Star Schema.",
        "Nhóm Biến định lượng & Chỉ số hiệu suất (Numerical Measures & KPIs)": "Đo lường hiệu quả nghiệp vụ, kiểm tra tương quan (Heatmap), ngoại lai (Boxplot) và làm Measures trong bảng Fact.",
        "Nhóm Trạng thái & Đánh giá (Status, Risk & Ratings)": "Đánh giá chất lượng dịch vụ, mức độ rủi ro, tỷ lệ hoàn thành/vi phạm SLA giữa các phân khúc.",
    }

    return [
        {"group_name": name, "purpose": purposes[name], "columns": cols}
        for name, cols in groups.items()
        if cols
    ]
