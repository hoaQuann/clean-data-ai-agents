"""RAG-First + LLM KPI Discovery & Derived KPI Recommendation Engine.

1. Consults the RAG Knowledge Base first to detect organization/domain KPI rules matching the dataset.
2. Computes exact Core KPIs directly from the active DataFrame (zero hallucinated numbers).
3. Proposes Derived / New KPIs with exact Power BI DAX & SQL/Python formulas and data transformation steps,
   enriched by Google Gemini Pro (with automatic fallback) when API key is configured.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from src.analytics.profiler import (
    CURRENCY_HINTS,
    is_date_like_series,
    is_id_column,
)
from src.llm.factory import (
    get_candidate_models,
    get_llm_by_name,
    has_valid_api_key,
    is_transient_or_unavailable_error,
)
from src.rag.knowledge_base import get_knowledge_base


def _pascal_fact_name(dataset_name: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", dataset_name or "Dataset")
    return "Fact" + "".join(t[:1].upper() + t[1:] for t in tokens) if tokens else "FactData"


def _find_col_by_hints(cols: List[str], hints: tuple[str, ...]) -> Optional[str]:
    for c in cols:
        low = c.lower()
        if any(h in low for h in hints):
            return c
    return None


def _compute_deterministic_core_kpis(
    df: pd.DataFrame,
    fact_name: str,
) -> List[Dict[str, Any]]:
    """Compute factual Core KPIs directly from DataFrame columns."""
    kpis: List[Dict[str, Any]] = []
    n_rows = len(df)
    id_cols = [c for c in df.columns if is_id_column(df[c], c, n_rows)]
    date_cols = [c for c in df.columns if is_date_like_series(df[c], c)[0]]
    bool_cols = [c for c in df.columns if pd.api.types.is_bool_dtype(df[c])]
    num_cols = [
        c
        for c in df.select_dtypes(include=[np.number]).columns
        if c not in id_cols and c not in bool_cols and df[c].nunique(dropna=True) > 2
    ]

    # 1. Volume / Grain KPI
    if id_cols:
        pk = id_cols[0]
        uniq = int(df[pk].nunique(dropna=True))
        kpis.append(
            {
                "Tên KPI": f"Tổng số bản ghi duy nhất ({pk})",
                "Nguồn xác định": "Phân tích cấu trúc dữ liệu",
                "Cột sử dụng": pk,
                "Giá trị hiện tại": f"{uniq:,}",
                "Công thức DAX / SQL": f"DISTINCTCOUNT({fact_name}[{pk}])",
                "Ý nghĩa nghiệp vụ": "Đo quy mô tổng thể (grain chính) làm mẫu số cho các tỷ lệ hiệu suất.",
            }
        )
    else:
        kpis.append(
            {
                "Tên KPI": "Tổng số bản ghi (Total Records)",
                "Nguồn xác định": "Phân tích cấu trúc dữ liệu",
                "Cột sử dụng": "(Toàn bảng)",
                "Giá trị hiện tại": f"{n_rows:,}",
                "Công thức DAX / SQL": f"COUNTROWS({fact_name})",
                "Ý nghĩa nghiệp vụ": "Đo tổng khối lượng giao dịch / bản ghi trong kỳ phân tích.",
            }
        )

    # 2. Numeric Measure KPIs (smart Sum vs Avg based on column semantics)
    score_hints = ("score", "rating", "csat", "nps", "rank", "age", "rate", "pct", "ratio", "hour", "min", "day", "duration")
    for col in num_cols[:6]:
        s = df[col].dropna()
        if len(s) == 0:
            continue
        low = col.lower()
        is_avg_primary = any(h in low for h in score_hints)
        is_currency = any(h in low for h in CURRENCY_HINTS)

        if is_avg_primary and not is_currency:
            avg_v = float(s.mean())
            med_v = float(s.median())
            kpis.append(
                {
                    "Tên KPI": f"Trung bình {col} (Avg {col})",
                    "Nguồn xác định": "Phân tích biến định lượng",
                    "Cột sử dụng": col,
                    "Giá trị hiện tại": f"{avg_v:,.2f} (Q2 Median: {med_v:,.2f})",
                    "Công thức DAX / SQL": f"AVERAGE({fact_name}[{col}])",
                    "Ý nghĩa nghiệp vụ": f"Đo mức hiệu suất / trải nghiệm trung tâm của `{col}`; nên theo dõi song song với trung vị Q2 để tránh nhiễu ngoại lai.",
                }
            )
        else:
            sum_v = float(s.sum())
            avg_v = float(s.mean())
            kpis.append(
                {
                    "Tên KPI": f"Tổng {col} (Total {col})",
                    "Nguồn xác định": "Phân tích biến tài chính / định lượng",
                    "Cột sử dụng": col,
                    "Giá trị hiện tại": f"{sum_v:,.2f} (TB/dòng: {avg_v:,.2f})",
                    "Công thức DAX / SQL": f"SUM({fact_name}[{col}])",
                    "Ý nghĩa nghiệp vụ": f"Chỉ số quy mô tài chính / sản lượng cốt lõi của `{col}` cần theo dõi theo DimDate và từng phân khúc.",
                }
            )

    # 3. Boolean Rate KPIs (e.g., SLA Breached %, Still Employed %)
    for col in bool_cols[:3]:
        s = df[col].dropna()
        if len(s) == 0:
            continue
        true_cnt = int(s.sum())
        rate_pct = true_cnt / len(s) * 100
        kpis.append(
            {
                "Tên KPI": f"Tỷ lệ `{col}` = True (%)",
                "Nguồn xác định": "Phân tích biến trạng thái nhị phân",
                "Cột sử dụng": col,
                "Giá trị hiện tại": f"{rate_pct:.2f}% ({true_cnt:,}/{len(s):,})",
                "Công thức DAX / SQL": f"DIVIDE(CALCULATE(COUNTROWS({fact_name}), {fact_name}[{col}] = TRUE()), COUNTROWS({fact_name}))",
                "Ý nghĩa nghiệp vụ": f"Đo tỷ trọng sự kiện kích hoạt trạng thái `{col}` để kiểm soát chất lượng / rủi ro vận hành.",
            }
        )

    # 4. Date-based monthly run-rate KPI
    if date_cols:
        dcol = date_cols[0]
        dt = pd.to_datetime(df[dcol], errors="coerce", format="mixed").dropna()
        if len(dt) > 0:
            n_months = max(int(dt.dt.to_period("M").nunique()), 1)
            avg_per_month = len(dt) / n_months
            kpis.append(
                {
                    "Tên KPI": f"Tần suất trung bình theo tháng ({dcol})",
                    "Nguồn xác định": "Phân tích chuỗi thời gian (DimDate)",
                    "Cột sử dụng": dcol,
                    "Giá trị hiện tại": f"{avg_per_month:,.1f} bản ghi/tháng ({n_months} tháng)",
                    "Công thức DAX / SQL": f"DIVIDE(COUNTROWS({fact_name}), DISTINCTCOUNT(DimDate[YearMonth]))",
                    "Ý nghĩa nghiệp vụ": "Đánh giá nhịp độ phát sinh dữ liệu hàng tháng để lập kế hoạch nguồn lực.",
                }
            )

    return kpis


def _propose_deterministic_derived_kpis(
    df: pd.DataFrame,
    fact_name: str,
) -> List[Dict[str, Any]]:
    """Propose high-value Derived / New KPIs with exact DAX & SQL/Python formulas from existing columns."""
    derived: List[Dict[str, Any]] = []
    cols = df.columns.tolist()
    n_rows = max(len(df), 1)
    id_cols = [c for c in cols if is_id_column(df[c], c, len(df))]
    date_cols = [c for c in cols if is_date_like_series(df[c], c)[0]]
    bool_cols = [c for c in cols if pd.api.types.is_bool_dtype(df[c])]
    num_cols = [
        c
        for c in df.select_dtypes(include=[np.number]).columns
        if c not in id_cols and c not in bool_cols and df[c].nunique(dropna=True) > 2
    ]

    rev_col = _find_col_by_hints(num_cols, ("revenue", "sales", "doanh_thu", "gmv", "income", "amount"))
    cost_col = _find_col_by_hints(num_cols, ("cost", "expense", "chi_phi", "spend", "cogs"))
    dur_col = _find_col_by_hints(num_cols, ("resolution", "duration", "hour", "time", "minute", "mins", "days"))
    score_col = _find_col_by_hints(num_cols, ("csat", "score", "rating", "satisfaction", "nps"))
    qty_col = _find_col_by_hints(num_cols, ("qty", "quantity", "units", "so_luong", "count"))
    sla_col = _find_col_by_hints(bool_cols, ("sla", "breach", "overdue", "late", "delay"))

    # 1. Gross Profit & Gross Margin % (if Revenue + Cost exist)
    if rev_col and cost_col and rev_col != cost_col:
        tot_rev = float(df[rev_col].sum())
        tot_cost = float(df[cost_col].sum())
        margin_pct = ((tot_rev - tot_cost) / tot_rev * 100) if tot_rev else 0.0
        derived.append(
            {
                "Tên KPI đề xuất": "Biên lợi nhuận gộp (Gross Margin %)",
                "Nhóm KPI": "Hiệu quả tài chính (Tỷ lệ kết hợp)",
                "Cột dữ liệu sử dụng": f"{rev_col}, {cost_col}",
                "Chuyển hóa dữ liệu cần thiết": "Không cần thêm cột; tính trực tiếp bằng Measure DAX/SQL.",
                "Công thức DAX (Power BI)": f"DIVIDE(SUM({fact_name}[{rev_col}]) - SUM({fact_name}[{cost_col}]), SUM({fact_name}[{rev_col}]))",
                "Công thức SQL / Python": f"(SUM({rev_col}) - SUM({cost_col})) * 100.0 / NULLIF(SUM({rev_col}), 0)",
                "Giá trị ước tính hiện tại": f"{margin_pct:.2f}%",
                "Giá trị phân tích": "Đánh giá khả năng sinh lời thực tế trên từng đồng doanh thu theo sản phẩm/khu vực.",
            }
        )

    # 2. Cost per Unit of Time / Effort (e.g., SupportCost / ResolutionHours)
    if cost_col and dur_col and cost_col != dur_col:
        tot_cost = float(df[cost_col].sum())
        tot_dur = float(df[dur_col].sum())
        ratio = (tot_cost / tot_dur) if tot_dur else 0.0
        derived.append(
            {
                "Tên KPI đề xuất": f"Chi phí trên mỗi đơn vị thời gian ({cost_col} / {dur_col})",
                "Nhóm KPI": "Hiệu suất vận hành (Unit Economics)",
                "Cột dữ liệu sử dụng": f"{cost_col}, {dur_col}",
                "Chuyển hóa dữ liệu cần thiết": "Tính tỷ số cộng gộp (Ratio of Sums) bằng DIVIDE để tránh sai số trung bình cộng.",
                "Công thức DAX (Power BI)": f"DIVIDE(SUM({fact_name}[{cost_col}]), SUM({fact_name}[{dur_col}]))",
                "Công thức SQL / Python": f"SUM({cost_col}) / NULLIF(SUM({dur_col}), 0)",
                "Giá trị ước tính hiện tại": f"{ratio:,.2f}",
                "Giá trị phân tích": "Phát hiện kênh hoặc phân khúc có đơn giá chi phí xử lý cao bất thường để tối ưu nguồn lực.",
            }
        )

    # 3. Revenue / Cost per Record or per Quantity (AOV / Unit Cost)
    primary_money = rev_col or cost_col
    if primary_money:
        if qty_col and qty_col != primary_money:
            tot_m = float(df[primary_money].sum())
            tot_q = float(df[qty_col].sum())
            unit_val = (tot_m / tot_q) if tot_q else 0.0
            derived.append(
                {
                    "Tên KPI đề xuất": f"Đơn giá trung bình ({primary_money} / {qty_col})",
                    "Nhóm KPI": "Đơn giá / Unit Economics",
                    "Cột dữ liệu sử dụng": f"{primary_money}, {qty_col}",
                    "Chuyển hóa dữ liệu cần thiết": "Không cần thêm cột; dùng Measure tỷ số tổng.",
                    "Công thức DAX (Power BI)": f"DIVIDE(SUM({fact_name}[{primary_money}]), SUM({fact_name}[{qty_col}]))",
                    "Công thức SQL / Python": f"SUM({primary_money}) / NULLIF(SUM({qty_col}), 0)",
                    "Giá trị ước tính hiện tại": f"{unit_val:,.2f}",
                    "Giá trị phân tích": "Theo dõi biến động giá trị bình quân trên mỗi đơn vị sản lượng.",
                }
            )
        else:
            avg_per_rec = float(df[primary_money].sum()) / n_rows
            derived.append(
                {
                    "Tên KPI đề xuất": f"{primary_money} bình quân mỗi bản ghi (Avg {primary_money} / Record)",
                    "Nhóm KPI": "Đơn giá / Unit Economics",
                    "Cột dữ liệu sử dụng": primary_money,
                    "Chuyển hóa dữ liệu cần thiết": "Kết hợp tổng giá trị chia cho tổng số bản ghi/giao dịch.",
                    "Công thức DAX (Power BI)": f"DIVIDE(SUM({fact_name}[{primary_money}]), COUNTROWS({fact_name}))",
                    "Công thức SQL / Python": f"SUM({primary_money}) * 1.0 / COUNT(*)",
                    "Giá trị ước tính hiện tại": f"{avg_per_rec:,.2f}",
                    "Giá trị phân tích": "Đo mức chi phí/doanh thu trung bình trên từng giao dịch để so sánh giữa các nhóm phân khúc.",
                }
            )

    # 4. Positive SLA Compliance Rate (transformed from Breach flag)
    if sla_col:
        breach_rate = float(df[sla_col].dropna().mean()) if df[sla_col].notna().any() else 0.0
        compliance_pct = (1.0 - breach_rate) * 100
        derived.append(
            {
                "Tên KPI đề xuất": "Tỷ lệ tuân thủ SLA (SLA Compliance Rate %)",
                "Nhóm KPI": "Chuyển hóa chỉ số chất lượng (Positive KPI)",
                "Cột dữ liệu sử dụng": sla_col,
                "Chuyển hóa dữ liệu cần thiết": f"Đảo chiều logic từ cờ vi phạm `{sla_col}` (FALSE = Đạt SLA) sang tỷ lệ đạt chuẩn tích cực.",
                "Công thức DAX (Power BI)": f"DIVIDE(CALCULATE(COUNTROWS({fact_name}), {fact_name}[{sla_col}] = FALSE()), COUNTROWS({fact_name}))",
                "Công thức SQL / Python": f"AVG(CASE WHEN NOT {sla_col} THEN 1.0 ELSE 0.0 END) * 100",
                "Giá trị ước tính hiện tại": f"{compliance_pct:.2f}%",
                "Giá trị phân tích": "Chỉ số trực quan cho dashboard điều hành (mục tiêu thường >= 90–95%).",
            }
        )

    # 5. Top-2-Box High Satisfaction Rate (transformed from 1-5 rating scale)
    if score_col:
        s = df[score_col].dropna()
        if len(s) > 0 and s.max() <= 5.0 and s.min() >= 0:
            high_pct = float((s >= 4).mean() * 100)
            derived.append(
                {
                    "Tên KPI đề xuất": f"Tỷ lệ đánh giá cao Top-2-Box (`{score_col}` >= 4)",
                    "Nhóm KPI": "Chuyển hóa thang điểm (Threshold Bucketing)",
                    "Cột dữ liệu sử dụng": score_col,
                    "Chuyển hóa dữ liệu cần thiết": f"Tạo cột cờ nhị phân `IsHigh_{score_col} = IF([{score_col}] >= 4, 1, 0)` hoặc tính trực tiếp trong DAX.",
                    "Công thức DAX (Power BI)": f"DIVIDE(CALCULATE(COUNTROWS({fact_name}), {fact_name}[{score_col}] >= 4), COUNTROWS({fact_name}))",
                    "Công thức SQL / Python": f"AVG(CASE WHEN {score_col} >= 4 THEN 1.0 ELSE 0.0 END) * 100",
                    "Giá trị ước tính hiện tại": f"{high_pct:.2f}%",
                    "Giá trị phân tích": "Phản ánh chính xác tỷ lệ khách hàng/nhân sự thực sự hài lòng hơn là chỉ nhìn điểm trung bình.",
                }
            )

    # 6. P90 Tail Latency / Duration KPI (when duration/hours column exists)
    if dur_col:
        s = df[dur_col].dropna()
        if len(s) > 0:
            p90 = float(s.quantile(0.90))
            derived.append(
                {
                    "Tên KPI đề xuất": f"Ngưỡng phân vị 90% của `{dur_col}` (P90 {dur_col})",
                    "Nhóm KPI": "Kiểm soát rủi ro đuôi phân phối (Tail Performance)",
                    "Cột dữ liệu sử dụng": dur_col,
                    "Chuyển hóa dữ liệu cần thiết": f"Có thể tạo thêm cột phân nhóm `SpeedBand` (< Q2: Nhanh, Q2–P90: Trung bình, > P90: Chậm).",
                    "Công thức DAX (Power BI)": f"PERCENTILE.INC({fact_name}[{dur_col}], 0.90)",
                    "Công thức SQL / Python": f"QUANTILE_CONT({dur_col}, 0.90)  -- DuckDB / df['{dur_col}'].quantile(0.90)",
                    "Giá trị ước tính hiện tại": f"{p90:,.2f}",
                    "Giá trị phân tích": "Cho biết 90% trường hợp được xử lý dưới ngưỡng nào — hiệu quả hơn Mean khi có ngoại lai.",
                }
            )

    # 7. Time-Intelligence MoM Growth % using mandatory DimDate
    if date_cols and num_cols:
        primary_num = primary_money or num_cols[0]
        tmp = df[[date_cols[0], primary_num]].copy()
        tmp["_dt"] = pd.to_datetime(tmp[date_cols[0]], errors="coerce", format="mixed")
        tmp = tmp.dropna(subset=["_dt"])
        mom_preview = "Tính tự động trên Power BI sau khi nối DimDate"
        if len(tmp) > 0:
            tmp["_ym"] = tmp["_dt"].dt.strftime("%Y-%m")
            monthly = tmp.groupby("_ym")[primary_num].sum().sort_index()
            if len(monthly) >= 2 and monthly.iloc[-2] != 0:
                mom_val = (monthly.iloc[-1] - monthly.iloc[-2]) / abs(monthly.iloc[-2]) * 100
                mom_preview = f"{mom_val:+.2f}% ({monthly.index[-1]} vs {monthly.index[-2]})"

        derived.append(
            {
                "Tên KPI đề xuất": f"Tăng trưởng theo tháng MoM % của `{primary_num}`",
                "Nhóm KPI": "Time Intelligence (kết hợp DimDate)",
                "Cột dữ liệu sử dụng": f"{date_cols[0]} (nối DimDate[Date]), {primary_num}",
                "Chuyển hóa dữ liệu cần thiết": "Đánh dấu `DimDate` làm Date Table và nối 1 → * tới cột ngày trong bảng Fact.",
                "Công thức DAX (Power BI)": (
                    f"VAR Cur = SUM({fact_name}[{primary_num}]) "
                    f"VAR Prev = CALCULATE(SUM({fact_name}[{primary_num}]), DATEADD(DimDate[Date], -1, MONTH)) "
                    f"RETURN DIVIDE(Cur - Prev, Prev)"
                ),
                "Công thức SQL / Python": f"(cur_month_sum - LAG(cur_month_sum) OVER (ORDER BY YearMonthSort)) / NULLIF(LAG(...), 0)",
                "Giá trị ước tính hiện tại": mom_preview,
                "Giá trị phân tích": "Theo dõi động lực tăng/giảm định kỳ của chỉ số trọng yếu theo thời gian.",
            }
        )

    # 8. Data Quality Attention Rate if Attention_Tag column exists
    if "Attention_Tag" in cols:
        flagged = int((df["Attention_Tag"].astype(str) != "OK").sum())
        flag_pct = flagged / n_rows * 100
        derived.append(
            {
                "Tên KPI đề xuất": "Tỷ lệ dữ liệu cần chú ý (Attention Review Rate %)",
                "Nhóm KPI": "Quản trị chất lượng dữ liệu (Data Governance)",
                "Cột dữ liệu sử dụng": "Attention_Tag",
                "Chuyển hóa dữ liệu cần thiết": "Tự động tạo trong bước Data Cleaning (nối qua bảng `DimDataQuality`).",
                "Công thức DAX (Power BI)": f"DIVIDE(CALCULATE(COUNTROWS({fact_name}), DimDataQuality[Attention_Tag] <> \"OK\"), COUNTROWS({fact_name}))",
                "Công thức SQL / Python": "AVG(CASE WHEN Attention_Tag <> 'OK' THEN 1.0 ELSE 0.0 END) * 100",
                "Giá trị ước tính hiện tại": f"{flag_pct:.2f}% ({flagged:,}/{n_rows:,} dòng)",
                "Giá trị phân tích": "Giám sát tỷ lệ ngoại lai tiền tệ/KPI và lỗi nhập liệu qua từng đợt nạp dữ liệu buổi sáng.",
            }
        )

    return derived


def _invoke_pro_llm_with_fallback(prompt: str) -> Optional[str]:
    """Call Gemini Pro with automatic fallback across configured candidate models."""
    if not has_valid_api_key():
        return None
    for model_name in get_candidate_models(role="pro"):
        try:
            llm = get_llm_by_name(model_name=model_name, temperature=0.15, max_retries=1)
            resp = llm.invoke(prompt)
            return str(resp.content).strip()
        except Exception as exc:
            if is_transient_or_unavailable_error(exc):
                continue
            return None
    return None


def extract_and_recommend_kpis(
    df: pd.DataFrame,
    dataset_name: str = "dataset",
    data_dictionary: Optional[List[Dict[str, str]]] = None,
    domain: str = "",
    use_llm: bool = True,
) -> Dict[str, Any]:
    """Discover Core KPIs (RAG-first + factual computation) and recommend Derived New KPIs with formulas."""
    fact_name = _pascal_fact_name(dataset_name)

    # 1. Query RAG Knowledge Base first for domain/company KPI definitions
    kb = get_knowledge_base()
    query_str = f"KPI công thức chỉ số phân tích {dataset_name} " + " ".join(df.columns.tolist()[:12])
    rag_hits = kb.search(query=query_str, k=4, domain=domain, include_global=True)
    rag_snippets = [
        {
            "source": doc.metadata.get("source", "unknown"),
            "domain": doc.metadata.get("domain", "global"),
            "score": round(float(score), 3),
            "excerpt": doc.page_content[:500],
        }
        for doc, score in rag_hits
    ]

    # 2. Compute factual baseline Core KPIs & Derived KPIs directly from DataFrame
    core_kpis = _compute_deterministic_core_kpis(df, fact_name=fact_name)
    derived_kpis = _propose_deterministic_derived_kpis(df, fact_name=fact_name)

    # 3. Enrich with Gemini Pro grounded in RAG snippets + exact column names (never inventing columns)
    llm_enriched = False
    if use_llm and has_valid_api_key():
        schema_summary = [
            {
                "column": c,
                "dtype": str(df[c].dtype),
                "nunique": int(df[c].nunique(dropna=True)),
            }
            for c in df.columns
        ]
        prompt = (
            "Bạn là Senior BI Architect & Data Analyst. Hãy dựa trên:\n"
            "1) Kho tri thức RAG của doanh nghiệp (ưu tiên dùng KPI đã định nghĩa trong RAG nếu khớp với dữ liệu).\n"
            "2) Danh sách cột thực tế và các KPI nền đã tính sẵn bên dưới.\n\n"
            "Nhiệm vụ:\n"
            "- `core_kpi_refinements`: giữ nguyên GIÁ TRỊ THỰC của các KPI cốt lõi hiện có, chỉ tinh chỉnh tên/ý nghĩa nghiệp vụ tiếng Việt sát hơn và ghi `Nguồn xác định` = 'RAG Knowledge Base (<tên file>)' nếu khớp tài liệu RAG.\n"
            "- `additional_derived_kpis`: đề xuất thêm **2 đến 4 KPI tạo mới cực kỳ giá trị** chưa có trong danh sách `derived_kpis` hiện tại. "
            "BẮT BUỘC chỉ sử dụng các TÊN CỘT THỰC TẾ trong `schema_summary` (hoặc `DimDate[Date]`), ghi rõ bước chuyển hóa dữ liệu (nếu cần tách/nhóm/flag cột) và viết công thức DAX + SQL/Python chính xác.\n\n"
            f"Dataset: {dataset_name} | Fact table: {fact_name}\n"
            f"Schema thực tế: {json.dumps(schema_summary, ensure_ascii=False)}\n"
            f"Tài liệu RAG truy xuất được: {json.dumps(rag_snippets, ensure_ascii=False)}\n"
            f"Core KPIs nền: {json.dumps(core_kpis, ensure_ascii=False)}\n"
            f"Derived KPIs đã có sẵn: {json.dumps(derived_kpis, ensure_ascii=False)}\n\n"
            "CHỈ trả về một JSON object hợp lệ theo schema:\n"
            "{\n"
            '  "core_kpis": [{"Tên KPI": "...", "Nguồn xác định": "...", "Cột sử dụng": "...", "Giá trị hiện tại": "...", "Công thức DAX / SQL": "...", "Ý nghĩa nghiệp vụ": "..."}],\n'
            '  "additional_derived_kpis": [{"Tên KPI đề xuất": "...", "Nhóm KPI": "...", "Cột dữ liệu sử dụng": "...", "Chuyển hóa dữ liệu cần thiết": "...", "Công thức DAX (Power BI)": "...", "Công thức SQL / Python": "...", "Giá trị ước tính hiện tại": "Tính trên Power BI / SQL", "Giá trị phân tích": "..."}]\n'
            "}"
        )
        raw_resp = _invoke_pro_llm_with_fallback(prompt)
        if raw_resp:
            try:
                start = raw_resp.find("{")
                end = raw_resp.rfind("}")
                if start != -1 and end != -1:
                    parsed = json.loads(raw_resp[start : end + 1])
                    if isinstance(parsed.get("core_kpis"), list) and len(parsed["core_kpis"]) >= len(core_kpis) - 1:
                        core_kpis = parsed["core_kpis"]
                        llm_enriched = True
                    extras = parsed.get("additional_derived_kpis", [])
                    if isinstance(extras, list) and extras:
                        existing_names = {d["Tên KPI đề xuất"].lower() for d in derived_kpis}
                        for item in extras:
                            if isinstance(item, dict) and item.get("Tên KPI đề xuất"):
                                if item["Tên KPI đề xuất"].lower() not in existing_names:
                                    derived_kpis.append(item)
                                    existing_names.add(item["Tên KPI đề xuất"].lower())
                        llm_enriched = True
            except Exception:
                pass

    return {
        "dataset_name": dataset_name,
        "fact_table": fact_name,
        "domain_filter": domain or "global",
        "rag_sources_consulted": [s["source"] for s in rag_snippets],
        "llm_enriched": llm_enriched,
        "core_kpis": core_kpis,
        "recommended_derived_kpis": derived_kpis,
    }
