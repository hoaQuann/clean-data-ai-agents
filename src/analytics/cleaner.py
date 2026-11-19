"""Automated data cleaning engine with full audit log."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from src.analytics.profiler import (
    detect_outliers_summary,
    is_date_like_series,
    is_id_column,
)

FAKE_NULL_VALUES = {"", "n/a", "na", "null", "none", "nan", "-", "--", "?", "unknown_null"}


def clean_dataframe(
    df: pd.DataFrame,
    cap_outliers: bool = False,
    output_csv_path: str | Path | None = None,
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    """Clean raw DataFrame and return (cleaned_df, cleaning_report)."""
    cleaned = df.copy()
    actions: List[Dict[str, Any]] = []

    raw_rows, raw_cols = cleaned.shape

    # 1. Strip column names
    original_cols = cleaned.columns.tolist()
    cleaned.columns = [str(c).strip() for c in cleaned.columns]
    renamed = [(o, n) for o, n in zip(original_cols, cleaned.columns) if o != n]
    if renamed:
        actions.append(
            {
                "step": "Chuẩn hóa tên cột",
                "details": f"Đã bỏ khoảng trắng thừa ở {len(renamed)} tên cột.",
                "affected_count": len(renamed),
            }
        )

    # 2. Trim string whitespace & convert fake nulls to NaN
    fake_null_hits = 0
    for col in cleaned.select_dtypes(include=["object", "string"]).columns:
        s = cleaned[col]
        mask_not_na = s.notna()
        stripped = s.where(~mask_not_na, s.astype(str).str.strip())
        is_fake = stripped.where(~mask_not_na, stripped.astype(str).str.lower()).isin(FAKE_NULL_VALUES)
        hits = int((is_fake & mask_not_na).sum())
        fake_null_hits += hits
        cleaned[col] = stripped.mask(is_fake, np.nan)

    if fake_null_hits > 0:
        actions.append(
            {
                "step": "Chuẩn hóa chuỗi & Null giả",
                "details": f"Đã cắt khoảng trắng thừa và chuyển {fake_null_hits} ô giá trị rỗng giả (N/A, null, '-', '') về NaN chuẩn.",
                "affected_count": fake_null_hits,
            }
        )

    # 3. Remove exact duplicates
    dup_count = int(cleaned.duplicated().sum())
    if dup_count > 0:
        cleaned = cleaned.drop_duplicates().reset_index(drop=True)
        actions.append(
            {
                "step": "Loại bỏ dòng trùng lặp",
                "details": f"Đã xóa {dup_count} dòng trùng lặp hoàn toàn.",
                "affected_count": dup_count,
            }
        )

    # 4. Standardize date columns to YYYY-MM-DD
    standardized_dates: List[str] = []
    for col in cleaned.columns:
        is_date, has_time = is_date_like_series(cleaned[col], col)
        if is_date:
            parsed = pd.to_datetime(cleaned[col], errors="coerce", format="mixed")
            invalid_dates = int(parsed.isna().sum() - cleaned[col].isna().sum())
            cleaned[col] = parsed.dt.strftime("%Y-%m-%d %H:%M:%S" if has_time else "%Y-%m-%d")
            standardized_dates.append(col)
            actions.append(
                {
                    "step": f"Chuẩn hóa cột ngày `{col}`",
                    "details": (
                        f"Đã chuyển về chuẩn {'YYYY-MM-DD HH:MM:SS' if has_time else 'YYYY-MM-DD'}. "
                        f"Số giá trị lỗi không parse được: {max(invalid_dates, 0)}."
                    ),
                    "affected_count": int(parsed.notna().sum()),
                }
            )

    # 5. Handle missing values (median for numeric, 'Unknown' for categorical, skip ID & date columns)
    id_cols = {c for c in cleaned.columns if is_id_column(cleaned[c], c, len(cleaned))}
    date_set = set(standardized_dates)
    imputed_summary: List[Dict[str, Any]] = []

    for col in cleaned.columns:
        null_cnt = int(cleaned[col].isna().sum())
        if null_cnt == 0:
            continue
        if col in id_cols:
            actions.append(
                {
                    "step": f"Cảnh báo Null trên khóa chính `{col}`",
                    "details": f"Phát hiện {null_cnt} giá trị null ở cột định danh. Đã loại bỏ các bản ghi thiếu khóa chính.",
                    "affected_count": null_cnt,
                }
            )
            cleaned = cleaned[cleaned[col].notna()].reset_index(drop=True)
            continue

        if col in date_set:
            # Forward-fill or drop only if completely missing; keep NaN flagged cleanly
            actions.append(
                {
                    "step": f"Giữ nguyên Null cột ngày `{col}`",
                    "details": f"Còn {null_cnt} giá trị ngày bị thiếu (không tự suy đoán ngày để tránh sai lệch Time Intelligence).",
                    "affected_count": null_cnt,
                }
            )
            continue

        if pd.api.types.is_numeric_dtype(cleaned[col]):
            median_val = float(cleaned[col].median())
            if pd.api.types.is_integer_dtype(cleaned[col]):
                median_val = int(round(median_val))
            cleaned[col] = cleaned[col].fillna(median_val)
            imputed_summary.append({"column": col, "strategy": f"Median ({median_val})", "filled": null_cnt})
            actions.append(
                {
                    "step": f"Điền thiếu cột số `{col}`",
                    "details": f"Đã điền {null_cnt} giá trị null bằng trung vị Median = {median_val}.",
                    "affected_count": null_cnt,
                }
            )
        else:
            cleaned[col] = cleaned[col].fillna("Unknown")
            imputed_summary.append({"column": col, "strategy": "Constant ('Unknown')", "filled": null_cnt})
            actions.append(
                {
                    "step": f"Điền thiếu cột phân loại `{col}`",
                    "details": f"Đã điền {null_cnt} giá trị null bằng nhãn 'Unknown' để bảo toàn phân bổ dữ liệu.",
                    "affected_count": null_cnt,
                }
            )

    # 6. Detect outliers (and optionally cap via IQR Winsorization)
    outliers_before = detect_outliers_summary(cleaned)
    outlier_total = sum(o["iqr_outlier_count"] for o in outliers_before)

    if outlier_total > 0:
        if cap_outliers:
            capped_total = 0
            for o in outliers_before:
                if o["iqr_outlier_count"] > 0:
                    col = o["column"]
                    cleaned[col] = cleaned[col].clip(lower=o["lower_bound"], upper=o["upper_bound"])
                    capped_total += o["iqr_outlier_count"]
            actions.append(
                {
                    "step": "Xử lý ngoại lai (IQR Winsorization)",
                    "details": f"Đã giới hạn (cap) {capped_total} điểm ngoại lai theo ngưỡng [Q1 - 1.5*IQR, Q3 + 1.5*IQR].",
                    "affected_count": capped_total,
                }
            )
        else:
            actions.append(
                {
                    "step": "Ghi nhận ngoại lai (Outliers - Bảo toàn dữ liệu thực)",
                    "details": (
                        f"Phát hiện {outlier_total} điểm ngoại lai theo quy tắc IQR trên "
                        f"{sum(1 for o in outliers_before if o['iqr_outlier_count'] > 0)} cột số. "
                        "Giữ nguyên giá trị thực để phân tích trên Boxplot và kiểm chứng nghiệp vụ."
                    ),
                    "affected_count": outlier_total,
                }
            )

    saved_path_str = ""
    if output_csv_path is not None:
        out = Path(output_csv_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        cleaned.to_csv(out, index=False, encoding="utf-8-sig")
        saved_path_str = str(out)

    report: Dict[str, Any] = {
        "rows_before": int(raw_rows),
        "cols_before": int(raw_cols),
        "rows_after": int(cleaned.shape[0]),
        "cols_after": int(cleaned.shape[1]),
        "duplicates_removed": dup_count,
        "fake_nulls_normalized": fake_null_hits,
        "standardized_date_columns": standardized_dates,
        "imputed_columns": imputed_summary,
        "remaining_null_cells": int(cleaned.isna().sum().sum()),
        "outliers_detected": outliers_before,
        "outliers_capped": cap_outliers,
        "actions": actions,
        "cleaned_csv_path": saved_path_str,
    }
    return cleaned, report
