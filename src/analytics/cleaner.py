"""Business-aware Data Cleaning & Interactive Cleaning Plan Engine.

Distinguishes:
- Business-valid natural outliers (e.g., Executive Salary, Enterprise Revenue, KPIs) -> tagged in `Attention_Tag`
- Impossible / data-entry errors (e.g., Age > 100 or Age < 0) -> `abs_value` or Q2 median/mean replacement
- Missing values -> `drop_rows`, `impute_mean`, `impute_median` (Q2), `impute_mode`, or `impute_unknown`
Supports Human-in-the-Loop proposal before execution AND smart business-aware defaults for automated runs.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.analytics.profiler import (
    CURRENCY_HINTS,
    detect_outliers_summary,
    is_date_like_series,
    is_id_column,
)

FAKE_NULL_VALUES = {"", "n/a", "na", "null", "none", "nan", "-", "--", "?", "unknown_null"}

AGE_HINTS = ("age", "tuoi", "do_tuoi")
KPI_MONEY_HINTS = CURRENCY_HINTS + (
    "kpi", "bonus", "income", "thu_nhap", "margin", "roi", "ebitda", "gmv", "arr", "mrr", "clv", "ltv", "target",
)
NON_NEGATIVE_HINTS = AGE_HINTS + (
    "hour", "hours", "min", "mins", "minute", "minutes", "second", "day", "days",
    "duration", "tenure", "experience", "qty", "quantity", "count", "units", "so_luong",
    "price", "cost", "salary", "revenue", "sales", "amount", "weight", "height", "distance",
)
PERCENT_HINTS = ("pct", "percent", "rate", "ty_le", "ratio_pct")


def _is_money_or_kpi_col(col_name: str) -> bool:
    low = col_name.lower()
    return any(h in low for h in KPI_MONEY_HINTS)


def _is_age_col(col_name: str) -> bool:
    low = col_name.lower().strip()
    return low == "age" or low == "tuoi" or any(
        low.endswith(f"_{h}") or low.startswith(f"{h}_") or h in low.split()
        for h in AGE_HINTS
    )


def _is_non_negative_col(col_name: str) -> bool:
    low = col_name.lower()
    return any(h in low for h in NON_NEGATIVE_HINTS)


def _normalize_raw_strings_preview(df: pd.DataFrame) -> pd.DataFrame:
    """Return copy with trimmed column names & fake nulls converted to NaN for accurate diagnosis."""
    work = df.copy()
    work.columns = [str(c).strip() for c in work.columns]
    for col_idx in range(work.shape[1]):
        s = work.iloc[:, col_idx]
        if pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            mask_not_na = s.notna()
            stripped = s.where(~mask_not_na, s.astype(str).str.strip())
            is_fake = stripped.where(~mask_not_na, stripped.astype(str).str.lower()).isin(FAKE_NULL_VALUES)
            work.iloc[:, col_idx] = stripped.mask(is_fake, np.nan)
    return work


def deduplicate_exact_structure(df: pd.DataFrame) -> tuple[pd.DataFrame, Dict[str, Any]]:
    """Automatically remove 100% identical duplicate columns AND exact duplicate rows BEFORE
    overview profiling and BEFORE generating the interactive Cleaning Proposal.

    - Exact duplicate columns: both duplicate column names and columns whose entire values
      match an earlier column 100% row-for-row (treating NaN == NaN).
    - Exact duplicate rows: 100% identical rows across all remaining columns.
    """
    rows_before, cols_before = df.shape
    work = df.copy()
    work.columns = [str(c).strip() for c in work.columns]

    # 1. Remove exact duplicate columns (by identical header OR 100% identical values)
    keep_indices: List[int] = []
    kept_names: List[str] = []
    kept_normalized_series: List[pd.Series] = []
    dropped_dup_cols: List[Dict[str, str]] = []

    for idx in range(work.shape[1]):
        col_name = work.columns[idx]
        s_raw = work.iloc[:, idx]
        # Normalize string whitespace for fair exact-equality comparison
        if pd.api.types.is_object_dtype(s_raw) or pd.api.types.is_string_dtype(s_raw):
            s_cmp = s_raw.where(s_raw.isna(), s_raw.astype(str).str.strip())
        else:
            s_cmp = s_raw

        duplicate_of: Optional[str] = None
        for k_name, k_series in zip(kept_names, kept_normalized_series):
            try:
                if s_cmp.equals(k_series):
                    duplicate_of = k_name
                    break
                # Also compare as string representation when dtypes differ (e.g. int64 vs float64/str copy)
                if s_cmp.isna().equals(k_series.isna()):
                    both_valid = s_cmp.notna()
                    if not both_valid.any() or (
                        s_cmp[both_valid].astype(str).reset_index(drop=True)
                        .equals(k_series[both_valid].astype(str).reset_index(drop=True))
                    ):
                        duplicate_of = k_name
                        break
            except Exception:
                continue

        if duplicate_of is not None:
            dropped_dup_cols.append({"dropped_column": col_name, "duplicate_of": duplicate_of})
        else:
            # Guard against duplicate column name with different content
            final_name = col_name
            suffix = 2
            while final_name in kept_names:
                final_name = f"{col_name}_{suffix}"
                suffix += 1
            keep_indices.append(idx)
            kept_names.append(final_name)
            kept_normalized_series.append(s_cmp)

    dedup_df = work.iloc[:, keep_indices].copy()
    dedup_df.columns = kept_names

    # 2. Remove exact duplicate rows
    dup_rows_count = int(dedup_df.duplicated().sum())
    if dup_rows_count > 0:
        dedup_df = dedup_df.drop_duplicates().reset_index(drop=True)

    summary: Dict[str, Any] = {
        "rows_before_dedup": int(rows_before),
        "cols_before_dedup": int(cols_before),
        "rows_after_dedup": int(dedup_df.shape[0]),
        "cols_after_dedup": int(dedup_df.shape[1]),
        "dropped_duplicate_columns": dropped_dup_cols,
        "dropped_duplicate_columns_count": len(dropped_dup_cols),
        "dropped_duplicate_rows": dup_rows_count,
    }
    return dedup_df, summary


def diagnose_and_propose_cleaning_plan(
    df: pd.DataFrame,
    dataset_name: str = "dataset",
) -> Dict[str, Any]:
    """Auto-remove exact duplicate columns & rows first, then diagnose remaining anomalies
    (nulls, negative typos, domain-impossible values, financial/KPI outliers) and propose a Cleaning Plan.
    """
    dedup_df, dedup_summary = deduplicate_exact_structure(df)
    work = _normalize_raw_strings_preview(dedup_df)
    total_rows = max(len(work), 1)
    id_cols = {c for c in work.columns if is_id_column(work[c], c, len(work))}
    date_cols = {c for c in work.columns if is_date_like_series(work[c], c)[0]}
    outlier_map = {o["column"]: o for o in detect_outliers_summary(work)}

    proposals: List[Dict[str, Any]] = []
    default_plan: Dict[str, Dict[str, str]] = {}

    def _register_default(col: str, category: str, action: str) -> None:
        default_plan.setdefault(col, {})[category] = action

    for col in work.columns:
        s = work[col]
        is_num = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        is_money_kpi = _is_money_or_kpi_col(col)
        is_age = _is_age_col(col)
        is_non_neg = _is_non_negative_col(col)

        # --------------------------------------------------------------
        # A. Negative value typo check (e.g., Age = -25, Hours = -3)
        # --------------------------------------------------------------
        if is_num and col not in id_cols and is_non_neg:
            neg_mask = s.notna() & (s < 0)
            neg_cnt = int(neg_mask.sum())
            if neg_cnt > 0:
                sample_negs = [round(float(v), 2) for v in s[neg_mask].head(5).tolist()]
                proposals.append(
                    {
                        "column": col,
                        "issue_type": "negative_value",
                        "affected_count": neg_cnt,
                        "affected_pct": round(neg_cnt / total_rows * 100, 2),
                        "diagnosis": f"Lỗi nhập liệu giá trị âm không hợp lệ (mẫu: {sample_negs})",
                        "recommended_action": "abs_value",
                        "reasoning": (
                            f"Cột `{col}` mang bản chất không âm nhưng có {neg_cnt} giá trị âm (khả năng cao nhập nhầm dấu '-'). "
                            "Đề xuất lấy trị tuyệt đối abs() kèm gắn nhãn `Attention_Tag` để Analyst đối chiếu lại."
                        ),
                        "alternatives": ["abs_value", "replace_impossible_median", "drop_rows", "tag_attention"],
                    }
                )
                _register_default(col, "negative", "abs_value")

        # --------------------------------------------------------------
        # B. Domain-impossible value check (e.g., Age > 100)
        # --------------------------------------------------------------
        if is_num and col not in id_cols and is_age:
            imp_mask = s.notna() & (s > 100)
            imp_cnt = int(imp_mask.sum())
            if imp_cnt > 0:
                sample_imps = [round(float(v), 2) for v in s[imp_mask].head(5).tolist()]
                valid_med = round(float(s[(s >= 0) & (s <= 100)].median()), 2) if ((s >= 0) & (s <= 100)).any() else 0
                proposals.append(
                    {
                        "column": col,
                        "issue_type": "domain_impossible",
                        "affected_count": imp_cnt,
                        "affected_pct": round(imp_cnt / total_rows * 100, 2),
                        "diagnosis": f"Lỗi nhập liệu vượt ngưỡng vật lý con người (0–100 tuổi; mẫu lỗi: {sample_imps})",
                        "recommended_action": "replace_impossible_median",
                        "reasoning": (
                            f"Tuổi > 100 (vd: {sample_imps}) có khả năng cao là lỗi nhập liệu. "
                            f"Đề xuất thay bằng trung vị Q2 = {valid_med} (kèm gắn `Attention_Tag`), hoặc lược bỏ dòng nếu tỷ lệ rất nhỏ."
                        ),
                        "alternatives": ["replace_impossible_median", "replace_impossible_mean", "drop_rows", "tag_attention"],
                    }
                )
                _register_default(col, "impossible", "replace_impossible_median")

        # --------------------------------------------------------------
        # C. Null / Missing values check
        # --------------------------------------------------------------
        null_cnt = int(s.isna().sum())
        if null_cnt > 0:
            null_pct = round(null_cnt / total_rows * 100, 2)
            if col in id_cols:
                proposals.append(
                    {
                        "column": col,
                        "issue_type": "missing_values",
                        "affected_count": null_cnt,
                        "affected_pct": null_pct,
                        "diagnosis": "Thiếu khóa chính (Primary Key)",
                        "recommended_action": "drop_rows",
                        "reasoning": "Khóa chính bắt buộc không được null để đảm bảo toàn vẹn Star Schema / Power BI.",
                        "alternatives": ["drop_rows", "tag_attention"],
                    }
                )
                _register_default(col, "null", "drop_rows")
            elif col in date_cols:
                proposals.append(
                    {
                        "column": col,
                        "issue_type": "missing_values",
                        "affected_count": null_cnt,
                        "affected_pct": null_pct,
                        "diagnosis": "Thiếu mốc thời gian (cột Date)",
                        "recommended_action": "tag_attention",
                        "reasoning": (
                            "Không nên tự đoán ngày vì sẽ làm sai lệch DimDate / Time Intelligence. "
                            "Đề xuất giữ null kèm gắn `Attention_Tag` (hoặc `drop_rows` nếu tỷ lệ thiếu < 3%)."
                        ),
                        "alternatives": ["tag_attention", "drop_rows", "keep"],
                    }
                )
                _register_default(col, "null", "tag_attention")
            elif is_num:
                non_null = s.dropna()
                skew = float(non_null.skew()) if len(non_null) >= 3 else 0.0
                has_out = bool(outlier_map.get(col, {}).get("iqr_outlier_count", 0) > 0)
                med_val = round(float(non_null.median()), 2) if len(non_null) else 0.0
                mean_val = round(float(non_null.mean()), 2) if len(non_null) else 0.0

                if abs(skew) < 0.5 and not has_out:
                    rec = "impute_mean"
                    why = (
                        f"Thiếu {null_cnt} ô ({null_pct}%). Phân phối khá đối xứng (skew={skew:.2f}, không có ngoại lai nặng) "
                        f"→ đề xuất điền trung bình mean() = {mean_val}."
                    )
                else:
                    rec = "impute_median"
                    why = (
                        f"Thiếu {null_cnt} ô ({null_pct}%). Phân phối lệch (skew={skew:.2f}) hoặc có ngoại lai "
                        f"→ đề xuất điền trung vị Q2 = {med_val} để tránh bị kéo lệch bởi giá trị cực lớn."
                    )
                if is_money_kpi:
                    why += " Vì đây là cột Tiền tệ/KPI, hệ thống cũng sẽ tự gắn `Attention_Tag` để bạn kiểm tra."

                proposals.append(
                    {
                        "column": col,
                        "issue_type": "missing_values",
                        "affected_count": null_cnt,
                        "affected_pct": null_pct,
                        "diagnosis": "Khuyết thiếu biến định lượng" + (" (Tiền tệ/KPI)" if is_money_kpi else ""),
                        "recommended_action": rec,
                        "reasoning": why,
                        "alternatives": ["impute_median", "impute_mean", "drop_rows", "tag_attention", "keep"],
                    }
                )
                _register_default(col, "null", rec)
            else:
                mode_series = s.dropna().mode()
                mode_val = str(mode_series.iloc[0]) if len(mode_series) > 0 else "Unknown"
                if null_pct <= 5.0 and len(mode_series) > 0:
                    rec = "impute_mode"
                    why = (
                        f"Thiếu ít ({null_cnt} ô, {null_pct}%). Đề xuất điền giá trị phổ biến nhất mode() = '{mode_val}', "
                        "hoặc dùng 'Unknown' / lược bỏ dòng nếu muốn giữ nguyên phân bổ gốc."
                    )
                else:
                    rec = "impute_unknown"
                    why = (
                        f"Thiếu {null_cnt} ô ({null_pct}%). Đề xuất điền nhãn 'Unknown' để không làm méo tỷ trọng nhóm phổ biến."
                    )
                proposals.append(
                    {
                        "column": col,
                        "issue_type": "missing_values",
                        "affected_count": null_cnt,
                        "affected_pct": null_pct,
                        "diagnosis": "Khuyết thiếu biến phân loại (có thể bỏ trống khi nhập liệu)",
                        "recommended_action": rec,
                        "reasoning": why,
                        "alternatives": ["impute_mode", "impute_unknown", "drop_rows", "tag_attention", "keep"],
                    }
                )
                _register_default(col, "null", rec)

        # --------------------------------------------------------------
        # D. Outliers check — Business-Valid (Money/KPI) vs General
        # --------------------------------------------------------------
        out_info = outlier_map.get(col)
        if out_info and out_info["iqr_outlier_count"] > 0:
            out_cnt = out_info["iqr_outlier_count"]
            out_pct = out_info["iqr_outlier_pct"]
            if is_money_kpi:
                diagnosis = "Ngoại lai trên cột Tiền tệ / Lương / KPI — Rất có thể là bản chất nghiệp vụ (vd: lương Giám đốc, đơn VIP)"
                rec = "tag_attention"
                why = (
                    f"Phát hiện {out_cnt} điểm ngoại lai ({out_pct}%, max={out_info['max_val']:,}). "
                    "KHÔNG nên xóa hay cắt cụt ngay vì có thể là dữ liệu thực quan trọng. "
                    "Đề xuất giữ nguyên số liệu và đánh nhãn `Attention_Tag` để Data Analyst xác minh."
                )
            else:
                diagnosis = "Ngoại lai thống kê theo quy tắc IQR (cần kiểm chứng nghiệp vụ trên Boxplot)"
                rec = "tag_attention"
                why = (
                    f"Phát hiện {out_cnt} điểm ngoại lai ({out_pct}%, ngưỡng IQR: [{out_info['lower_bound']}, {out_info['upper_bound']}]). "
                    "Đề xuất đánh nhãn `Attention_Tag` để giữ dữ liệu thực (hoặc chọn `cap_iqr` nếu cần giảm nhiễu cho mô hình)."
                )
            proposals.append(
                {
                    "column": col,
                    "issue_type": "outliers",
                    "affected_count": out_cnt,
                    "affected_pct": out_pct,
                    "diagnosis": diagnosis,
                    "recommended_action": rec,
                    "reasoning": why,
                    "alternatives": ["tag_attention", "keep", "cap_iqr", "drop_rows"],
                }
            )
            _register_default(col, "outlier", rec)

    return {
        "dataset_name": dataset_name,
        "auto_deduplication": dedup_summary,
        "total_rows": int(len(work)),
        "total_cols": int(work.shape[1]),
        "issues_found": len(proposals),
        "proposals": proposals,
        "recommended_cleaning_plan": default_plan,
        "analyst_prompt": (
            "Hệ thống đã tự động loại bỏ các cột & dòng trùng lặp hoàn toàn trước khi phân tích. "
            "Hãy xem lại bảng đề xuất làm sạch trên bảng sau khử trùng lặp và xác nhận phương án cho từng cột "
            "(vd: giữ đề xuất mặc định, hay đổi cột cụ thể sang drop_rows / impute_mean / impute_median / impute_mode / abs_value / tag_attention / cap_iqr)."
        ),
    }


def _append_tags(tag_series: pd.Series, mask: pd.Series, label: str) -> pd.Series:
    """Append a structured tag label onto rows where `mask` is True."""
    if not mask.any():
        return tag_series
    updated = tag_series.copy()
    for idx in updated.index[mask]:
        existing = str(updated.at[idx]).strip()
        if not existing or existing == "OK":
            updated.at[idx] = label
        elif label not in existing:
            updated.at[idx] = f"{existing} | {label}"
    return updated


def _resolve_plan_action(
    plan: Dict[str, Any],
    col: str,
    issue_key: str,
    fallback: str,
) -> str:
    """Accept both nested `{'Salary': {'outlier': 'tag_attention'}}` and flat `{'Salary': 'impute_median'}` plans."""
    entry = plan.get(col)
    if isinstance(entry, dict):
        return str(entry.get(issue_key, fallback)).strip().lower() or fallback
    if isinstance(entry, str) and entry.strip():
        return entry.strip().lower()
    return fallback


def clean_dataframe(
    df: pd.DataFrame,
    cap_outliers: bool = False,
    cleaning_plan: Optional[Dict[str, Any]] = None,
    output_csv_path: str | Path | None = None,
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    """Clean raw DataFrame using business-aware defaults or an Analyst-approved `cleaning_plan`.

    Supported per-column actions:
    - `drop_rows`, `impute_mean`, `impute_median`, `impute_mode`, `impute_unknown`
    - `abs_value`, `replace_impossible_median`, `replace_impossible_mean`
    - `tag_attention`, `cap_iqr`, `keep`

    Whenever any row has a money/KPI anomaly, typo correction, or flagged outlier, an `Attention_Tag`
    column is added so the Data Analyst can filter and review flagged rows immediately.
    """
    actions: List[Dict[str, Any]] = []
    raw_rows, raw_cols = df.shape

    # Compute intelligent business defaults on the pre-deduplicated dataset, then overlay user-approved plan
    diagnosis = diagnose_and_propose_cleaning_plan(df)
    effective_plan: Dict[str, Any] = dict(diagnosis["recommended_cleaning_plan"])
    if cleaning_plan:
        for k, v in cleaning_plan.items():
            if isinstance(v, dict) and isinstance(effective_plan.get(k), dict):
                merged = dict(effective_plan[k])
                merged.update(v)
                effective_plan[k] = merged
            else:
                effective_plan[k] = v

    # 1. Strip column names
    cleaned = df.copy()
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

    # 2. Auto-remove exact duplicate columns & exact duplicate rows upfront
    cleaned, dedup_summary = deduplicate_exact_structure(cleaned)
    dropped_dup_cols = dedup_summary["dropped_duplicate_columns"]
    dup_count = dedup_summary["dropped_duplicate_rows"]

    if dropped_dup_cols:
        pairs_str = ", ".join(f"`{d['dropped_column']}` (= `{d['duplicate_of']}`)" for d in dropped_dup_cols)
        actions.append(
            {
                "step": "Xóa cột trùng lặp hoàn toàn (Auto Pre-Dedup)",
                "details": f"Đã tự động xóa {len(dropped_dup_cols)} cột trùng lặp 100% giá trị: {pairs_str}.",
                "affected_count": len(dropped_dup_cols),
            }
        )

    if dup_count > 0:
        actions.append(
            {
                "step": "Xóa dòng trùng lặp hoàn toàn (Auto Pre-Dedup)",
                "details": f"Đã tự động xóa {dup_count} dòng trùng lặp 100% trên toàn bảng.",
                "affected_count": dup_count,
            }
        )

    # 3. Trim string whitespace & convert fake nulls to NaN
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

    # Re-check exact duplicate rows revealed after trimming whitespace / fake null normalization
    extra_dup_rows = int(cleaned.duplicated().sum())
    if extra_dup_rows > 0:
        cleaned = cleaned.drop_duplicates().reset_index(drop=True)
        dup_count += extra_dup_rows
        actions.append(
            {
                "step": "Loại bỏ dòng trùng lặp sau chuẩn hóa chuỗi",
                "details": f"Đã xóa thêm {extra_dup_rows} dòng trùng lặp phát sinh sau khi cắt khoảng trắng/null giả.",
                "affected_count": extra_dup_rows,
            }
        )

    # Prepare Attention_Tag tracker (aligned with cleaned.index)
    attention_tags = pd.Series("OK", index=cleaned.index, dtype="object")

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

    id_cols = {c for c in cleaned.columns if is_id_column(cleaned[c], c, len(cleaned))}
    date_set = set(standardized_dates)

    # 5. Handle negative value typos (e.g., Age = -25) & impossible domain values (e.g., Age > 100)
    for col in list(cleaned.columns):
        if col in id_cols or col in date_set:
            continue
        if not (pd.api.types.is_numeric_dtype(cleaned[col]) and not pd.api.types.is_bool_dtype(cleaned[col])):
            continue

        if _is_non_negative_col(col):
            neg_mask = cleaned[col].notna() & (cleaned[col] < 0)
            neg_cnt = int(neg_mask.sum())
            if neg_cnt > 0:
                neg_action = _resolve_plan_action(effective_plan, col, "negative", "abs_value")
                if neg_action == "abs_value":
                    cleaned.loc[neg_mask, col] = cleaned.loc[neg_mask, col].abs()
                    attention_tags = _append_tags(attention_tags, neg_mask, f"CẦN CHÚ Ý: Đã lấy abs() giá trị âm ({col})")
                    actions.append(
                        {
                            "step": f"Chuyển trị tuyệt đối giá trị âm `{col}`",
                            "details": f"Đã lấy abs() cho {neg_cnt} giá trị âm (nhập nhầm dấu '-') và gắn nhãn Attention_Tag.",
                            "affected_count": neg_cnt,
                        }
                    )
                elif neg_action == "drop_rows":
                    keep_mask = ~neg_mask
                    cleaned = cleaned.loc[keep_mask].reset_index(drop=True)
                    attention_tags = attention_tags.loc[keep_mask].reset_index(drop=True)
                    actions.append(
                        {
                            "step": f"Lược bỏ dòng giá trị âm `{col}`",
                            "details": f"Đã xóa {neg_cnt} dòng có giá trị âm không hợp lệ.",
                            "affected_count": neg_cnt,
                        }
                    )
                elif neg_action in ("replace_impossible_median", "impute_median"):
                    valid_vals = cleaned.loc[cleaned[col] >= 0, col].dropna()
                    med = float(valid_vals.median()) if len(valid_vals) else 0.0
                    cleaned.loc[neg_mask, col] = med
                    attention_tags = _append_tags(attention_tags, neg_mask, f"CẦN CHÚ Ý: Thay giá trị âm bằng Q2 ({col})")
                    actions.append(
                        {
                            "step": f"Thay giá trị âm bằng Q2 `{col}`",
                            "details": f"Đã thay {neg_cnt} giá trị âm bằng trung vị Q2 = {round(med, 2)} và gắn Attention_Tag.",
                            "affected_count": neg_cnt,
                        }
                    )
                else:
                    attention_tags = _append_tags(attention_tags, neg_mask, f"CẦN CHÚ Ý: Giá trị âm ({col})")
                    actions.append(
                        {
                            "step": f"Đánh nhãn giá trị âm `{col}`",
                            "details": f"Giữ nguyên {neg_cnt} giá trị âm và gắn nhãn Attention_Tag để Analyst xử lý.",
                            "affected_count": neg_cnt,
                        }
                    )

        if _is_age_col(col):
            imp_mask = cleaned[col].notna() & (cleaned[col] > 100)
            imp_cnt = int(imp_mask.sum())
            if imp_cnt > 0:
                imp_action = _resolve_plan_action(effective_plan, col, "impossible", "replace_impossible_median")
                valid_age = cleaned.loc[(cleaned[col] >= 0) & (cleaned[col] <= 100), col].dropna()
                if imp_action in ("replace_impossible_median", "impute_median"):
                    med_age = float(valid_age.median()) if len(valid_age) else 30.0
                    if pd.api.types.is_integer_dtype(cleaned[col]):
                        med_age = int(round(med_age))
                    cleaned.loc[imp_mask, col] = med_age
                    attention_tags = _append_tags(attention_tags, imp_mask, f"CẦN CHÚ Ý: Tuổi >100 đã thay bằng Q2 ({col})")
                    actions.append(
                        {
                            "step": f"Sửa lỗi tuổi phi logic (>100) `{col}`",
                            "details": f"Đã thay {imp_cnt} giá trị tuổi > 100 bằng trung vị Q2 = {med_age} và gắn Attention_Tag.",
                            "affected_count": imp_cnt,
                        }
                    )
                elif imp_action in ("replace_impossible_mean", "impute_mean"):
                    mean_age = round(float(valid_age.mean()), 1) if len(valid_age) else 30.0
                    if pd.api.types.is_integer_dtype(cleaned[col]):
                        mean_age = int(round(mean_age))
                    cleaned.loc[imp_mask, col] = mean_age
                    attention_tags = _append_tags(attention_tags, imp_mask, f"CẦN CHÚ Ý: Tuổi >100 đã thay bằng Mean ({col})")
                    actions.append(
                        {
                            "step": f"Sửa lỗi tuổi phi logic (>100) `{col}`",
                            "details": f"Đã thay {imp_cnt} giá trị tuổi > 100 bằng trung bình Mean = {mean_age} và gắn Attention_Tag.",
                            "affected_count": imp_cnt,
                        }
                    )
                elif imp_action == "drop_rows":
                    keep_mask = ~imp_mask
                    cleaned = cleaned.loc[keep_mask].reset_index(drop=True)
                    attention_tags = attention_tags.loc[keep_mask].reset_index(drop=True)
                    actions.append(
                        {
                            "step": f"Lược bỏ dòng tuổi phi logic (>100) `{col}`",
                            "details": f"Đã xóa {imp_cnt} dòng có tuổi vượt ngưỡng vật lý > 100.",
                            "affected_count": imp_cnt,
                        }
                    )
                else:
                    attention_tags = _append_tags(attention_tags, imp_mask, f"CẦN CHÚ Ý: Tuổi >100 lỗi nhập liệu ({col})")
                    actions.append(
                        {
                            "step": f"Đánh nhãn tuổi >100 `{col}`",
                            "details": f"Giữ nguyên {imp_cnt} giá trị tuổi > 100 và gắn nhãn Attention_Tag.",
                            "affected_count": imp_cnt,
                        }
                    )

    # 6. Handle missing values according to approved plan or smart business defaults
    imputed_summary: List[Dict[str, Any]] = []
    for col in list(cleaned.columns):
        null_mask = cleaned[col].isna()
        null_cnt = int(null_mask.sum())
        if null_cnt == 0:
            continue

        is_money_kpi = _is_money_or_kpi_col(col)
        is_num = pd.api.types.is_numeric_dtype(cleaned[col]) and not pd.api.types.is_bool_dtype(cleaned[col])
        default_null_act = "drop_rows" if col in id_cols else (
            "tag_attention" if col in date_set else ("impute_median" if is_num else "impute_unknown")
        )
        action = _resolve_plan_action(effective_plan, col, "null", default_null_act)

        if action == "drop_rows":
            keep_mask = ~null_mask
            cleaned = cleaned.loc[keep_mask].reset_index(drop=True)
            attention_tags = attention_tags.loc[keep_mask].reset_index(drop=True)
            actions.append(
                {
                    "step": f"Lược bỏ dòng thiếu `{col}`",
                    "details": f"Đã xóa {null_cnt} dòng bị null trên cột `{col}`.",
                    "affected_count": null_cnt,
                }
            )
            continue

        if action in ("tag_attention", "keep"):
            if action == "tag_attention" or is_money_kpi:
                attention_tags = _append_tags(attention_tags, null_mask, f"CẦN CHÚ Ý: Thiếu dữ liệu ({col})")
            actions.append(
                {
                    "step": f"Giữ nguyên & đánh nhãn Null `{col}`",
                    "details": f"Giữ nguyên {null_cnt} ô null trên cột `{col}`" + (" và gắn Attention_Tag." if action == "tag_attention" else "."),
                    "affected_count": null_cnt,
                }
            )
            continue

        if is_num:
            if action == "impute_mean":
                fill_val = round(float(cleaned[col].mean()), 4)
                strat = f"Mean ({fill_val})"
            elif action == "impute_mode":
                m = cleaned[col].dropna().mode()
                fill_val = float(m.iloc[0]) if len(m) else float(cleaned[col].median())
                strat = f"Mode ({fill_val})"
            else:
                fill_val = float(cleaned[col].median())
                strat = f"Q2 Median ({round(fill_val, 4)})"

            if pd.api.types.is_integer_dtype(cleaned[col]):
                fill_val = int(round(fill_val))
            cleaned[col] = cleaned[col].fillna(fill_val)
            if is_money_kpi:
                attention_tags = _append_tags(attention_tags, null_mask, f"CẦN CHÚ Ý: Null tiền tệ/KPI đã điền {strat} ({col})")
            imputed_summary.append({"column": col, "strategy": strat, "filled": null_cnt})
            actions.append(
                {
                    "step": f"Điền khuyết cột số `{col}`",
                    "details": f"Đã điền {null_cnt} ô null bằng {strat}" + (" (có gắn Attention_Tag vì là cột tiền/KPI)." if is_money_kpi else "."),
                    "affected_count": null_cnt,
                }
            )
        else:
            if action == "impute_mode":
                m = cleaned[col].dropna().mode()
                fill_str = str(m.iloc[0]) if len(m) else "Unknown"
                strat = f"Mode ('{fill_str}')"
            else:
                fill_str = "Unknown"
                strat = "Constant ('Unknown')"
            cleaned[col] = cleaned[col].fillna(fill_str)
            imputed_summary.append({"column": col, "strategy": strat, "filled": null_cnt})
            actions.append(
                {
                    "step": f"Điền khuyết cột phân loại `{col}`",
                    "details": f"Đã điền {null_cnt} ô null bằng {strat}.",
                    "affected_count": null_cnt,
                }
            )

    # 7. Detect & handle outliers (business-aware tagging vs IQR Winsorization)
    outliers_before = detect_outliers_summary(cleaned)
    for o in outliers_before:
        if o["iqr_outlier_count"] == 0:
            continue
        col = o["column"]
        is_money_kpi = _is_money_or_kpi_col(col)
        default_out_act = "cap_iqr" if cap_outliers else "tag_attention"
        out_action = _resolve_plan_action(effective_plan, col, "outlier", default_out_act)
        out_mask = cleaned[col].notna() & ((cleaned[col] < o["lower_bound"]) | (cleaned[col] > o["upper_bound"]))
        out_cnt = int(out_mask.sum())
        if out_cnt == 0:
            continue

        if out_action == "cap_iqr":
            cleaned[col] = cleaned[col].clip(lower=o["lower_bound"], upper=o["upper_bound"])
            attention_tags = _append_tags(attention_tags, out_mask, f"CẦN CHÚ Ý: Ngoại lai đã cap IQR ({col})")
            actions.append(
                {
                    "step": f"Giới hạn ngoại lai IQR `{col}`",
                    "details": f"Đã cap {out_cnt} điểm ngoại lai về khoảng [{o['lower_bound']}, {o['upper_bound']}].",
                    "affected_count": out_cnt,
                }
            )
        elif out_action == "drop_rows":
            keep_mask = ~out_mask
            cleaned = cleaned.loc[keep_mask].reset_index(drop=True)
            attention_tags = attention_tags.loc[keep_mask].reset_index(drop=True)
            actions.append(
                {
                    "step": f"Lược bỏ dòng ngoại lai `{col}`",
                    "details": f"Đã xóa {out_cnt} dòng ngoại lai trên cột `{col}` theo yêu cầu Analyst.",
                    "affected_count": out_cnt,
                }
            )
        elif out_action == "tag_attention":
            tag_label = (
                f"CẦN CHÚ Ý: Ngoại lai tiền tệ/KPI - kiểm tra bản chất ({col})"
                if is_money_kpi
                else f"CẦN CHÚ Ý: Ngoại lai IQR ({col})"
            )
            attention_tags = _append_tags(attention_tags, out_mask, tag_label)
            actions.append(
                {
                    "step": f"Đánh nhãn ngoại lai `{col}`" + (" (Tiền tệ/KPI)" if is_money_kpi else ""),
                    "details": (
                        f"Giữ nguyên {out_cnt} điểm ngoại lai thực (max={o['max_val']:,}) và gắn nhãn vào cột `Attention_Tag` "
                        "để Data Analyst dễ lọc & xác định bản chất nghiệp vụ."
                    ),
                    "affected_count": out_cnt,
                }
            )
        else:
            actions.append(
                {
                    "step": f"Giữ nguyên ngoại lai `{col}`",
                    "details": f"Ghi nhận {out_cnt} điểm ngoại lai theo bản chất nghiệp vụ (không can thiệp).",
                    "affected_count": out_cnt,
                }
            )

    # Attach `Attention_Tag` column whenever at least 1 row was flagged for Analyst review
    flagged_rows_count = int((attention_tags != "OK").sum())
    attention_tag_breakdown: Dict[str, int] = {}
    if flagged_rows_count > 0:
        cleaned["Attention_Tag"] = attention_tags.values
        attention_tag_breakdown = (
            attention_tags[attention_tags != "OK"].value_counts().head(15).to_dict()
        )
        actions.append(
            {
                "step": "Tạo cột nhãn cảnh báo `Attention_Tag`",
                "details": (
                    f"Đã đánh nhãn {flagged_rows_count} dòng cần Data Analyst chú ý "
                    "(ngoại lai tiền tệ/KPI, lỗi nhập liệu đã sửa hoặc dữ liệu khuyết nhạy cảm)."
                ),
                "affected_count": flagged_rows_count,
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
        "rows_after_dedup": int(dedup_summary["rows_after_dedup"]),
        "cols_after_dedup": int(dedup_summary["cols_after_dedup"]),
        "rows_after": int(cleaned.shape[0]),
        "cols_after": int(cleaned.shape[1]),
        "duplicate_columns_removed": dropped_dup_cols,
        "duplicate_columns_removed_count": len(dropped_dup_cols),
        "duplicates_removed": dup_count,
        "fake_nulls_normalized": fake_null_hits,
        "standardized_date_columns": standardized_dates,
        "imputed_columns": imputed_summary,
        "remaining_null_cells": int(cleaned.isna().sum().sum()),
        "outliers_detected": outliers_before,
        "outliers_capped": cap_outliers,
        "flagged_attention_rows": flagged_rows_count,
        "attention_tag_breakdown": attention_tag_breakdown,
        "applied_cleaning_plan": effective_plan,
        "actions": actions,
        "cleaned_csv_path": saved_path_str,
    }
    return cleaned, report
