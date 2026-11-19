"""End-to-end verification tests for AI Data Analyst Agent (offline-safe)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pandas as pd

from scripts.generate_sample_data import generate_support_tickets_csv
from src.agent.orchestrator import run_full_automated_pipeline
from src.analytics.python_sandbox import run_python_analysis
from src.analytics.sql_engine import SQLAnalyticsEngine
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

    # 7. Report artifacts exported (MD + self-contained HTML + Excel)
    exp = res["exported_report"]
    md_path = Path(exp["markdown_report"])
    html_path = Path(exp["html_report"])
    xlsx_path = Path(exp["excel_documentation"])
    assert md_path.exists()
    assert html_path.exists()
    assert xlsx_path.exists()
    assert "data:image/png;base64," in html_path.read_text(encoding="utf-8")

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
