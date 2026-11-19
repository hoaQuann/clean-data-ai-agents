"""Star Schema (Dim-Fact) builder with mandatory DimDate and Power BI Model Relationship table."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.analytics.profiler import is_date_like_series, is_id_column
from src.llm.factory import get_pro_llm, has_valid_api_key

DAY_ABBR = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# Heuristic semantic buckets when grouping attributes into Dimension tables without LLM
DIM_BUCKETS: List[tuple[str, str, tuple[str, ...], str]] = [
    (
        "DimCustomerProfile",
        "ProfileKey",
        ("customer", "client", "segment", "tier", "region", "country", "city", "age", "gender", "industry", "company", "account", "khach"),
        "Whole number; profile is a segment combination, not a unique customer",
    ),
    (
        "DimProduct",
        "ProductKey",
        ("product", "item", "sku", "brand", "plan", "service", "model", "car", "san_pham"),
        "Whole number",
    ),
    (
        "DimIssue",
        "IssueKey",
        ("issue", "ticket_type", "category", "sub_category", "subcategory", "problem", "priority", "severity", "reason", "status", "loai"),
        "Whole number",
    ),
    (
        "DimSupportRoute",
        "RouteKey",
        ("channel", "path", "route", "source", "team", "agent", "queue", "department", "kenh", "phong_ban"),
        "Whole number; channel and path combined to keep the model small",
    ),
    (
        "DimEmployee",
        "EmployeeKey",
        ("employee", "staff", "manager", "role", "position", "education", "hr", "nhan_vien"),
        "Whole number",
    ),
    (
        "DimDataQuality",
        "DataQualityKey",
        ("attention_tag", "quality_flag", "review_tag"),
        "Whole number; analyst attention tags for money/KPI outliers and data-entry fixes",
    ),
]


def _pascal_case(name: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", name)
    if not tokens:
        return "Dataset"
    return "".join(t[:1].upper() + t[1:] for t in tokens)


def generate_dim_date(start_date: date, end_date: date) -> pd.DataFrame:
    """Generate mandatory DimDate table with exact Power BI schema:
    Date (YYYY-MM-DD), Year, Quarter, MonthNo, MonthName, YearMonth (YYYY-MM),
    YearMonthSort (YYYYMM), DayofWeek (3-char: Mon, Tue, ...).
    """
    # Expand to full calendar years for Power BI Time Intelligence (TOTALYTD, YoY, etc.)
    full_start = date(start_date.year, 1, 1)
    full_end = date(end_date.year, 12, 31)
    dates = pd.date_range(start=full_start, end=full_end, freq="D")

    dim_date = pd.DataFrame(
        {
            "Date": dates.strftime("%Y-%m-%d"),
            "Year": dates.year.astype(int),
            "Quarter": "Q" + dates.quarter.astype(str),
            "MonthNo": dates.month.astype(int),
            "MonthName": dates.strftime("%B"),
            "YearMonth": dates.strftime("%Y-%m"),
            "YearMonthSort": (dates.year * 100 + dates.month).astype(int),
            "DayofWeek": [DAY_ABBR[d.weekday()] for d in dates],
        }
    )
    return dim_date


def _propose_dim_plan_with_llm(
    df: pd.DataFrame,
    dataset_name: str,
    candidate_dim_cols: List[str],
) -> Optional[List[Dict[str, Any]]]:
    """Ask Gemini Pro to propose clean Dimension groupings for categorical/attribute columns."""
    if not candidate_dim_cols or not has_valid_api_key():
        return None
    try:
        llm = get_pro_llm(temperature=0.1)
        col_stats = [
            {
                "column": c,
                "nunique": int(df[c].nunique(dropna=True)),
                "sample_values": [str(v) for v in df[c].dropna().unique()[:4]],
            }
            for c in candidate_dim_cols
        ]
        prompt = (
            "Bạn là kiến trúc sư Power BI Star Schema. Hãy gom các cột thuộc tính dưới đây thành 2-5 bảng Dimension (Dim...) hợp lý, gọn nhẹ.\n"
            f"Dataset: {dataset_name}\n"
            f"Các cột thuộc tính cần gom: {json.dumps(col_stats, ensure_ascii=False)}\n\n"
            "Quy tắc:\n"
            "1. Mỗi cột trong danh sách phải xuất hiện đúng 1 lần trong đúng 1 bảng Dim.\n"
            "2. Tên bảng bắt đầu bằng 'Dim' dạng PascalCase (vd: DimProduct, DimCustomerProfile, DimIssue, DimSupportRoute).\n"
            "3. Surrogate key kết thúc bằng 'Key' dạng PascalCase (vd: ProductKey, ProfileKey, IssueKey, RouteKey).\n"
            "4. Ghi Setup notes ngắn gọn bằng tiếng Anh chuẩn Power BI (vd: 'Whole number' hoặc 'Whole number; channel and path combined to keep the model small').\n\n"
            "CHỈ trả về JSON array theo mẫu:\n"
            '[{"dim_name": "DimProduct", "key_name": "ProductKey", "columns": ["Product", "Plan"], "setup_notes": "Whole number"}]'
        )
        resp = llm.invoke(prompt)
        text = str(resp.content).strip()
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if not match:
            return None
        plan = json.loads(match.group(0))
        if not isinstance(plan, list) or not plan:
            return None

        # Validate every candidate column is covered exactly once
        seen: set[str] = set()
        valid_plan: List[Dict[str, Any]] = []
        valid_set = set(candidate_dim_cols)
        for item in plan:
            cols = [c for c in item.get("columns", []) if c in valid_set and c not in seen]
            if not cols:
                continue
            seen.update(cols)
            dim_name = str(item.get("dim_name", "")).strip()
            if not dim_name.startswith("Dim"):
                dim_name = f"Dim{_pascal_case(dim_name or cols[0])}"
            key_name = str(item.get("key_name", "")).strip()
            if not key_name.endswith("Key"):
                key_name = f"{dim_name.replace('Dim', '')}Key"
            valid_plan.append(
                {
                    "dim_name": dim_name,
                    "key_name": key_name,
                    "columns": cols,
                    "setup_notes": str(item.get("setup_notes", "Whole number")).strip() or "Whole number",
                }
            )

        remaining = [c for c in candidate_dim_cols if c not in seen]
        if remaining:
            valid_plan.append(
                {
                    "dim_name": "DimAttributes",
                    "key_name": "AttributeKey",
                    "columns": remaining,
                    "setup_notes": "Whole number; combined remaining categorical attributes",
                }
            )
        return valid_plan or None
    except Exception:
        return None


def _propose_dim_plan_heuristic(candidate_dim_cols: List[str]) -> List[Dict[str, Any]]:
    """Group categorical columns into logical Dimension tables deterministically."""
    assigned: Dict[str, Dict[str, Any]] = {}
    unassigned: List[str] = []

    for col in candidate_dim_cols:
        col_lower = col.lower()
        matched = False
        for dim_name, key_name, keywords, note in DIM_BUCKETS:
            if any(kw in col_lower for kw in keywords):
                if dim_name not in assigned:
                    assigned[dim_name] = {
                        "dim_name": dim_name,
                        "key_name": key_name,
                        "columns": [],
                        "setup_notes": note,
                    }
                assigned[dim_name]["columns"].append(col)
                matched = True
                break
        if not matched:
            unassigned.append(col)

    plan = list(assigned.values())
    if unassigned:
        # If there are only 1-2 remaining cols, give a clean Dim name; otherwise combine into DimCategory
        if len(unassigned) == 1:
            base = _pascal_case(unassigned[0])
            plan.append(
                {
                    "dim_name": f"Dim{base}",
                    "key_name": f"{base}Key",
                    "columns": unassigned,
                    "setup_notes": "Whole number",
                }
            )
        else:
            plan.append(
                {
                    "dim_name": "DimCategory",
                    "key_name": "CategoryKey",
                    "columns": unassigned,
                    "setup_notes": "Whole number; combined descriptive attributes to keep the model small",
                }
            )
    return plan


def build_star_schema(
    df: pd.DataFrame,
    dataset_name: str,
    output_dir: str | Path,
    use_llm: bool = True,
) -> Dict[str, Any]:
    """Design and materialize Power BI Star Schema:
    - Mandatory DimDate (8 required fields)
    - Auto-generated Dim* tables with Whole Number surrogate keys
    - Fact<DatasetName> table with foreign keys + measures
    - Model Relationship table matching Power BI standard (7 required columns)
    """
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    work = df.copy()
    fact_name = f"Fact{_pascal_case(dataset_name)}"

    # Identify column roles
    date_cols: List[str] = []
    id_cols: List[str] = []
    numeric_measures: List[str] = []
    dim_candidate_cols: List[str] = []

    for col in work.columns:
        is_dt, _ = is_date_like_series(work[col], col)
        if is_dt:
            date_cols.append(col)
        elif is_id_column(work[col], col, len(work)):
            id_cols.append(col)
        elif pd.api.types.is_numeric_dtype(work[col]) and not pd.api.types.is_bool_dtype(work[col]):
            numeric_measures.append(col)
        else:
            dim_candidate_cols.append(col)

    # 1. Build Mandatory DimDate
    all_dates: List[pd.Timestamp] = []
    fact_date_keys: List[tuple[str, str]] = []  # (original_col, normalized_date_col_in_fact)

    for col in date_cols:
        parsed = pd.to_datetime(work[col], errors="coerce", format="mixed")
        valid = parsed.dropna()
        if len(valid) > 0:
            all_dates.extend([valid.min(), valid.max()])
        date_key_col = col
        # Ensure Fact date key is strictly YYYY-MM-DD for exact 1 -> * join to DimDate[Date]
        work[date_key_col] = parsed.dt.strftime("%Y-%m-%d")
        fact_date_keys.append((col, date_key_col))

    if all_dates:
        min_dt = min(all_dates).date()
        max_dt = max(all_dates).date()
    else:
        today = date.today()
        min_dt = date(today.year, 1, 1)
        max_dt = date(today.year, 12, 31)

    dim_date_df = generate_dim_date(min_dt, max_dt)
    dim_date_path = out_path / "DimDate.csv"
    dim_date_df.to_csv(dim_date_path, index=False, encoding="utf-8-sig")

    tables_meta: List[Dict[str, Any]] = [
        {
            "table_name": "DimDate",
            "table_type": "Dimension (Mandatory Calendar)",
            "rows": int(len(dim_date_df)),
            "columns": dim_date_df.columns.tolist(),
            "csv_path": str(dim_date_path),
        }
    ]
    relationships: List[Dict[str, str]] = []

    if fact_date_keys:
        for idx, (_, date_key_col) in enumerate(fact_date_keys):
            relationships.append(
                {
                    "Dimension": "DimDate",
                    "One-side key": "Date",
                    "Fact": fact_name,
                    "Many-side key": date_key_col,
                    "Cardinality": "1 → *",
                    "Status / direction": "Active; Single" if idx == 0 else "Inactive; Single",
                    "Setup notes": (
                        "Date; mark DimDate as date table"
                        if idx == 0
                        else "Date; role-playing date — activate in DAX with USERELATIONSHIP"
                    ),
                }
            )
    else:
        # Still record DimDate in Model Relationship notes even if dataset lacked a date column
        relationships.append(
            {
                "Dimension": "DimDate",
                "One-side key": "Date",
                "Fact": fact_name,
                "Many-side key": "(No date column in source — add Date column to connect)",
                "Cardinality": "1 → *",
                "Status / direction": "Inactive; Single",
                "Setup notes": "Date; mark DimDate as date table (standalone calendar ready for Power BI)",
            }
        )

    # 2. Propose and build Dimension tables
    dim_plan = (
        _propose_dim_plan_with_llm(work, dataset_name, dim_candidate_cols)
        if use_llm
        else None
    )
    if not dim_plan:
        dim_plan = _propose_dim_plan_heuristic(dim_candidate_cols)

    fact_df = work[id_cols + [dk for _, dk in fact_date_keys] + numeric_measures].copy()

    # Keep track of surrogate keys to insert cleanly at front of Fact table
    inserted_fk_cols: List[str] = []

    for spec in dim_plan:
        dim_name = spec["dim_name"]
        key_name = spec["key_name"]
        cols = spec["columns"]
        setup_notes = spec["setup_notes"]

        # Ensure key_name does not collide with existing columns
        while key_name in fact_df.columns or key_name in cols:
            key_name = f"{key_name}_SK"

        dim_subset = work[cols].copy()
        for c in cols:
            dim_subset[c] = dim_subset[c].fillna("Unknown").astype(str)

        dim_df = dim_subset.drop_duplicates().sort_values(by=cols).reset_index(drop=True)
        dim_df.insert(0, key_name, np.arange(1, len(dim_df) + 1, dtype=int))

        dim_csv = out_path / f"{dim_name}.csv"
        dim_df.to_csv(dim_csv, index=False, encoding="utf-8-sig")

        # Map foreign key back to Fact table
        merged_keys = dim_subset.merge(dim_df, on=cols, how="left")[key_name].astype(int)
        fact_df[key_name] = merged_keys.values
        inserted_fk_cols.append(key_name)

        tables_meta.append(
            {
                "table_name": dim_name,
                "table_type": "Dimension",
                "rows": int(len(dim_df)),
                "columns": dim_df.columns.tolist(),
                "csv_path": str(dim_csv),
            }
        )
        relationships.append(
            {
                "Dimension": dim_name,
                "One-side key": key_name,
                "Fact": fact_name,
                "Many-side key": key_name,
                "Cardinality": "1 → *",
                "Status / direction": "Active; Single",
                "Setup notes": setup_notes,
            }
        )

    # Reorder Fact columns cleanly: IDs -> Date keys -> Surrogate FKs -> Numeric Measures
    ordered_fact_cols = id_cols + [dk for _, dk in fact_date_keys] + inserted_fk_cols + numeric_measures
    fact_df = fact_df[ordered_fact_cols]

    fact_csv = out_path / f"{fact_name}.csv"
    fact_df.to_csv(fact_csv, index=False, encoding="utf-8-sig")

    tables_meta.append(
        {
            "table_name": fact_name,
            "table_type": "Fact",
            "rows": int(len(fact_df)),
            "columns": fact_df.columns.tolist(),
            "csv_path": str(fact_csv),
        }
    )

    # Save Model Relationship CSV too for convenience
    rel_df = pd.DataFrame(relationships)
    rel_csv = out_path / "Model_Relationship.csv"
    rel_df.to_csv(rel_csv, index=False, encoding="utf-8-sig")

    return {
        "fact_table": fact_name,
        "dim_date_range": f"{dim_date_df['Date'].iloc[0]} -> {dim_date_df['Date'].iloc[-1]}",
        "dim_date_columns": dim_date_df.columns.tolist(),
        "tables": tables_meta,
        "relationships": relationships,
        "output_dir": str(out_path),
        "relationship_csv": str(rel_csv),
    }
