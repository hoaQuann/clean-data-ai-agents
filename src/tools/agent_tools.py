"""LangChain @tool definitions for every specific task of the AI Data Analyst Agent."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd
from langchain_core.tools import BaseTool, tool

from src.analytics.cleaner import (
    clean_dataframe,
    deduplicate_exact_structure,
    diagnose_and_propose_cleaning_plan,
)
from src.analytics.eda_charts import generate_eda_charts
from src.analytics.kpi_engine import extract_and_recommend_kpis
from src.analytics.profiler import (
    build_data_dictionary,
    build_feature_groups,
    load_csv_robust,
    profile_dataframe,
)
from src.analytics.python_sandbox import run_python_analysis
from src.analytics.report_exporter import export_full_report
from src.analytics.sql_engine import SQLAnalyticsEngine
from src.analytics.star_schema import build_star_schema
from src.config import settings
from src.connectors.sources import (
    list_sql_tables,
    load_from_google_sheets,
    load_from_postgres,
    load_from_sqlserver,
    normalize_postgres_url,
    normalize_sqlserver_url,
    save_connector_snapshot,
)
from src.memory.store import get_memory_manager
from src.rag.knowledge_base import get_knowledge_base


@dataclass
class AnalysisWorkspaceContext:
    """Mutable session workspace shared by all LangChain tools for a dataset."""

    dataset_name: str = ""
    raw_csv_path: str = ""
    output_dir: Path = field(default_factory=lambda: settings.output_path / "interactive_session")
    raw_df: Optional[pd.DataFrame] = None
    cleaned_df: Optional[pd.DataFrame] = None
    sql_engine: SQLAnalyticsEngine = field(default_factory=SQLAnalyticsEngine)
    profile_raw: Dict[str, Any] = field(default_factory=dict)
    profile_clean: Dict[str, Any] = field(default_factory=dict)
    cleaning_report: Dict[str, Any] = field(default_factory=dict)
    data_dictionary: List[Dict[str, str]] = field(default_factory=list)
    feature_groups: List[Dict[str, Any]] = field(default_factory=list)
    star_schema: Dict[str, Any] = field(default_factory=dict)
    kpi_report: Dict[str, Any] = field(default_factory=dict)
    charts: List[Dict[str, Any]] = field(default_factory=list)
    exported_report: Dict[str, Any] = field(default_factory=dict)
    latest_turn_charts: List[str] = field(default_factory=list)

    def load_dataset(self, csv_path: str | Path, output_dir: str | Path | None = None) -> pd.DataFrame:
        path = Path(csv_path).resolve()
        df = load_csv_robust(path)
        self.raw_csv_path = str(path)
        self.dataset_name = path.stem
        self.raw_df = df
        self.cleaned_df = None
        if output_dir is not None:
            self.output_dir = Path(output_dir).resolve()
        else:
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            self.output_dir = (settings.output_path / f"{self.dataset_name}_{ts}").resolve()
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.sql_engine = SQLAnalyticsEngine()
        self.sql_engine.register_dataframe("raw_data", df, source_label=str(path))
        return df

    def load_external_dataframe(
        self,
        df: pd.DataFrame,
        dataset_name: str,
        source_type: str,
    ) -> Path:
        snapshot_csv = save_connector_snapshot(df, dataset_name=dataset_name, source_type=source_type)
        self.load_dataset(snapshot_csv)
        self.dataset_name = dataset_name
        return snapshot_csv

    @property
    def active_df(self) -> pd.DataFrame:
        if self.cleaned_df is not None:
            return self.cleaned_df
        if self.raw_df is not None:
            return self.raw_df
        raise ValueError("Chưa có file CSV nào được nạp. Hãy cung cấp đường dẫn CSV trước.")


def build_agent_tools(ctx: AnalysisWorkspaceContext) -> List[BaseTool]:
    """Build the full suite of LangChain tools bound to `ctx`."""

    @tool
    def search_knowledge_base(
        query: str,
        top_k: int = 4,
        domain: str = "",
        applies_to: str = "",
        include_global: bool = True,
    ) -> str:
        """[RAG Knowledge Base] Tra cứu kho tri thức chuẩn hóa (.md, .txt, .docx, .pdf) về kiểu dữ liệu Power BI,
        bảng DimDate 8 cột, Star Schema, quy tắc Data Cleaning, EDA, SQL và quy ước riêng từng phòng ban.
        Hỗ trợ lọc cứng theo metadata YAML frontmatter / thư mục con:
        - `domain`: tên phòng ban (vd: 'hr', 'sales', 'finance', 'operations', 'marketing', 'global'). Bỏ trống để tìm toàn bộ.
        - `applies_to`: nhóm tác vụ (vd: 'cleaning', 'data_dictionary', 'star_schema', 'eda', 'sql', 'connectors', 'reporting').
        - `include_global`: mặc định True để kết hợp quy chuẩn chung (`global`) cùng quy ước riêng của phòng ban.
        LUÔN gọi công cụ này trước khi đề xuất Clean, tạo Data Dictionary, Star Schema hoặc tính KPI nghiệp vụ.
        """
        kb = get_knowledge_base()
        results = kb.search(
            query=query,
            k=max(1, min(top_k, 8)),
            domain=domain,
            applies_to=applies_to,
            include_global=include_global,
        )
        available_domains = ", ".join(kb.list_domains())
        if not results:
            return (
                f"Không tìm thấy tài liệu phù hợp trong Knowledge Base "
                f"(filter: domain='{domain}', applies_to='{applies_to}'). "
                f"Các domain hiện có: {available_domains}."
            )
        blocks = [f"Các domain khả dụng trong kho tri thức: `{available_domains}`"]
        for idx, (doc, score) in enumerate(results, start=1):
            m = doc.metadata or {}
            src = m.get("source", "unknown")
            dom = m.get("domain", "global")
            app_to = ", ".join(m.get("applies_to", ["all"]))
            blocks.append(
                f"[{idx}] Nguồn: `{src}` | Domain: `{dom}` | Applies to: `{app_to}` (score={score:.3f})\n"
                f"{doc.page_content}"
            )
        return "\n\n---\n\n".join(blocks)

    @tool
    def recall_user_memory(query: str = "", dataset_scope: str = "") -> str:
        """[Long-Term Memory] Truy xuất các quy ước nghiệp vụ, sở thích và kiến thức người dùng đã lưu từ các phiên trước."""
        mm = get_memory_manager()
        scope = dataset_scope.strip() or (ctx.dataset_name or None)
        records = mm.recall_memories(query=query, dataset_scope=scope, limit=10)
        if not records:
            return "Chưa có ký ức dài hạn nào phù hợp."
        lines = [
            f"- (#{r['id']} | {r['category']} | scope={r['dataset_scope']} | {r['created_at']}): {r['content']}"
            for r in records
        ]
        return "\n".join(lines)

    @tool
    def save_user_memory(content: str, category: str = "convention", dataset_scope: str = "global") -> str:
        """[Long-Term Memory] Lưu một quy ước nghiệp vụ, định nghĩa cột hoặc sở thích phân tích của người dùng vào bộ nhớ dài hạn."""
        mm = get_memory_manager()
        mem_id = mm.save_memory(content=content, category=category, dataset_scope=dataset_scope)
        return f"Đã lưu vào bộ nhớ dài hạn (id={mem_id}, category={category}, scope={dataset_scope})."

    @tool
    def list_external_db_tables(db_type: str, connection_url: str = "", schema: str = "") -> str:
        """[External DB Discovery] Liệt kê danh sách bảng/view hiện có trong PostgreSQL (`db_type='postgres'`)
        hoặc Microsoft SQL Server (`db_type='sqlserver'`). Nếu bỏ trống `connection_url` sẽ lấy từ file `.env`.
        """
        kind = db_type.strip().lower()
        if kind in ("postgres", "postgresql", "pg"):
            url = normalize_postgres_url(connection_url)
        elif kind in ("sqlserver", "mssql", "sql_server"):
            url = normalize_sqlserver_url(connection_url)
        else:
            return "Lỗi: `db_type` chỉ hỗ trợ 'postgres' hoặc 'sqlserver'."
        try:
            tables = list_sql_tables(url, schema=schema.strip() or None)
            if not tables:
                return f"Không tìm thấy bảng nào trong {kind} (schema='{schema or 'default'}')."
            return f"Danh sách bảng/view trong {kind} ({len(tables)} bảng):\n- " + "\n- ".join(tables[:100])
        except Exception as exc:
            return f"Lỗi kết nối {kind}: {exc}"

    @tool
    def load_postgres_data(table_or_query: str, connection_url: str = "", dataset_name: str = "postgres_data") -> str:
        """[Connector - PostgreSQL] Kéo dữ liệu từ PostgreSQL (theo tên bảng hoặc câu lệnh SELECT chỉ đọc),
        lưu snapshot và nạp vào phiên làm việc để thực hiện Cleaning, EDA, Star Schema và xuất báo cáo.
        """
        try:
            df = load_from_postgres(table_or_query=table_or_query, connection_url=connection_url)
            snap = ctx.load_external_dataframe(df, dataset_name=dataset_name, source_type="postgres")
            return (
                f"Đã nạp thành công từ PostgreSQL vào dataset `{ctx.dataset_name}`: "
                f"{df.shape[0]:,} dòng × {df.shape[1]} cột. Snapshot CSV: `{snap}`.\n"
                f"Các cột: {', '.join(df.columns.tolist())}"
            )
        except Exception as exc:
            return f"Lỗi nạp dữ liệu PostgreSQL: {exc}"

    @tool
    def load_sqlserver_data(table_or_query: str, connection_url: str = "", dataset_name: str = "sqlserver_data") -> str:
        """[Connector - SQL Server] Kéo dữ liệu từ Microsoft SQL Server (theo tên bảng như `dbo.Orders` hoặc câu lệnh SELECT chỉ đọc),
        lưu snapshot và nạp vào phiên làm việc để thực hiện Cleaning, EDA, Star Schema và xuất báo cáo.
        """
        try:
            df = load_from_sqlserver(table_or_query=table_or_query, connection_url=connection_url)
            snap = ctx.load_external_dataframe(df, dataset_name=dataset_name, source_type="sqlserver")
            return (
                f"Đã nạp thành công từ SQL Server vào dataset `{ctx.dataset_name}`: "
                f"{df.shape[0]:,} dòng × {df.shape[1]} cột. Snapshot CSV: `{snap}`.\n"
                f"Các cột: {', '.join(df.columns.tolist())}"
            )
        except Exception as exc:
            return f"Lỗi nạp dữ liệu SQL Server: {exc}"

    @tool
    def load_google_sheet_data(
        sheet_url_or_id: str,
        worksheet_name: str = "",
        dataset_name: str = "google_sheet_data",
    ) -> str:
        """[Connector - Google Sheets] Tải dữ liệu từ Google Sheets (hỗ trợ link công khai 'Anyone with the link'
        hoặc trang tính nội bộ khi cấu hình GOOGLE_SERVICE_ACCOUNT_FILE trong .env) và nạp vào phiên làm việc.
        """
        try:
            df = load_from_google_sheets(sheet_url_or_id=sheet_url_or_id, worksheet_name=worksheet_name)
            snap = ctx.load_external_dataframe(df, dataset_name=dataset_name, source_type="gsheet")
            return (
                f"Đã nạp thành công từ Google Sheets vào dataset `{ctx.dataset_name}`: "
                f"{df.shape[0]:,} dòng × {df.shape[1]} cột. Snapshot CSV: `{snap}`.\n"
                f"Các cột: {', '.join(df.columns.tolist())}"
            )
        except Exception as exc:
            return f"Lỗi nạp dữ liệu Google Sheets: {exc}"

    @tool
    def profile_dataset(csv_path: str = "") -> str:
        """[Profiling — Post-Deduplication] Nạp file CSV (nếu truyền csv_path), tự động loại bỏ trước các cột trùng lặp 100%
        và các dòng trùng lặp hoàn toàn, sau đó quét toàn diện .info(), .describe(), .describe('O'), null, cột ngày,
        khóa chính và ngoại lai (IQR & Z-score) TRÊN BẢNG ĐÃ SAU KHỬ TRÙNG LẶP.
        """
        if csv_path.strip():
            ctx.load_dataset(csv_path.strip())
        df = ctx.active_df
        auto_dedup = ctx.cleaned_df is None
        profile = profile_dataframe(df, dataset_name=ctx.dataset_name, auto_deduplicate=auto_dedup)
        if ctx.cleaned_df is None:
            ctx.profile_raw = profile
            dedup_df, _ = deduplicate_exact_structure(df)
            ctx.sql_engine.register_dataframe("dedup_data", dedup_df, source_label="auto_deduplicated")
        else:
            ctx.profile_clean = profile
        return json.dumps(profile, ensure_ascii=False, indent=2, default=str)

    @tool
    def propose_cleaning_plan() -> str:
        """[Cleaning Diagnosis — Auto Pre-Dedup + Human-in-the-Loop] Trước khi lập đề xuất, TỰ ĐỘNG xóa hoàn toàn
        các cột trùng lặp 100% và các dòng trùng lặp hoàn toàn, sau đó chẩn đoán nguyên nhân nghiệp vụ của các vấn đề còn lại:
        - Ngoại lai bản chất nghiệp vụ (lương Giám đốc, doanh thu/chi phí VIP, KPI) -> đề xuất gắn nhãn `Attention_Tag`.
        - Lỗi nhập liệu phi logic (tuổi > 100, tuổi/thời lượng/số lượng bị âm) -> đề xuất `abs_value` hoặc thay bằng Q2 Median / Mean / lược bỏ dòng.
        - Giá trị null (lược bỏ dòng khi ít, hoặc điền `mean()`, `Q2 median()`, `mode()`, `'Unknown'`).
        LUÔN gọi công cụ này TRƯỚC `clean_dataset` trong hội thoại để trình bày bảng đề xuất và hỏi ý kiến Data Analyst.
        """
        if ctx.raw_df is None:
            return "Lỗi: Chưa nạp dữ liệu. Hãy nạp CSV hoặc DB/Google Sheets trước."
        proposal = diagnose_and_propose_cleaning_plan(ctx.raw_df, dataset_name=ctx.dataset_name)
        return json.dumps(proposal, ensure_ascii=False, indent=2, default=str)

    @tool
    def clean_dataset(cleaning_plan_json: str = "", cap_outliers: bool = False) -> str:
        """[Data Cleaning] Thực thi làm sạch dữ liệu theo phương án Data Analyst đã xác nhận (hoặc phương án đề xuất chuẩn nghiệp vụ).
        Tham số `cleaning_plan_json` (tùy chọn): chuỗi JSON ánh xạ tên cột sang hành động cụ thể, ví dụ:
        `{"Age": {"negative": "abs_value", "impossible": "replace_impossible_median"}, "Salary": {"outlier": "tag_attention", "null": "impute_median"}, "Department": {"null": "impute_mode"}}`.
        Các mã hành động hỗ trợ: `drop_rows`, `impute_mean`, `impute_median`, `impute_mode`, `impute_unknown`, `abs_value`,
        `replace_impossible_median`, `replace_impossible_mean`, `tag_attention`, `cap_iqr`, `keep`.
        Tự động tạo cột `Attention_Tag` đánh nhãn các dòng tiền/KPI hoặc lỗi đã sửa cần Analyst chú ý, và đăng ký `cleaned_data` vào DuckDB.
        """
        if ctx.raw_df is None:
            return "Lỗi: Chưa nạp file CSV. Hãy gọi `profile_dataset` với đường dẫn CSV trước."
        parsed_plan = None
        if cleaning_plan_json.strip():
            try:
                parsed_plan = json.loads(cleaning_plan_json)
            except Exception as exc:
                return f"Lỗi định dạng JSON trong `cleaning_plan_json`: {exc}"

        cleaned_csv = ctx.output_dir / "cleaned_data.csv"
        cleaned_df, report = clean_dataframe(
            ctx.raw_df,
            cap_outliers=cap_outliers,
            cleaning_plan=parsed_plan,
            output_csv_path=cleaned_csv,
        )
        ctx.cleaned_df = cleaned_df
        ctx.cleaning_report = report
        ctx.profile_clean = profile_dataframe(cleaned_df, dataset_name=ctx.dataset_name)
        ctx.sql_engine.register_dataframe("cleaned_data", cleaned_df, source_label=str(cleaned_csv))
        return json.dumps(report, ensure_ascii=False, indent=2, default=str)

    @tool
    def generate_data_dictionary(use_pro_llm: bool = True) -> str:
        """[Data Dictionary - Power BI] Tạo bảng Data Dictionary gồm 4 cột chuẩn:
        Tên cột - Column Name | Kiểu dữ liệu (Power BI) - Data Type | Mô tả - Description | Ghi chú / Quy ước - Encoding / Notes.
        """
        df = ctx.active_df
        dd = build_data_dictionary(df, dataset_name=ctx.dataset_name, use_llm=use_pro_llm)
        ctx.data_dictionary = dd
        return json.dumps(dd, ensure_ascii=False, indent=2)

    @tool
    def classify_feature_groups(use_pro_llm: bool = True) -> str:
        """[Feature Grouping] Phân nhóm các cột thành từng nhóm ngữ nghĩa rõ ràng (Định danh, Phân khúc, Biến định lượng, Rủi ro...)
        sau khi quét .info()/.describe()/.describe('O') để làm cấu trúc cho EDA.
        """
        df = ctx.active_df
        if not ctx.data_dictionary:
            ctx.data_dictionary = build_data_dictionary(df, dataset_name=ctx.dataset_name, use_llm=use_pro_llm)
        groups = build_feature_groups(
            df,
            data_dictionary=ctx.data_dictionary,
            dataset_name=ctx.dataset_name,
            use_llm=use_pro_llm,
        )
        ctx.feature_groups = groups
        return json.dumps(groups, ensure_ascii=False, indent=2)

    @tool
    def build_star_schema_model(use_pro_llm: bool = True) -> str:
        """[Power BI Star Schema] Thiết kế & xuất mô hình Dim-Fact gồm:
        - Bảng DimDate BẮT BUỘC (Date, Year, Quarter, MonthNo, MonthName, YearMonth, YearMonthSort, DayofWeek 3 ký tự)
        - Các bảng Dimension (Dim...) với Surrogate Key kiểu Whole Number
        - Bảng Fact chính (Fact...)
        - Bảng cấu trúc Model Relationship 7 cột (Dimension, One-side key, Fact, Many-side key, Cardinality, Status / direction, Setup notes).
        Đồng thời đăng ký tất cả bảng Dim/Fact vào DuckDB để truy vấn SQL kiểm chứng.
        """
        df = ctx.active_df
        dim_fact_dir = ctx.output_dir / "dim_fact"
        schema = build_star_schema(
            df=df,
            dataset_name=ctx.dataset_name,
            output_dir=dim_fact_dir,
            use_llm=use_pro_llm,
        )
        ctx.star_schema = schema
        loaded = ctx.sql_engine.register_star_schema_dir(dim_fact_dir)
        schema["registered_sql_tables"] = loaded
        return json.dumps(schema, ensure_ascii=False, indent=2)

    @tool
    def discover_and_recommend_kpis(domain: str = "", use_pro_llm: bool = True) -> str:
        """[KPI Discovery & Engineering — RAG + AI] Trích xuất các KPIs cốt lõi quan trọng nhất từ dữ liệu đang mở
        (ưu tiên tra cứu kho tri thức RAG theo `domain` trước, nếu chưa có sẽ nhờ LLM xác định theo nghiệp vụ)
        VÀ đề xuất thêm các KPIs tạo mới (Derived KPIs) kèm công thức DAX (Power BI), SQL/Python và bước chuyển hóa dữ liệu.
        """
        df = ctx.active_df
        kpi_res = extract_and_recommend_kpis(
            df=df,
            dataset_name=ctx.dataset_name,
            data_dictionary=ctx.data_dictionary or None,
            domain=domain,
            use_llm=use_pro_llm,
        )
        ctx.kpi_report = kpi_res
        return json.dumps(kpi_res, ensure_ascii=False, indent=2, default=str)

    @tool
    def generate_standard_eda_charts() -> str:
        """[EDA Visualizations - Python] Tự động vẽ bằng Python (matplotlib/seaborn) bộ 5 biểu đồ EDA chuẩn:
        1. Correlation Heatmap (tương quan)
        2. Bar Chart (phân bổ chỉ số qua feature phân loại)
        3. Line Chart (xu hướng & biến động theo thời gian)
        4. Boxplot (phân phối & ngoại lai outliers)
        5. Combo Bar + Line Chart (tương quan 2 chỉ số trên cùng 1 feature).
        """
        df = ctx.active_df
        charts_dir = ctx.output_dir / "charts"
        charts = generate_eda_charts(df=df, output_dir=charts_dir, dataset_name=ctx.dataset_name)
        ctx.charts = charts
        ctx.latest_turn_charts.extend(c["file_path"] for c in charts)
        return json.dumps(charts, ensure_ascii=False, indent=2)

    @tool
    def run_sql_query(sql_query: str) -> str:
        """[SQL - DuckDB] Chạy câu lệnh SQL (SELECT / WITH) trực tiếp trên các bảng đã đăng ký (`raw_data`, `cleaned_data`,
        `DimDate`, các bảng `Dim*` và `Fact*`). Dùng để tổng hợp KPI, kiểm tra chất lượng, đối chiếu JOIN Star Schema.
        """
        tables = ctx.sql_engine.list_tables()
        if not tables:
            return "Chưa có bảng nào được đăng ký trong DuckDB. Hãy nạp CSV trước."
        try:
            res = ctx.sql_engine.execute_query(sql_query)
            return (
                f"Bảng khả dụng: {', '.join(tables.keys())}\n"
                f"Số dòng trả về: {res['row_count']}"
                + (" (hiển thị 100 dòng đầu)" if res["truncated"] else "")
                + f"\n\n{res['markdown']}"
            )
        except Exception as exc:
            return f"Lỗi SQL: {exc}\nCác bảng hiện có: {', '.join(tables.keys())}"

    @tool
    def run_python_analysis_tool(python_code: str) -> str:
        """[Python Sandbox] Chạy code Python với biến `df` (DataFrame đang mở), `pd`, `np`, `plt`, `sns`, `OUTPUT_DIR`.
        Dùng khi cần tính thống kê chuyên sâu hoặc vẽ biểu đồ tùy chỉnh theo yêu cầu riêng.
        Mọi biểu đồ matplotlib tạo ra sẽ tự động lưu thành file PNG.
        """
        df = ctx.active_df
        charts_dir = ctx.output_dir / "charts"
        res = run_python_analysis(code=python_code, df=df, chart_output_dir=charts_dir)
        ctx.latest_turn_charts.extend(res.get("generated_charts", []))
        return json.dumps(res, ensure_ascii=False, indent=2)

    @tool
    def export_complete_report(use_pro_llm_insights: bool = True) -> str:
        """[Report Exporter] Xuất báo cáo hoàn chỉnh đa định dạng gồm:
        - `report.docx` (Microsoft Word trình bày chuyên nghiệp, nhúng sẵn biểu đồ EDA + bảng chuẩn Power BI)
        - `report.html` (HTML tự chứa nhúng sẵn biểu đồ PNG base64)
        - `report.md` (Markdown kèm insights + hình ảnh biểu đồ EDA)
        - `powerbi_data_model_docs.xlsx` (Excel trình bày Data Dictionary, Model Relationship, Feature Groups, DimDate, Cleaning Log, EDA Describe).
        Tự động bổ sung các bước còn thiếu (Clean, Data Dictionary, Feature Groups, Star Schema, EDA Charts) trước khi xuất.
        """
        if ctx.raw_df is None:
            return "Lỗi: Chưa nạp file CSV. Hãy gọi `profile_dataset` trước."
        if not ctx.profile_raw:
            ctx.profile_raw = profile_dataframe(ctx.raw_df, dataset_name=ctx.dataset_name)
        if ctx.cleaned_df is None:
            cleaned_df, clean_rep = clean_dataframe(
                ctx.raw_df,
                output_csv_path=ctx.output_dir / "cleaned_data.csv",
            )
            ctx.cleaned_df = cleaned_df
            ctx.cleaning_report = clean_rep
            ctx.profile_clean = profile_dataframe(cleaned_df, dataset_name=ctx.dataset_name)
            ctx.sql_engine.register_dataframe("cleaned_data", cleaned_df)
        if not ctx.data_dictionary:
            ctx.data_dictionary = build_data_dictionary(
                ctx.cleaned_df, dataset_name=ctx.dataset_name, use_llm=use_pro_llm_insights
            )
        if not ctx.feature_groups:
            ctx.feature_groups = build_feature_groups(
                ctx.cleaned_df, ctx.data_dictionary, dataset_name=ctx.dataset_name, use_llm=use_pro_llm_insights
            )
        if not ctx.star_schema:
            ctx.star_schema = build_star_schema(
                ctx.cleaned_df,
                dataset_name=ctx.dataset_name,
                output_dir=ctx.output_dir / "dim_fact",
                use_llm=use_pro_llm_insights,
            )
            ctx.sql_engine.register_star_schema_dir(ctx.output_dir / "dim_fact")
        if not ctx.charts:
            ctx.charts = generate_eda_charts(
                ctx.cleaned_df, output_dir=ctx.output_dir / "charts", dataset_name=ctx.dataset_name
            )
            ctx.latest_turn_charts.extend(c["file_path"] for c in ctx.charts)
        if not ctx.kpi_report:
            ctx.kpi_report = extract_and_recommend_kpis(
                df=ctx.cleaned_df,
                dataset_name=ctx.dataset_name,
                data_dictionary=ctx.data_dictionary or None,
                use_llm=use_pro_llm_insights,
            )

        exported = export_full_report(
            output_dir=ctx.output_dir,
            dataset_name=ctx.dataset_name,
            profile_raw=ctx.profile_raw,
            profile_clean=ctx.profile_clean,
            cleaning_report=ctx.cleaning_report,
            data_dictionary=ctx.data_dictionary,
            feature_groups=ctx.feature_groups,
            star_schema=ctx.star_schema,
            charts=ctx.charts,
            use_llm_insights=use_pro_llm_insights,
            kpi_report=ctx.kpi_report,
        )
        ctx.exported_report = exported
        return json.dumps(exported, ensure_ascii=False, indent=2)

    return [
        search_knowledge_base,
        recall_user_memory,
        save_user_memory,
        list_external_db_tables,
        load_postgres_data,
        load_sqlserver_data,
        load_google_sheet_data,
        profile_dataset,
        propose_cleaning_plan,
        clean_dataset,
        generate_data_dictionary,
        classify_feature_groups,
        build_star_schema_model,
        discover_and_recommend_kpis,
        generate_standard_eda_charts,
        run_sql_query,
        run_python_analysis_tool,
        export_complete_report,
    ]
