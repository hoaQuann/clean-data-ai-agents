"""End-to-end verification tests for AI Data Analyst Agent (offline-safe)."""

from __future__ import annotations

import shutil
import sqlite3
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from docx import Document as DocxDocument

from scripts.generate_sample_data import generate_support_tickets_csv
from src.agent.orchestrator import run_full_automated_pipeline
from src.analytics.python_sandbox import run_python_analysis
from src.analytics.sql_engine import SQLAnalyticsEngine
from src.connectors.sources import (
    build_gsheet_public_csv_url,
    extract_gsheet_id_and_gid,
    list_sql_tables,
    load_from_google_sheets,
    load_from_sql,
    normalize_postgres_url,
    normalize_sqlserver_url,
)
from src.memory.store import MemoryManager
from src.rag.knowledge_base import KnowledgeBaseRAG
from src.scheduler.morning_runner import run_morning_batch


def test_full_pipeline_e2e(tmp_path: Path) -> None:
    sample_csv = generate_support_tickets_csv(tmp_path / "support_tickets.csv", n_rows=120)
    out_dir = tmp_path / "out"

    res = run_full_automated_pipeline(csv_path=sample_csv, output_dir=out_dir, use_llm=False)

    # 1. Cleaning checks
    cr = res["cleaning_report"]
    assert cr["duplicates_removed"] == 3
    assert cr["rows_after"] == 120
    assert cr["remaining_null_cells"] == 0
    assert Path(cr["cleaned_csv_path"]).exists()

    # 2. Data Dictionary checks (exact 4 columns)
    dd = res["data_dictionary"]
    assert len(dd) == cr["cols_after"]
    expected_dd_cols = {
        "Tên cột - Column Name",
        "Kiểu dữ liệu (Power BI) - Data Type",
        "Mô tả - Description",
        "Ghi chú / Quy ước - Encoding / Notes",
    }
    assert set(dd[0].keys()) == expected_dd_cols
    valid_pbi_types = {
        "Whole Number",
        "Decimal Number",
        "Fixed Decimal Number",
        "Text",
        "Date",
        "Date/Time",
        "True/False",
    }
    for row in dd:
        assert row["Kiểu dữ liệu (Power BI) - Data Type"] in valid_pbi_types

    # 3. Feature Grouping checks
    assert len(res["feature_groups"]) >= 3

    # 4. Mandatory DimDate exact 8 columns & format checks
    dim_fact_dir = Path(res["star_schema"]["output_dir"])
    dim_date_csv = dim_fact_dir / "DimDate.csv"
    assert dim_date_csv.exists()
    dim_date = pd.read_csv(dim_date_csv)
    assert dim_date.columns.tolist() == [
        "Date",
        "Year",
        "Quarter",
        "MonthNo",
        "MonthName",
        "YearMonth",
        "YearMonthSort",
        "DayofWeek",
    ]
    assert set(dim_date["DayofWeek"].unique()).issubset({"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"})
    assert str(dim_date["Date"].iloc[0]).count("-") == 2
    assert str(dim_date["YearMonth"].iloc[0]).count("-") == 1
    assert int(dim_date["YearMonthSort"].iloc[0]) >= 202001

    # 5. Model Relationship exact 7 columns checks
    rels = res["star_schema"]["relationships"]
    assert len(rels) >= 2
    assert list(rels[0].keys()) == [
        "Dimension",
        "One-side key",
        "Fact",
        "Many-side key",
        "Cardinality",
        "Status / direction",
        "Setup notes",
    ]
    assert rels[0]["Dimension"] == "DimDate"
    assert "mark DimDate as date table" in rels[0]["Setup notes"]

    # 6. All 5 EDA charts generated
    charts = res["charts"]
    assert len(charts) == 5
    for c in charts:
        assert Path(c["file_path"]).exists()

    # 7. Report artifacts exported (DOCX + MD + self-contained HTML + Excel)
    exp = res["exported_report"]
    docx_path = Path(exp["docx_report"])
    md_path = Path(exp["markdown_report"])
    html_path = Path(exp["html_report"])
    xlsx_path = Path(exp["excel_documentation"])
    assert docx_path.exists()
    assert md_path.exists()
    assert html_path.exists()
    assert xlsx_path.exists()
    assert "data:image/png;base64," in html_path.read_text(encoding="utf-8")
    html_text = html_path.read_text(encoding="utf-8")
    assert "'Adelaide'" in html_text
    assert "#111111" in html_text

    # Verify Word (.docx) uses Adelaide font, monochrome bullets/tables + all 5 embedded PNG chart images
    doc = DocxDocument(str(docx_path))
    assert doc.styles["Normal"].font.name == "Adelaide"
    assert len(doc.tables) >= 5
    with zipfile.ZipFile(docx_path, "r") as zf:
        media_pngs = [name for name in zf.namelist() if name.startswith("word/media/") and name.endswith(".png")]
        doc_xml = zf.read("word/document.xml").decode("utf-8")
    assert len(media_pngs) == 5
    assert 'w:ascii="Adelaide"' in doc_xml
    assert "▪" in doc_xml
    assert "111111" in doc_xml

    # Verify Excel workbook also uses Adelaide font, monochrome obsidian header, and KPI sheets
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_path)
    ws_dd = wb["Data_Dictionary"]
    assert ws_dd["A1"].font.name == "Adelaide"
    assert ws_dd["A1"].fill.start_color.rgb.endswith("111111")
    assert "Core_KPIs" in wb.sheetnames
    assert "Recommended_New_KPIs" in wb.sheetnames
    assert wb["Core_KPIs"]["A1"].font.name == "Adelaide"

    # Verify KPI Discovery & Derived KPI Recommendations exist in pipeline output and all report formats
    kpi_rep = res["kpi_report"]
    assert len(kpi_rep["core_kpis"]) >= 4
    assert len(kpi_rep["recommended_derived_kpis"]) >= 4
    assert "Hệ thống KPIs Cốt lõi" in md_path.read_text(encoding="utf-8")
    assert "Hệ thống KPIs Cốt lõi" in html_text
    assert "HỆ THỐNG KPIS CỐT LÕI" in doc_xml.upper()

    # 8. SQL DuckDB verification over Star Schema tables
    sql_engine = SQLAnalyticsEngine()
    loaded = sql_engine.register_star_schema_dir(dim_fact_dir)
    assert "DimDate" in loaded
    fact_name = res["star_schema"]["fact_table"]
    sql_res = sql_engine.execute_query(
        f"SELECT d.Quarter, COUNT(*) AS tickets FROM {fact_name} f "
        f"JOIN DimDate d ON CAST(f.CreatedDate AS VARCHAR) = CAST(d.Date AS VARCHAR) "
        f"GROUP BY d.Quarter ORDER BY d.Quarter"
    )
    assert sql_res["row_count"] >= 1

    # 9. Python sandbox custom chart test
    cleaned_df = pd.read_csv(cr["cleaned_csv_path"])
    py_res = run_python_analysis(
        code=(
            "print('Total rows:', len(df))\n"
            "fig, ax = plt.subplots()\n"
            "df['CSATScore'].value_counts().sort_index().plot(kind='bar', ax=ax)\n"
            "ax.set_title('CSAT Distribution')\n"
        ),
        df=cleaned_df,
        chart_output_dir=out_dir / "charts",
    )
    assert py_res["success"] is True
    assert "Total rows: 120" in py_res["stdout"]
    assert len(py_res["generated_charts"]) == 1


def test_rag_and_memory_and_morning_batch(tmp_path: Path) -> None:
    # RAG Knowledge Base test (offline embeddings)
    kb = KnowledgeBaseRAG(store_dir=tmp_path / "vs", prefer_remote_embeddings=False)
    info = kb.build_index(force=True)
    assert info["files"] >= 5
    hits = kb.search("DimDate YearMonthSort DayofWeek", k=3)
    assert len(hits) >= 1
    assert any("DimDate" in doc.page_content for doc, _ in hits)

    # Persistent SQLite Chat History & Long-Term Memory
    mm = MemoryManager(db_path=tmp_path / "test_memory.db")
    sid = mm.create_session("Test Session")
    mm.add_message(sid, "user", "Hãy tạo DimDate")
    mm.add_message(sid, "assistant", "Đã tạo DimDate đủ 8 cột.")
    assert len(mm.get_messages(sid)) == 2

    mm.save_memory("Cột SupportCost luôn dùng Fixed Decimal Number", category="convention", dataset_scope="tickets")
    recalled = mm.recall_memories("SupportCost", dataset_scope="tickets")
    assert len(recalled) >= 1
    assert "Fixed Decimal Number" in recalled[0]["content"]

    # Morning Inbox Batch test
    inbox = tmp_path / "inbox"
    processed = tmp_path / "processed"
    inbox.mkdir()
    generate_support_tickets_csv(inbox / "morning_sales.csv", n_rows=60)
    batch = run_morning_batch(
        inbox_dir=inbox,
        processed_dir=processed,
        sources_file=tmp_path / "no_external_sources.json",
        use_llm=False,
        move_processed=True,
    )
    assert len(batch) == 1
    assert batch[0]["status"] == "success"
    assert len(list(inbox.glob("*.csv"))) == 0
    assert len(list(processed.glob("*.csv"))) == 1
    # Clean up generated output folder from settings.output_path
    out_folder = Path(batch[0]["output_dir"])
    if out_folder.exists():
        shutil.rmtree(out_folder, ignore_errors=True)


def test_external_connectors_sql_and_gsheet(tmp_path: Path) -> None:
    # 1. URL normalizers for PostgreSQL & SQL Server
    assert normalize_postgres_url("postgres://u:p@localhost:5432/db").startswith("postgresql+pg8000://")
    assert normalize_postgres_url("postgresql://u:p@localhost:5432/db").startswith("postgresql+pg8000://")
    odbc_raw = "DRIVER={ODBC Driver 17 for SQL Server};SERVER=localhost;DATABASE=SalesDB;Trusted_Connection=yes;"
    assert normalize_sqlserver_url(odbc_raw).startswith("mssql+pyodbc:///?odbc_connect=")
    assert normalize_sqlserver_url("mssql://u:p@host:1433/db").startswith("mssql+pyodbc://")

    # 2. SQLAlchemy read-only table listing & query loading (verified on real SQLite DB)
    db_file = tmp_path / "external_demo.db"
    conn = sqlite3.connect(str(db_file))
    pd.DataFrame(
        {
            "OrderID": [1, 2, 3],
            "OrderDate": ["2026-01-10", "2026-02-15", "2026-03-20"],
            "Revenue": [120.5, 340.0, 210.25],
        }
    ).to_sql("sales_orders", conn, index=False, if_exists="replace")
    conn.close()

    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    tables = list_sql_tables(sqlite_url)
    assert "sales_orders" in tables

    df_table = load_from_sql(sqlite_url, "sales_orders")
    assert len(df_table) == 3

    df_query = load_from_sql(sqlite_url, "SELECT OrderID, Revenue FROM sales_orders WHERE Revenue > 150")
    assert len(df_query) == 2

    with pytest.raises(ValueError):
        load_from_sql(sqlite_url, "DELETE FROM sales_orders")

    # 3. Google Sheets URL parser & mocked public CSV fetch
    url = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit#gid=98765"
    sid, gid = extract_gsheet_id_and_gid(url)
    assert sid == "1AbCdEfGhIjKlMnOpQrStUvWxYz"
    assert gid == "98765"
    assert "gid=98765" in build_gsheet_public_csv_url(url)
    assert "sheet=Revenue2026" in build_gsheet_public_csv_url(url, worksheet_name="Revenue2026")

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.headers = {"content-type": "text/csv"}
    fake_resp.text = "Date,Region,Sales\n2026-01-01,APAC,500\n2026-01-02,EU,750\n"
    fake_resp.raise_for_status.return_value = None

    with patch("src.connectors.sources.requests.get", return_value=fake_resp):
        df_gs = load_from_google_sheets(url)
    assert df_gs.shape == (2, 3)
    assert list(df_gs.columns) == ["Date", "Region", "Sales"]


def test_gemini_fallback_and_503_detection() -> None:
    from src.llm.factory import get_candidate_models, is_transient_or_unavailable_error

    models = get_candidate_models(role="fast", preferred_model="gemini-2.5-flash")
    assert models[0] == "gemini-2.5-flash"
    assert len(models) >= 2
    assert len(models) == len(set(models))

    assert is_transient_or_unavailable_error(
        RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
    )
    assert is_transient_or_unavailable_error(RuntimeError("429 RESOURCE_EXHAUSTED"))
    assert not is_transient_or_unavailable_error(ValueError("Invalid CSV column name"))


def test_business_aware_cleaning_and_attention_tags() -> None:
    from src.analytics.cleaner import clean_dataframe, diagnose_and_propose_cleaning_plan

    # Realistic HR dataset combining:
    # - Executive/CEO Salary outlier (business-valid -> tag_attention, keep intact!)
    # - Impossible Age 185 (data-entry error -> replace with Q2 median + tag)
    # - Negative Age -29 (typo sign error -> abs_value -> 29 + tag)
    # - Low-rate null Department (mode) & null Score (mean) & null Salary (Q2 median + tag)
    raw = pd.DataFrame(
        {
            "EmployeeID": [f"EMP-{i}" for i in range(1, 21)],
            "Department": ["IT", "IT", "IT", "HR", "Sales", "IT", None, "HR", "IT", "Sales"] * 2,
            "Age": [28, 32, 35, 29, 41, -29, 185, 34, 30, 38, 27, 31, 36, 33, 29, 40, 35, 32, 31, 30],
            "Salary": [
                2000, 2100, 2200, 1950, 2300, 2050, 2150, 2250, 2400, 55000,  # 55000 = CEO outlier!
                2100, 2000, 2300, 2200, None, 2150, 2050, 2250, 2350, 2100,
            ],
            "WorkScore": [
                4.0, 4.1, 3.9, 4.2, 3.8, 4.0, 4.1, 3.9, 4.0, None,
                4.2, 3.8, 4.1, 3.9, 4.0, 4.0, 4.1, 3.9, 4.2, 3.8,
            ],
        }
    )

    diag = diagnose_and_propose_cleaning_plan(raw, dataset_name="hr_employees")
    prop_lookup = {(p["column"], p["issue_type"]): p for p in diag["proposals"]}

    # Check AI business diagnosis proposals
    assert prop_lookup[("Age", "negative_value")]["recommended_action"] == "abs_value"
    assert prop_lookup[("Age", "domain_impossible")]["recommended_action"] == "replace_impossible_median"
    assert prop_lookup[("Salary", "outliers")]["recommended_action"] == "tag_attention"
    assert prop_lookup[("WorkScore", "missing_values")]["recommended_action"] == "impute_mean"
    assert prop_lookup[("Salary", "missing_values")]["recommended_action"] == "impute_median"

    # Execute with proposed plan
    cleaned, rep = clean_dataframe(raw)

    # 1. Negative age -29 fixed via abs() -> 29
    assert cleaned.loc[5, "Age"] == 29
    # 2. Impossible age 185 replaced with valid Q2 median (around 31-32, strictly <= 100)
    assert 20 <= cleaned.loc[6, "Age"] <= 50
    # 3. CEO Salary 55000 preserved intact AND tagged in Attention_Tag!
    assert cleaned.loc[9, "Salary"] == 55000
    assert "Attention_Tag" in cleaned.columns
    assert "CẦN CHÚ Ý" in str(cleaned.loc[9, "Attention_Tag"])
    assert "Salary" in str(cleaned.loc[9, "Attention_Tag"])
    # 4. Null Salary filled with Q2 median AND tagged because it's a money/KPI column
    assert pd.notna(cleaned.loc[14, "Salary"])
    assert "CẦN CHÚ Ý" in str(cleaned.loc[14, "Attention_Tag"])
    # 5. Analyst custom override: drop rows where Department is null
    cleaned_drop, _ = clean_dataframe(raw, cleaning_plan={"Department": {"null": "drop_rows"}})
    assert len(cleaned_drop) == 18


def test_rag_multiformat_docx_pdf_and_domain_filter(tmp_path: Path) -> None:
    kb_dir = tmp_path / "kb"
    vs_dir = tmp_path / "vs"
    (kb_dir / "hr").mkdir(parents=True)
    (kb_dir / "sales").mkdir(parents=True)
    (kb_dir / "finance").mkdir(parents=True)

    # 1. Global Markdown with YAML frontmatter
    (kb_dir / "00_global.md").write_text(
        "---\n"
        "title: Global Standards\n"
        "domain: global\n"
        "applies_to: [all]\n"
        "---\n\n"
        "# Global Power BI Rule\n"
        "Every Star Schema must include DimDate with YearMonthSort.\n",
        encoding="utf-8",
    )

    # 2. HR Markdown with YAML frontmatter (domain: hr, applies_to: [cleaning])
    (kb_dir / "hr" / "hr_rules.md").write_text(
        "---\n"
        "title: HR Cleaning Rules\n"
        "domain: hr\n"
        "applies_to: [cleaning]\n"
        "datasets: [Employee]\n"
        "tags: [salary, executive, age]\n"
        "---\n\n"
        "# HR Payroll Policy\n"
        "Executive salary above 200M VND is normal business outlier and must receive Attention_Tag.\n",
        encoding="utf-8",
    )

    # 3. Sales Word (.docx) with heading + table inside `sales/` subfolder -> auto domain=sales
    sales_docx = DocxDocument()
    sales_docx.add_heading("Sales Commission Policy", level=1)
    sales_docx.add_paragraph("Enterprise deals over 50000 USD trigger VIP tier commission.")
    tbl = sales_docx.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "Tier"
    tbl.rows[0].cells[1].text = "CommissionRate"
    tbl.rows[1].cells[0].text = "Enterprise_VIP"
    tbl.rows[1].cells[1].text = "12%"
    sales_docx.save(str(kb_dir / "sales" / "sales_policy.docx"))

    # 4. Finance PDF (.pdf) inside `finance/` subfolder -> auto domain=finance
    # Create a real minimal valid PDF containing searchable ASCII text
    pdf_bytes = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        b"4 0 obj << /Length 98 >> stream\n"
        b"BT /F1 12 Tf 72 720 Td (Finance EBITDA margin threshold rule: flag below 15 percent as critical.) Tj ET\n"
        b"endstream endobj\n"
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
        b"xref\n0 6\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n"
        b"0000000115 00000 n \n0000000241 00000 n \n0000000389 00000 n \n"
        b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n459\n%%EOF\n"
    )
    (kb_dir / "finance" / "ebitda_policy.pdf").write_bytes(pdf_bytes)

    kb = KnowledgeBaseRAG(kb_dir=kb_dir, store_dir=vs_dir, prefer_remote_embeddings=False)
    info = kb.build_index(force=True)
    assert info["files"] == 4
    assert set(info["domains"]) == {"finance", "global", "hr", "sales"}

    # Hard filter: domain='hr' should NEVER leak sales or finance chunks
    hr_hits = kb.search("salary commission EBITDA", k=6, domain="hr", include_global=True)
    assert len(hr_hits) >= 1
    assert all(d.metadata["domain"] in {"hr", "global"} for d, _ in hr_hits)
    assert any("Executive salary" in d.page_content for d, _ in hr_hits)

    # Hard filter: sales .docx table extraction verified strictly in domain='sales'
    sales_hits = kb.search("Enterprise_VIP CommissionRate", k=4, domain="sales", include_global=False)
    assert len(sales_hits) >= 1
    assert all(d.metadata["domain"] == "sales" for d, _ in sales_hits)
    assert any("Enterprise_VIP" in d.page_content for d, _ in sales_hits)

    # Hard filter: finance .pdf extraction verified strictly in domain='finance'
    fin_hits = kb.search("EBITDA margin threshold", k=4, domain="finance", include_global=False)
    assert len(fin_hits) >= 1
    assert all(d.metadata["domain"] == "finance" for d, _ in fin_hits)
    assert any("EBITDA" in d.page_content for d, _ in fin_hits)

    # Hard filter by applies_to='cleaning'
    clean_hits = kb.search("salary policy", k=6, applies_to="cleaning")
    assert all("cleaning" in d.metadata["applies_to"] or "all" in d.metadata["applies_to"] for d, _ in clean_hits)


def test_auto_pre_deduplication_columns_and_rows_before_proposal() -> None:
    from src.analytics.cleaner import clean_dataframe, deduplicate_exact_structure, diagnose_and_propose_cleaning_plan
    from src.analytics.profiler import profile_dataframe

    base = pd.DataFrame(
        {
            "EmpID": ["E1", "E2", "E3", "E4", "E5", "E6"],
            "Department": ["IT", "HR", "IT", "Sales", None, "IT"],
            "Department_ExactCopy": ["IT", "HR", "IT", "Sales", None, "IT"],  # 100% duplicate column
            "Salary": [2000, 2100, 2200, 2300, 2400, 90000],
            "Salary_Dup": [2000, 2100, 2200, 2300, 2400, 90000],  # 100% duplicate column
        }
    )
    # Add 2 exact duplicate rows
    raw_with_dups = pd.concat([base, base.iloc[[0, 2]]], ignore_index=True)
    assert raw_with_dups.shape == (8, 5)

    # 1. Pre-deduplication removes both 2 exact duplicate columns AND 2 exact duplicate rows
    dedup_df, summary = deduplicate_exact_structure(raw_with_dups)
    assert dedup_df.shape == (6, 3)
    assert summary["dropped_duplicate_columns_count"] == 2
    assert summary["dropped_duplicate_rows"] == 2
    assert set(dedup_df.columns) == {"EmpID", "Department", "Salary"}

    # 2. Overview structure profile reflects the post-deduplication table (6 rows x 3 cols)
    prof = profile_dataframe(raw_with_dups, dataset_name="emp_dups", auto_deduplicate=True)
    assert prof["stats_basis"] == "post_deduplication"
    assert prof["rows"] == 6
    assert prof["columns"] == 3
    assert len(prof["duplicate_columns_removed"]) == 2

    # 3. Cleaning proposal runs on post-dedup table (no duplicate_rows proposal noise, no proposals for dropped cols)
    diag = diagnose_and_propose_cleaning_plan(raw_with_dups, dataset_name="emp_dups")
    assert diag["total_rows"] == 6
    assert diag["total_cols"] == 3
    assert diag["auto_deduplication"]["dropped_duplicate_columns_count"] == 2
    assert all(p["issue_type"] != "duplicate_rows" for p in diag["proposals"])
    assert all(p["column"] not in {"Department_ExactCopy", "Salary_Dup"} for p in diag["proposals"])

    # 4. clean_dataframe removes exact duplicate columns & logs them cleanly
    cleaned, rep = clean_dataframe(raw_with_dups)
    assert rep["duplicate_columns_removed_count"] == 2
    assert rep["duplicates_removed"] == 2
    assert rep["rows_after_dedup"] == 6
    assert rep["cols_after_dedup"] == 3
    assert "Department_ExactCopy" not in cleaned.columns
    assert "Salary_Dup" not in cleaned.columns


def test_six_layer_architecture_api_a2a_mcp_evals(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from api.main import app as fastapi_app
    from evals.golden_eval_suite import run_golden_eval_suite
    from src.protocols.mcp_server import DataAnalystMCPServer

    client = TestClient(fastapi_app)

    # Layer 1: Health & Observability
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    # Layer 5: A2A AgentCard Discovery & JSON-RPC Lifecycle
    r_card = client.get("/.well-known/agent.json")
    assert r_card.status_code == 200
    card = r_card.json()
    assert card["capabilities"]["streaming"] is True
    assert len(card["skills"]) >= 4

    sample_csv = generate_support_tickets_csv(tmp_path / "a2a_tickets.csv", n_rows=50)
    r_a2a = client.post(
        "/a2a",
        json={
            "jsonrpc": "2.0",
            "id": "req-1",
            "method": "tasks/send",
            "params": {
                "message": {"role": "user", "parts": [{"type": "text", "text": "Run EDA and Star Schema"}]},
                "metadata": {"csv_path": str(sample_csv), "use_llm": False, "auto_approve_hitl": True},
            },
        },
    )
    assert r_a2a.status_code == 200
    a2a_res = r_a2a.json()["result"]
    assert a2a_res["status"]["state"] == "completed"
    task_id = a2a_res["id"]

    r_get = client.post("/a2a", json={"jsonrpc": "2.0", "id": "req-2", "method": "tasks/get", "params": {"id": task_id}})
    assert r_get.status_code == 200
    assert r_get.json()["result"]["id"] == task_id

    # Layer 1: SSE Streaming Pipeline
    r_sse = client.post(
        "/api/v1/pipeline/stream",
        json={"csv_path": str(sample_csv), "output_dir": str(tmp_path / "sse_out"), "use_llm": False},
    )
    assert r_sse.status_code == 200
    assert "event: node_update" in r_sse.text
    assert "qa_critic" in r_sse.text

    # Layer 5: MCP Server JSON-RPC
    mcp = DataAnalystMCPServer()
    assert len(mcp.handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})["result"]["tools"]) >= 6
    assert len(mcp.handle_request({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})["result"]["resources"]) >= 6

    # Layer 6: Golden Evaluation Suite passes 100%
    scorecard = run_golden_eval_suite(save_scorecard=False)
    assert scorecard["all_passed"] is True, scorecard
    assert scorecard["score_pct"] == 100.0

