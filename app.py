"""Streamlit Web App for AI Data Analyst & Power BI Modeling Agent."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pandas as pd
import streamlit as st

from evals.golden_eval_suite import run_golden_eval_suite
from src.agent.orchestrator import DataAnalystAgent, run_full_automated_pipeline
from src.analytics.cleaner import diagnose_and_propose_cleaning_plan
from src.analytics.profiler import load_csv_robust
from src.config import PROJECT_ROOT, settings
from src.core.llm_router import load_models_config
from src.core.observability import compute_observability_summary, read_recent_traces
from src.protocols.a2a_server import build_agent_card
from src.protocols.mcp_server import DataAnalystMCPServer
from src.connectors.sources import (
    list_sql_tables,
    load_from_google_sheets,
    load_from_postgres,
    load_from_sqlserver,
    normalize_postgres_url,
    normalize_sqlserver_url,
    save_connector_snapshot,
)
from src.llm.factory import has_valid_api_key
from src.memory.store import get_memory_manager
from src.rag.knowledge_base import get_knowledge_base
from src.scheduler.morning_runner import (
    get_pending_inbox_csvs,
    read_morning_run_logs,
    run_morning_batch,
)

st.set_page_config(
    page_title="AI Data Analyst & Power BI Agent",
    page_icon="📊",
    layout="wide",
)

mm = get_memory_manager()
kb = get_knowledge_base()


def _zip_directory(folder: Path) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(folder.glob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.name)
    return buf.getvalue()


def _save_uploaded_csv(uploaded_file) -> Path:
    upload_dir = settings.output_path / "_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / uploaded_file.name
    target.write_bytes(uploaded_file.getvalue())
    return target


# ------------------------------------------------------------------
# Session State Initialization
# ------------------------------------------------------------------
if "session_id" not in st.session_state:
    existing = mm.list_sessions(limit=1)
    st.session_state.session_id = existing[0]["session_id"] if existing else mm.create_session("Phiên phân tích mới")

if "active_csv_path" not in st.session_state:
    sample_csv = PROJECT_ROOT / "sample_data" / "support_tickets_sample.csv"
    st.session_state.active_csv_path = str(sample_csv) if sample_csv.exists() else ""

if "pipeline_result" not in st.session_state:
    st.session_state.pipeline_result = None

if "agent_cache" not in st.session_state:
    st.session_state.agent_cache = {}

if "selected_chat_model" not in st.session_state:
    st.session_state.selected_chat_model = settings.gemini_fast_model


def _get_agent(session_id: str, csv_path: str, model_name: str = "") -> DataAnalystAgent:
    cached: DataAnalystAgent | None = st.session_state.agent_cache.get(session_id)
    if cached is None:
        cached = DataAnalystAgent(
            session_id=session_id,
            csv_path=csv_path or None,
            model_name=model_name or settings.gemini_fast_model,
        )
        st.session_state.agent_cache[session_id] = cached
    else:
        if model_name:
            cached.set_model(model_name)
        if csv_path and cached.ctx.raw_csv_path != str(Path(csv_path).resolve()):
            cached.attach_csv(csv_path)
    return cached


# ------------------------------------------------------------------
# Sidebar: Model Status, Dataset Upload, Chat History Manager
# ------------------------------------------------------------------
with st.sidebar:
    st.title("📊 AI Data Analyst Agent")
    st.caption("LangChain + LangGraph + Google Gemini + DuckDB + RAG")

    if has_valid_api_key():
        model_choices = list(
            dict.fromkeys(
                [
                    settings.gemini_fast_model,
                    settings.gemini_pro_model,
                    *settings.fallback_model_list,
                ]
            )
        )
        chosen_model = st.selectbox(
            "Model Chat chính (tự fallback khi gặp 503)",
            options=model_choices,
            index=model_choices.index(st.session_state.selected_chat_model)
            if st.session_state.selected_chat_model in model_choices
            else 0,
        )
        st.session_state.selected_chat_model = chosen_model
        st.caption(f"Dự phòng tự động: `{', '.join(settings.fallback_model_list)}`")
    else:
        st.warning(
            "Chưa cấu hình `GOOGLE_API_KEY` trong `.env`. "
            "Tab **Pipeline Tự động** vẫn chạy đầy đủ (offline mode); cấu hình API key để bật Chat Agent & Gemini Pro Insights."
        )

    st.divider()
    st.subheader("1. Nguồn dữ liệu (CSV / DB / Google Sheets)")
    source_mode = st.radio(
        "Chọn nguồn dữ liệu",
        ["📄 File CSV", "🐘 PostgreSQL", "🗄️ SQL Server", "📗 Google Sheets"],
        horizontal=False,
    )

    if source_mode == "📄 File CSV":
        uploaded = st.file_uploader("Upload file CSV mới", type=["csv"])
        if uploaded is not None:
            saved = _save_uploaded_csv(uploaded)
            st.session_state.active_csv_path = str(saved)
            st.info(f"Đang chọn: `{saved.name}`")

        sample_csv = PROJECT_ROOT / "sample_data" / "support_tickets_sample.csv"
        if sample_csv.exists():
            if st.button("Dùng dữ liệu mẫu (Support Tickets)", use_container_width=True):
                st.session_state.active_csv_path = str(sample_csv)
                st.rerun()

    elif source_mode == "🐘 PostgreSQL":
        pg_url = st.text_input(
            "PostgreSQL URL",
            value=settings.postgres_url,
            type="password",
            placeholder="postgresql://user:pass@localhost:5432/mydb",
        )
        pg_query = st.text_area(
            "Tên bảng hoặc SELECT query",
            placeholder="public.orders hoặc SELECT * FROM public.orders LIMIT 5000",
            height=80,
        )
        pg_name = st.text_input("Tên dataset", value="postgres_data", key="pg_ds_name")
        c_pg1, c_pg2 = st.columns(2)
        if c_pg1.button("Xem bảng", key="pg_list_btn", use_container_width=True):
            try:
                tables = list_sql_tables(normalize_postgres_url(pg_url))
                st.write(tables[:30] if tables else "Không tìm thấy bảng.")
            except Exception as exc:
                st.error(f"Lỗi: {exc}")
        if c_pg2.button("Nạp dữ liệu", key="pg_load_btn", type="primary", use_container_width=True):
            try:
                with st.spinner("Đang tải dữ liệu từ PostgreSQL..."):
                    df_pg = load_from_postgres(pg_query, connection_url=pg_url)
                    snap = save_connector_snapshot(df_pg, dataset_name=pg_name, source_type="postgres")
                    st.session_state.active_csv_path = str(snap)
                st.success(f"Đã nạp {len(df_pg):,} dòng từ PostgreSQL!")
            except Exception as exc:
                st.error(f"Lỗi PostgreSQL: {exc}")

    elif source_mode == "🗄️ SQL Server":
        ms_url = st.text_input(
            "SQL Server URL / ODBC",
            value=settings.sqlserver_url,
            type="password",
            placeholder="mssql+pyodbc://user:pass@host:1433/db?driver=ODBC+Driver+17+for+SQL+Server",
        )
        ms_query = st.text_area(
            "Tên bảng hoặc SELECT query",
            placeholder="dbo.SupportTickets hoặc SELECT TOP 5000 * FROM dbo.SupportTickets",
            height=80,
        )
        ms_name = st.text_input("Tên dataset", value="sqlserver_data", key="ms_ds_name")
        c_ms1, c_ms2 = st.columns(2)
        if c_ms1.button("Xem bảng", key="ms_list_btn", use_container_width=True):
            try:
                tables = list_sql_tables(normalize_sqlserver_url(ms_url))
                st.write(tables[:30] if tables else "Không tìm thấy bảng.")
            except Exception as exc:
                st.error(f"Lỗi: {exc}")
        if c_ms2.button("Nạp dữ liệu", key="ms_load_btn", type="primary", use_container_width=True):
            try:
                with st.spinner("Đang tải dữ liệu từ SQL Server..."):
                    df_ms = load_from_sqlserver(ms_query, connection_url=ms_url)
                    snap = save_connector_snapshot(df_ms, dataset_name=ms_name, source_type="sqlserver")
                    st.session_state.active_csv_path = str(snap)
                st.success(f"Đã nạp {len(df_ms):,} dòng từ SQL Server!")
            except Exception as exc:
                st.error(f"Lỗi SQL Server: {exc}")

    elif source_mode == "📗 Google Sheets":
        gs_url = st.text_input(
            "Google Sheet URL hoặc ID",
            placeholder="https://docs.google.com/spreadsheets/d/.../edit#gid=0",
        )
        gs_ws = st.text_input("Tên tab/worksheet (tùy chọn)", placeholder="Để trống = tab theo gid / tab đầu")
        gs_name = st.text_input("Tên dataset", value="google_sheet_data", key="gs_ds_name")
        if st.button("Nạp từ Google Sheets", key="gs_load_btn", type="primary", use_container_width=True):
            try:
                with st.spinner("Đang tải dữ liệu từ Google Sheets..."):
                    df_gs = load_from_google_sheets(sheet_url_or_id=gs_url, worksheet_name=gs_ws)
                    snap = save_connector_snapshot(df_gs, dataset_name=gs_name, source_type="gsheet")
                    st.session_state.active_csv_path = str(snap)
                st.success(f"Đã nạp {len(df_gs):,} dòng từ Google Sheets!")
            except Exception as exc:
                st.error(f"Lỗi Google Sheets: {exc}")

    if st.session_state.active_csv_path:
        st.caption(f"Dữ liệu đang mở: `{Path(st.session_state.active_csv_path).name}`")

    st.divider()
    st.subheader("2. Lịch sử hội thoại (Persistent Memory)")
    if st.button("➕ Tạo cuộc trò chuyện mới", use_container_width=True):
        new_sid = mm.create_session(
            title="Phiên phân tích mới",
            active_dataset=st.session_state.active_csv_path,
        )
        st.session_state.session_id = new_sid
        st.rerun()

    sessions = mm.list_sessions(limit=25)
    for sess in sessions:
        label = f"💬 {sess['title']} ({sess['message_count']})"
        is_active = sess["session_id"] == st.session_state.session_id
        col_btn, col_del = st.columns([5, 1])
        if col_btn.button(
            label,
            key=f"sess_{sess['session_id']}",
            type="primary" if is_active else "secondary",
            use_container_width=True,
        ):
            st.session_state.session_id = sess["session_id"]
            if sess.get("active_dataset") and Path(sess["active_dataset"]).exists():
                st.session_state.active_csv_path = sess["active_dataset"]
            st.rerun()
        if col_del.button("🗑", key=f"del_{sess['session_id']}"):
            mm.delete_session(sess["session_id"])
            st.session_state.agent_cache.pop(sess["session_id"], None)
            if is_active:
                st.session_state.session_id = mm.create_session("Phiên phân tích mới")
            st.rerun()


# ------------------------------------------------------------------
# Main Tabs
# ------------------------------------------------------------------
tab_chat, tab_pipeline, tab_morning_rag, tab_obs = st.tabs(
    [
        "🤖 Chat với AI Agent (SQL + Python + RAG)",
        "⚡ Pipeline Đa tác nhân (Clean + Dim-Fact + KPIs + QA Critic)",
        "🌅 Lịch quét buổi sáng & Kho tri thức RAG",
        "🛡️ Giám sát, An toàn & Giao thức (MCP · A2A · Evals)",
    ]
)

# ==================================================================
# TAB 1: CONVERSATIONAL AI AGENT WITH PERSISTENT HISTORY
# ==================================================================
with tab_chat:
    st.subheader("Trò chuyện với AI Data Analyst Agent")
    st.caption(
        "Agent tự động tra cứu kho tri thức RAG, ghi nhớ lịch sử chat trong SQLite, "
        "chạy SQL (DuckDB), viết code Python vẽ biểu đồ, thiết kế Data Dictionary và Star Schema (DimDate + Dim-Fact)."
    )

    history = mm.get_messages(st.session_state.session_id, limit=100)
    for msg in history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("tool_calls"):
                with st.expander(f"🔧 Các công cụ Agent đã gọi ({len(msg['tool_calls'])})"):
                    for tc in msg["tool_calls"]:
                        st.markdown(f"- **`{tc.get('tool')}`** — args: `{tc.get('args')}`")
                        if tc.get("output_preview"):
                            st.code(tc["output_preview"], language="text")
            for chart_p in msg.get("charts", []):
                if Path(chart_p).exists():
                    st.image(chart_p, use_container_width=True)

    # Suggested quick prompts
    qcols = st.columns(5)
    quick_prompt = None
    if qcols[0].button("🔍 Profile & Đề xuất Clean"):
        quick_prompt = "Hãy tự động loại bỏ các cột & dòng trùng lặp hoàn toàn trước, sau đó thống kê cấu trúc tổng quan (.info, .describe, .describe('O')) trên bảng sau khử trùng lặp và lập bảng đề xuất phương án làm sạch để tôi duyệt trước khi clean."
    if qcols[1].button("📐 Data Dict & Dim-Fact"):
        quick_prompt = "Tra cứu quy chuẩn Power BI trong RAG, sau đó tạo Data Dictionary, phân nhóm cột, xây dựng Star Schema (bắt buộc có DimDate) và bảng Model Relationship."
    if qcols[2].button("🎯 Tìm & Đề xuất KPIs"):
        quick_prompt = "Hãy tra cứu kho tri thức RAG và phân tích dữ liệu để trích xuất các KPIs cốt lõi quan trọng nhất, đồng thời đề xuất thêm các KPIs tạo mới kèm công thức DAX/SQL và cách chuyển hóa cột dữ liệu."
    if qcols[3].button("📈 5 biểu đồ EDA + Report"):
        quick_prompt = "Hãy vẽ đủ 5 biểu đồ EDA chuẩn bằng Python, rút ra insights chính kèm biểu đồ, tổng hợp KPIs và xuất báo cáo hoàn chỉnh (.docx, .html, .md, .xlsx)."
    if qcols[4].button("🧮 Truy vấn SQL Top KPI"):
        quick_prompt = "Dùng SQL DuckDB kiểm tra số dòng và tổng hợp chỉ số chính theo nhóm phân loại cao nhất."

    prompt_text = st.chat_input("Nhập yêu cầu phân tích, câu hỏi SQL/Python hoặc quy ước muốn Agent ghi nhớ...")
    final_prompt = quick_prompt or prompt_text

    if final_prompt:
        if not has_valid_api_key():
            st.error("Vui lòng cấu hình `GOOGLE_API_KEY` trong file `.env` trước khi chat với Google Gemini Agent.")
        else:
            with st.chat_message("user"):
                st.markdown(final_prompt)
            with st.chat_message("assistant"):
                try:
                    with st.spinner("Gemini Agent đang lập kế hoạch & thực thi các công cụ..."):
                        agent = _get_agent(
                            st.session_state.session_id,
                            st.session_state.active_csv_path,
                            model_name=st.session_state.selected_chat_model,
                        )
                        out = agent.chat(final_prompt)
                    st.markdown(out["response"])
                    if out["tool_calls"]:
                        with st.expander(f"🔧 Các công cụ Agent đã gọi ({len(out['tool_calls'])})"):
                            for tc in out["tool_calls"]:
                                st.markdown(f"- **`{tc.get('tool')}`** — args: `{tc.get('args')}`")
                    for chart_p in out["charts"]:
                        if Path(chart_p).exists():
                            st.image(chart_p, use_container_width=True)
                    st.rerun()
                except Exception as exc:
                    st.error(
                        "Không thể nhận phản hồi từ Google Gemini lúc này (thường do máy chủ Google đang quá tải tạm thời `503 UNAVAILABLE` hoặc giới hạn lượt gọi `429`).\n\n"
                        f"**Chi tiết:** {exc}"
                    )
                    st.info(
                        "Gợi ý: Bạn có thể đổi sang model khác ở ô **Model Chat chính** bên trái (vd: `gemini-2.5-flash-lite` hoặc `gemini-2.0-flash`) rồi thử lại, "
                        "hoặc dùng tab **Pipeline Tự động** để chạy Clean + EDA + Star Schema + xuất báo cáo ngay lập tức."
                    )

# ==================================================================
# TAB 2: ONE-CLICK FULL AUTOMATED PIPELINE & DELIVERABLES
# ==================================================================
with tab_pipeline:
    st.subheader("Chạy trọn bộ Pipeline tự động cho dữ liệu đang mở")

    custom_cleaning_plan: dict = {}
    if st.session_state.active_csv_path and Path(st.session_state.active_csv_path).exists():
        with st.expander("🔍 Bước duyệt của Data Analyst: Chẩn đoán & Tùy chỉnh phương án Làm sạch (khuyến nghị xem trước)", expanded=False):
            try:
                raw_preview_df = load_csv_robust(st.session_state.active_csv_path)
                diag = diagnose_and_propose_cleaning_plan(
                    raw_preview_df, dataset_name=Path(st.session_state.active_csv_path).stem
                )
                dedup_info = diag.get("auto_deduplication") or {}
                d_cols = dedup_info.get("dropped_duplicate_columns") or []
                d_rows = dedup_info.get("dropped_duplicate_rows", 0)
                if d_cols or d_rows:
                    col_note = (
                        ", ".join(f"`{c['dropped_column']}` (= `{c['duplicate_of']}`)" for c in d_cols)
                        if d_cols
                        else "0 cột"
                    )
                    st.info(
                        f"**Đã tự động khử trùng lặp trước khi đề xuất:** "
                        f"xóa **{len(d_cols)} cột trùng hoàn toàn** ({col_note}) và **{d_rows} dòng trùng hoàn toàn**. "
                        f"Bảng cấu trúc tổng quan & đề xuất bên dưới tính trên quy mô sau khử trùng lặp: "
                        f"**{dedup_info.get('rows_after_dedup', 0):,} dòng × {dedup_info.get('cols_after_dedup', 0)} cột**."
                    )
                else:
                    st.caption(
                        f"Quy mô bảng sau kiểm tra trùng lặp: **{diag.get('total_rows', 0):,} dòng × {diag.get('total_cols', 0)} cột** (không có cột/dòng trùng hoàn toàn)."
                    )

                proposals = diag.get("proposals", [])
                if not proposals:
                    st.success("Sau khử trùng lặp, dữ liệu sạch — không phát hiện null hay ngoại lai đáng kể.")
                else:
                    st.caption(
                        "AI đã phân loại từng vấn đề còn lại theo **bản chất nghiệp vụ** (ngoại lai tiền tệ/KPI -> gắn nhãn `Attention_Tag`) "
                        "vs **lỗi nhập liệu** (tuổi > 100, giá trị âm -> `abs()` hoặc Q2 Median). Bạn có thể giữ đề xuất hoặc đổi từng cột bên dưới:"
                    )
                    issue_key_map = {
                        "duplicate_rows": "duplicate_rows",
                        "negative_value": "negative",
                        "domain_impossible": "impossible",
                        "missing_values": "null",
                        "outliers": "outlier",
                    }
                    for idx, prop in enumerate(proposals):
                        c1, c2, c3 = st.columns([2.2, 3.3, 2.0])
                        c1.markdown(
                            f"**`{prop['column']}`**  \n"
                            f"Loại: `{prop['issue_type']}` ({prop['affected_count']} ô · {prop['affected_pct']}%)"
                        )
                        c2.markdown(f"{prop['diagnosis']}  \n_{prop['reasoning']}_")
                        alts = prop.get("alternatives") or [prop["recommended_action"]]
                        default_idx = alts.index(prop["recommended_action"]) if prop["recommended_action"] in alts else 0
                        chosen_act = c3.selectbox(
                            "Phương án xử lý",
                            options=alts,
                            index=default_idx,
                            key=f"clean_plan_{idx}_{prop['column']}_{prop['issue_type']}",
                        )
                        mapped_key = issue_key_map.get(prop["issue_type"], prop["issue_type"])
                        custom_cleaning_plan.setdefault(prop["column"], {})[mapped_key] = chosen_act
            except Exception as exc:
                st.warning(f"Không thể quét đề xuất làm sạch: {exc}")

    col_a, col_b, col_c, col_d = st.columns([2.2, 1.0, 1.0, 1.0])
    kb_domains = ["(Tự động - global)"] + [d for d in kb.list_domains() if d != "global"]
    pipe_domain_sel = col_b.selectbox("Domain RAG", options=kb_domains, key="pipe_domain_sel")
    use_llm_opt = col_c.checkbox("Bật Gemini Pro Insights", value=has_valid_api_key(), disabled=not has_valid_api_key())
    cap_outliers_opt = col_d.checkbox("Cap Outliers (IQR)", value=False)

    if col_a.button("🚀 Chạy Full Pipeline (Clean -> Dim-Fact -> KPIs -> EDA -> Report)", type="primary", use_container_width=True):
        if not st.session_state.active_csv_path:
            st.error("Hãy tải lên hoặc chọn một nguồn dữ liệu ở thanh bên trái trước.")
        else:
            with st.spinner("Đang làm sạch theo phương án đã duyệt, trích xuất KPIs, thiết kế Dim-Fact + DimDate, vẽ 5 biểu đồ EDA và xuất báo cáo..."):
                st.session_state.pipeline_result = run_full_automated_pipeline(
                    csv_path=st.session_state.active_csv_path,
                    use_llm=use_llm_opt,
                    cap_outliers=cap_outliers_opt,
                    cleaning_plan=custom_cleaning_plan or None,
                    domain="" if pipe_domain_sel.startswith("(Tự động") else pipe_domain_sel,
                )
            st.success("Hoàn tất trọn bộ phân tích, trích xuất KPIs và xuất báo cáo!")

    res = st.session_state.pipeline_result
    if res:
        cr = res["cleaning_report"]
        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Dòng gốc", f"{cr['rows_before']:,}")
        m2.metric("Dòng sau làm sạch", f"{cr['rows_after']:,}", delta=f"-{cr['duplicates_removed']} trùng")
        m3.metric("Null còn lại", f"{cr['remaining_null_cells']:,}")
        m4.metric("Bảng Star Schema", f"{len(res['star_schema']['tables'])}")
        m5.metric("Biểu đồ EDA", f"{len(res['charts'])}")

        # Download deliverables
        exp = res["exported_report"]
        d1, d2, d3, d4, d5 = st.columns(5)
        docx_p = Path(exp["docx_report"])
        html_p = Path(exp["html_report"])
        md_p = Path(exp["markdown_report"])
        xls_p = Path(exp["excel_documentation"])
        df_dir = Path(res["star_schema"]["output_dir"])

        if docx_p.exists():
            d1.download_button(
                "⬇️ Word (.docx)",
                docx_p.read_bytes(),
                file_name=f"{res['dataset_name']}_report.docx",
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                use_container_width=True,
            )
        if html_p.exists():
            d2.download_button("⬇️ HTML Report", html_p.read_bytes(), file_name=f"{res['dataset_name']}_report.html", mime="text/html", use_container_width=True)
        if md_p.exists():
            d3.download_button("⬇️ Markdown", md_p.read_bytes(), file_name=f"{res['dataset_name']}_report.md", mime="text/markdown", use_container_width=True)
        if xls_p.exists():
            d4.download_button("⬇️ Power BI (.xlsx)", xls_p.read_bytes(), file_name=f"{res['dataset_name']}_powerbi_docs.xlsx", use_container_width=True)
        if df_dir.exists():
            d5.download_button("⬇️ Dim-Fact (.zip)", _zip_directory(df_dir), file_name=f"{res['dataset_name']}_dim_fact.zip", mime="application/zip", use_container_width=True)

        st.divider()
        sub1, sub_kpi, sub2, sub3, sub4, sub5 = st.tabs(
            [
                "💡 Insights & Biểu đồ EDA",
                "🎯 KPIs & Công thức DAX đề xuất",
                "📘 Data Dictionary (Power BI)",
                "🧩 Phân nhóm Cột & .describe()",
                "⭐ Star Schema, DimDate & Relationship",
                "🧹 Cleaning Log & Outliers",
            ]
        )

        with sub1:
            st.markdown("### Tóm tắt Insights chính")
            for bullet in exp["insights"]["overview_bullets"]:
                st.markdown(f"- {bullet}")
            st.markdown("### Biểu đồ EDA kèm Insights")
            for item in exp["insights"]["chart_insights"]:
                st.markdown(f"#### {item['title']}")
                st.info(item["insight"])
                if Path(item["file_path"]).exists():
                    st.image(item["file_path"], use_container_width=True)

        with sub_kpi:
            kpi_data = res.get("kpi_report") or {}
            rag_srcs = kpi_data.get("rag_sources_consulted") or []
            if rag_srcs:
                st.caption(f"Nguồn kho tri thức RAG đã tham chiếu: `{', '.join(rag_srcs)}`")
            st.markdown("### 1. Các KPIs Cốt lõi trích xuất từ dữ liệu")
            st.dataframe(pd.DataFrame(kpi_data.get("core_kpis", [])), use_container_width=True, hide_index=True)
            st.markdown("### 2. Đề xuất KPIs Tạo thêm (Công thức DAX / SQL & Chuyển hóa dữ liệu)")
            st.dataframe(
                pd.DataFrame(kpi_data.get("recommended_derived_kpis", [])),
                use_container_width=True,
                hide_index=True,
            )

        with sub2:
            st.dataframe(pd.DataFrame(res["data_dictionary"]), use_container_width=True, hide_index=True)

        with sub3:
            st.markdown("### Phân nhóm cột ngữ nghĩa phục vụ EDA")
            for grp in res["feature_groups"]:
                st.markdown(f"**{grp['group_name']}** — _{grp.get('purpose', '')}_")
                for c in grp.get("columns", []):
                    st.markdown(f"- `{c['column']}`: {c['meaning']}")
            st.markdown("### `df.info()`")
            st.code(res["profile_clean"]["info_text"], language="text")
            c_num, c_cat = st.columns(2)
            with c_num:
                st.markdown("### `df.describe()` (Numeric)")
                st.dataframe(pd.DataFrame(res["profile_clean"]["describe_numeric"]), use_container_width=True, hide_index=True)
            with c_cat:
                st.markdown("### `df.describe(include='O')` (Categorical)")
                st.dataframe(pd.DataFrame(res["profile_clean"]["describe_categorical"]), use_container_width=True, hide_index=True)

        with sub4:
            st.markdown("### Bảng cấu trúc Model Relationship (Power BI)")
            st.dataframe(pd.DataFrame(res["star_schema"]["relationships"]), use_container_width=True, hide_index=True)
            st.markdown("### Bảng `DimDate` bắt buộc (20 dòng mẫu đầu)")
            dim_date_file = Path(res["star_schema"]["output_dir"]) / "DimDate.csv"
            if dim_date_file.exists():
                st.dataframe(pd.read_csv(dim_date_file).head(20), use_container_width=True, hide_index=True)
            st.markdown("### Danh sách các bảng Dim & Fact đã xuất")
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Bảng": t["table_name"],
                            "Loại": t["table_type"],
                            "Số dòng": t["rows"],
                            "Các cột": ", ".join(t["columns"]),
                        }
                        for t in res["star_schema"]["tables"]
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

        with sub5:
            qa_rep = res.get("qa_report") or {}
            if qa_rep:
                st.markdown(f"### ✅ Kiểm duyệt QA / Critic Agent — {qa_rep.get('summary', '')}")
                st.dataframe(pd.DataFrame(qa_rep.get("checks", [])), use_container_width=True, hide_index=True)
            st.markdown("### Nhật ký bước làm sạch")
            st.dataframe(pd.DataFrame(cr["actions"]), use_container_width=True, hide_index=True)
            if cr.get("flagged_attention_rows", 0) > 0:
                st.markdown(f"### Nhãn cảnh báo `Attention_Tag` ({cr['flagged_attention_rows']} dòng cần Data Analyst chú ý)")
                tag_rows = [
                    {"Nhãn cảnh báo (Attention_Tag)": k, "Số dòng": v}
                    for k, v in (cr.get("attention_tag_breakdown") or {}).items()
                ]
                st.dataframe(pd.DataFrame(tag_rows), use_container_width=True, hide_index=True)
            st.markdown("### Bảng phát hiện ngoại lai (IQR & Z-Score)")
            st.dataframe(pd.DataFrame(cr["outliers_detected"]), use_container_width=True, hide_index=True)

# ==================================================================
# TAB 3: MORNING SCHEDULER + RAG KNOWLEDGE BASE + LONG-TERM MEMORY
# ==================================================================
with tab_morning_rag:
    c_left, c_right = st.columns(2)

    with c_left:
        st.subheader("🌅 Thư mục cố định quét mỗi sáng (`data/inbox/`)")
        st.caption(f"Đường dẫn inbox: `{settings.inbox_path}` | Giờ chạy mặc định: `{settings.morning_schedule_time}` ({settings.timezone})")
        pending = get_pending_inbox_csvs()
        if pending:
            st.write(f"Có **{len(pending)}** file CSV đang chờ xử lý:")
            for p in pending:
                st.markdown(f"- `{p.name}`")
        else:
            st.info("Hiện chưa có file CSV nào trong `data/inbox/`. Bạn có thể thả file CSV vào thư mục này mỗi sáng.")

        if st.button("▶️ Chạy Morning Batch ngay bây giờ", use_container_width=True):
            with st.spinner("Đang xử lý toàn bộ CSV trong data/inbox/..."):
                batch_res = run_morning_batch(use_llm=has_valid_api_key(), move_processed=True)
            if batch_res:
                st.success(f"Đã xử lý xong {len(batch_res)} file!")
                st.dataframe(pd.DataFrame(batch_res), use_container_width=True, hide_index=True)
            else:
                st.warning("Không có file CSV nào trong data/inbox/.")

        st.markdown("#### Lịch sử các lần quét buổi sáng gần đây")
        logs = read_morning_run_logs(limit=15)
        if logs:
            st.dataframe(pd.DataFrame(logs), use_container_width=True, hide_index=True)
        else:
            st.caption("Chưa có lịch sử chạy tự động.")

    with c_right:
        st.subheader("📚 Kho tri thức RAG (`knowledge_base/`)")
        st.caption("Hỗ trợ trực tiếp file `.md`, `.txt`, `.docx`, `.pdf` và lọc cứng theo `domain` (YAML frontmatter hoặc thư mục con).")

        detailed_docs = kb.list_documents_detailed()
        if detailed_docs:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "File": d["source"],
                            "Định dạng": d.get("file_type", ""),
                            "Domain": d.get("domain", "global"),
                            "Áp dụng cho": ", ".join(d.get("applies_to", ["all"])),
                            "Tiêu đề": d.get("title", ""),
                        }
                        for d in detailed_docs
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

        f1, f2, f3 = st.columns([2.2, 1.1, 1.1])
        rag_query = f1.text_input(
            "Tìm kiếm trong RAG Knowledge Base",
            placeholder="Ví dụ: cấu trúc DimDate, quy tắc lương HR...",
        )
        domain_opts = ["(Tất cả)"] + kb.list_domains()
        sel_domain = f2.selectbox("Lọc Domain", options=domain_opts)
        sel_applies = f3.selectbox(
            "Lọc Tác vụ",
            options=["(Tất cả)", "cleaning", "data_dictionary", "star_schema", "eda", "sql", "connectors", "reporting"],
        )
        if rag_query:
            hits = kb.search(
                rag_query,
                k=4,
                domain="" if sel_domain == "(Tất cả)" else sel_domain,
                applies_to="" if sel_applies == "(Tất cả)" else sel_applies,
            )
            if not hits:
                st.warning("Không có đoạn nào khớp với bộ lọc hiện tại.")
            for idx, (doc, score) in enumerate(hits, start=1):
                m = doc.metadata or {}
                with st.expander(
                    f"Kết quả #{idx} — {m.get('source')} | domain={m.get('domain')} (score={score:.3f})"
                ):
                    st.markdown(doc.page_content)

        with st.expander("📤 Upload file tài liệu (.md, .txt, .docx, .pdf) vào RAG"):
            up_domain = st.text_input(
                "Phòng ban / Domain (để trống hoặc 'global' cho quy chuẩn chung; vd: hr, sales, finance)",
                value="global",
                key="rag_upload_domain",
            )
            up_kb_file = st.file_uploader(
                "Chọn file tài liệu",
                type=["md", "txt", "docx", "pdf"],
                key="rag_file_uploader",
            )
            if st.button("Lưu file & Re-index RAG", key="btn_upload_kb_file"):
                if up_kb_file is not None:
                    try:
                        info = kb.add_uploaded_binary_file(
                            filename=up_kb_file.name,
                            data_bytes=up_kb_file.getvalue(),
                            domain=up_domain,
                        )
                        st.success(f"Đã nạp `{up_kb_file.name}` vào domain `{up_domain or 'global'}` & re-index: {info}")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Lỗi nạp tài liệu: {exc}")
                else:
                    st.warning("Vui lòng chọn file trước.")

        with st.expander("➕ Soạn nhanh tài liệu Markdown mới (có YAML frontmatter)"):
            new_doc_domain = st.text_input("Domain phòng ban (vd: hr, sales, finance, global)", value="global", key="rag_md_domain")
            new_doc_name = st.text_input("Tên file (vd: 07_hr_rules.md)")
            new_doc_body = st.text_area(
                "Nội dung tài liệu (Markdown + YAML frontmatter)",
                value="---\ntitle: Quy ước nghiệp vụ mới\ndomain: global\napplies_to: [cleaning, eda]\n---\n\n# Quy ước nghiệp vụ\n",
                height=160,
            )
            if st.button("Lưu Markdown & Re-index RAG"):
                if new_doc_name.strip() and new_doc_body.strip():
                    info = kb.add_document_file(new_doc_name.strip(), new_doc_body.strip(), domain=new_doc_domain)
                    st.success(f"Đã lưu và cập nhật RAG: {info}")
                    st.rerun()

        if st.button("🔄 Quét lại & Re-index toàn bộ `knowledge_base/`", use_container_width=True):
            info = kb.build_index(force=True)
            st.success(f"Đã re-index: {info['files']} file, {info['chunks']} chunks, domains={info.get('domains', [])}")

        st.divider()
        st.subheader("🧠 Bộ nhớ dài hạn (Long-Term Memory)")
        memories = mm.list_all_memories(limit=20)
        if memories:
            st.dataframe(pd.DataFrame(memories), use_container_width=True, hide_index=True)
        else:
            st.caption("Chưa có mục ghi nhớ dài hạn nào.")

# ==================================================================
# TAB 4: LAYER 5 & 6 — OBSERVABILITY, GUARDRAILS, EVALS, MCP & A2A
# ==================================================================
with tab_obs:
    st.subheader("🛡️ Lớp 5 & 6: Giám sát (Observability), An toàn (Guardrails), Golden Evals & Giao thức (MCP / A2A)")

    obs = compute_observability_summary(limit=200)
    o1, o2, o3, o4 = st.columns(4)
    o1.metric("Tổng số Trace Spans", f"{obs['total_spans']:,}")
    o2.metric("Độ trễ trung bình", f"{obs['avg_latency_ms']:,.1f} ms")
    o3.metric("Tỷ lệ lỗi", f"{obs['error_rate_pct']}%")
    o4.metric("Ước tính Tokens", f"{obs['total_tokens_est']:,}")

    col_eval, col_guard = st.columns([1.4, 1.0])
    with col_eval:
        st.markdown("#### 🧪 Bộ kiểm định tự động (Golden Evaluation Suite — 6 Lớp)")
        if st.button("▶️ Chạy Golden Evals ngay", type="primary", use_container_width=True):
            with st.spinner("Đang chạy 6 kịch bản Golden Benchmarks..."):
                st.session_state["last_eval_scorecard"] = run_golden_eval_suite(save_scorecard=True)
        sc = st.session_state.get("last_eval_scorecard")
        if sc:
            if sc["all_passed"]:
                st.success(f"ĐẠT {sc['passed']}/{sc['total']} ({sc['score_pct']}%)")
            else:
                st.error(f"Đạt {sc['passed']}/{sc['total']} ({sc['score_pct']}%)")
            st.dataframe(pd.DataFrame(sc["cases"]), use_container_width=True, hide_index=True)

    with col_guard:
        st.markdown("#### 🔒 Cấu hình Guardrails & Model Routing")
        st.markdown(
            f"- **Prompt Injection Guard**: `Enabled`\n"
            f"- **PII Masking (Email / SĐT VN / CCCD)**: `{'Enabled' if settings.pii_masking_enabled else 'Disabled'}`\n"
            f"- **Python Sandbox**: `AST Static Check + Subprocess Timeout ({settings.sandbox_timeout_seconds}s)`\n"
            f"- **Agent Limits**: `max_iterations={settings.max_agent_iterations}`, `qa_max_retries={settings.qa_max_retries}`"
        )
        with st.expander("Xem cấu hình Model Routing (`configs/models.yaml`)"):
            st.json(load_models_config())

    st.divider()
    p_left, p_right = st.columns(2)
    with p_left:
        st.markdown("#### 🔌 MCP Server (`src.protocols.mcp_server` — stdio)")
        mcp_tools = DataAnalystMCPServer().list_tools_payload()
        st.caption(f"Đang công khai **{len(mcp_tools)} MCP Tools** và toàn bộ tài liệu RAG dạng `kb://` Resources.")
        st.code("uv run analyst-agent serve-mcp", language="powershell")
    with p_right:
        st.markdown("#### 🤝 A2A Protocol (`/.well-known/agent.json`)")
        st.caption("Chạy FastAPI Gateway (`uv run analyst-agent serve-api`) để mở REST, SSE Streaming, Webhook & A2A.")
        with st.expander("Xem A2A AgentCard JSON"):
            st.json(build_agent_card())

    st.markdown("#### 📈 Nhật ký Trace gần đây (`data/traces/agent_traces.jsonl`)")
    recent_traces = read_recent_traces(limit=30)
    if recent_traces:
        st.dataframe(pd.DataFrame(recent_traces), use_container_width=True, hide_index=True)
    else:
        st.caption("Chưa có dữ liệu trace — hãy chạy Pipeline hoặc Chat để ghi nhận.")
