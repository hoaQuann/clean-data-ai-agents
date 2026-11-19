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

    # Verify Excel workbook also uses Adelaide font and monochrome obsidian header
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_path)
    ws_dd = wb["Data_Dictionary"]
    assert ws_dd["A1"].font.name == "Adelaide"
    assert ws_dd["A1"].fill.start_color.rgb.endswith("111111")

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
    batch = run_morning_batch(inbox_dir=inbox, processed_dir=processed, use_llm=False, move_processed=True)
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

