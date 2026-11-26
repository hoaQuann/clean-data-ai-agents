"""Typer CLI entry point for AI Data Analyst Agent."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from src.agent.orchestrator import DataAnalystAgent, run_full_automated_pipeline
from src.config import settings
from src.connectors.sources import (
    load_from_google_sheets,
    load_from_postgres,
    load_from_sqlserver,
    save_connector_snapshot,
)
from src.llm.factory import list_available_gemini_models
from src.memory.store import get_memory_manager
from src.rag.knowledge_base import get_knowledge_base
from src.scheduler.morning_runner import run_morning_batch, start_morning_scheduler

app = typer.Typer(help="AI Data Analyst & Power BI Modeling Agent CLI (LangChain + Google Gemini)")
console = Console()


@app.command("run-pipeline")
def cmd_run_pipeline(
    csv_path: Path = typer.Argument(..., help="Đường dẫn tới file CSV đầu vào"),
    output_dir: Optional[Path] = typer.Option(None, "--output", "-o", help="Thư mục lưu kết quả"),
    no_llm: bool = typer.Option(False, "--no-llm", help="Chạy chế độ offline không gọi Gemini API"),
    cap_outliers: bool = typer.Option(False, "--cap-outliers", help="Giới hạn ngoại lai theo ngưỡng IQR"),
) -> None:
    """Chạy trọn bộ pipeline: Clean -> Data Dictionary -> Feature Groups -> Dim-Fact/DimDate -> EDA Charts -> Report."""
    console.print(Panel(f"Đang chạy Full Automated Pipeline cho: [bold cyan]{csv_path}[/bold cyan]"))
    res = run_full_automated_pipeline(
        csv_path=csv_path,
        output_dir=output_dir,
        use_llm=not no_llm,
        cap_outliers=cap_outliers,
    )
    exp = res["exported_report"]
    console.print("[bold green]Hoàn tất![/bold green]")
    console.print(f"- Thư mục kết quả : {res['output_dir']}")
    console.print(f"- Báo cáo Word    : {exp['docx_report']}")
    console.print(f"- Báo cáo HTML    : {exp['html_report']}")
    console.print(f"- Báo cáo Markdown: {exp['markdown_report']}")
    console.print(f"- Tài liệu Excel  : {exp['excel_documentation']}")
    console.print(f"- Dim-Fact CSVs   : {res['star_schema']['output_dir']}")
    console.print(f"- Số biểu đồ EDA  : {len(res['charts'])}")


@app.command("run-postgres")
def cmd_run_postgres(
    table_or_query: str = typer.Argument(..., help="Tên bảng (vd: public.orders) hoặc câu lệnh SELECT"),
    url: str = typer.Option("", "--url", help="Chuỗi kết nối PostgreSQL (mặc định lấy POSTGRES_URL từ .env)"),
    name: str = typer.Option("postgres_dataset", "--name", "-n", help="Tên dataset"),
    no_llm: bool = typer.Option(False, "--no-llm", help="Chạy không gọi Gemini API"),
) -> None:
    """Kéo dữ liệu từ PostgreSQL và chạy trọn bộ Clean -> EDA -> Dim-Fact -> Report (.docx/.html/.md/.xlsx)."""
    df = load_from_postgres(table_or_query=table_or_query, connection_url=url)
    snap = save_connector_snapshot(df, dataset_name=name, source_type="postgres")
    console.print(f"Đã tải {len(df):,} dòng từ PostgreSQL -> `{snap}`")
    cmd_run_pipeline(csv_path=snap, output_dir=None, no_llm=no_llm, cap_outliers=False)


@app.command("run-sqlserver")
def cmd_run_sqlserver(
    table_or_query: str = typer.Argument(..., help="Tên bảng (vd: dbo.Tickets) hoặc câu lệnh SELECT"),
    url: str = typer.Option("", "--url", help="Chuỗi kết nối SQL Server (mặc định lấy SQLSERVER_URL từ .env)"),
    name: str = typer.Option("sqlserver_dataset", "--name", "-n", help="Tên dataset"),
    no_llm: bool = typer.Option(False, "--no-llm", help="Chạy không gọi Gemini API"),
) -> None:
    """Kéo dữ liệu từ SQL Server và chạy trọn bộ Clean -> EDA -> Dim-Fact -> Report (.docx/.html/.md/.xlsx)."""
    df = load_from_sqlserver(table_or_query=table_or_query, connection_url=url)
    snap = save_connector_snapshot(df, dataset_name=name, source_type="sqlserver")
    console.print(f"Đã tải {len(df):,} dòng từ SQL Server -> `{snap}`")
    cmd_run_pipeline(csv_path=snap, output_dir=None, no_llm=no_llm, cap_outliers=False)


@app.command("run-gsheet")
def cmd_run_gsheet(
    sheet_url_or_id: str = typer.Argument(..., help="Link Google Sheets hoặc Spreadsheet ID"),
    worksheet: str = typer.Option("", "--worksheet", "-w", help="Tên tab/worksheet (bỏ trống để lấy tab đầu tiên)"),
    name: str = typer.Option("gsheet_dataset", "--name", "-n", help="Tên dataset"),
    no_llm: bool = typer.Option(False, "--no-llm", help="Chạy không gọi Gemini API"),
) -> None:
    """Kéo dữ liệu từ Google Sheets và chạy trọn bộ Clean -> EDA -> Dim-Fact -> Report (.docx/.html/.md/.xlsx)."""
    df = load_from_google_sheets(sheet_url_or_id=sheet_url_or_id, worksheet_name=worksheet)
    snap = save_connector_snapshot(df, dataset_name=name, source_type="gsheet")
    console.print(f"Đã tải {len(df):,} dòng từ Google Sheets -> `{snap}`")
    cmd_run_pipeline(csv_path=snap, output_dir=None, no_llm=no_llm, cap_outliers=False)


@app.command("run-morning")
def cmd_run_morning(
    no_llm: bool = typer.Option(False, "--no-llm", help="Chạy không gọi Gemini API"),
    keep_in_inbox: bool = typer.Option(False, "--keep", help="Giữ lại CSV trong data/inbox/ thay vì chuyển sang processed/"),
) -> None:
    """Quét và xử lý ngay toàn bộ file CSV đang chờ trong thư mục cố định `data/inbox/`."""
    results = run_morning_batch(use_llm=not no_llm, move_processed=not keep_in_inbox)
    if not results:
        console.print(f"[yellow]Không có file CSV nào đang chờ trong {settings.inbox_path}[/yellow]")
        return
    table = Table(title="Kết quả Morning Batch Run")
    table.add_column("File CSV")
    table.add_column("Trạng thái")
    table.add_column("Thư mục kết quả / Lỗi")
    for r in results:
        table.add_row(r["source_csv"], r["status"], r.get("html_report") or r.get("error", ""))
    console.print(table)


@app.command("start-scheduler")
def cmd_start_scheduler(
    time: Optional[str] = typer.Option(None, "--time", help="Giờ chạy mỗi sáng (HH:MM), mặc định lấy từ .env"),
    no_llm: bool = typer.Option(False, "--no-llm", help="Chạy không gọi Gemini API"),
) -> None:
    """Khởi chạy dịch vụ lập lịch tự động quét `data/inbox/` mỗi sáng."""
    start_morning_scheduler(schedule_time=time, use_llm=not no_llm)


@app.command("reindex-kb")
def cmd_reindex_kb() -> None:
    """Xây dựng lại chỉ mục vector RAG cho thư mục `knowledge_base/`."""
    info = get_knowledge_base().build_index(force=True)
    console.print(f"[green]RAG Knowledge Base đã cập nhật:[/green] {info}")


@app.command("list-models")
def cmd_list_models() -> None:
    """Liệt kê các model Google Gemini khả dụng với GOOGLE_API_KEY trong file .env."""
    try:
        models = list_available_gemini_models()
    except Exception as exc:
        console.print(f"[red]Không thể lấy danh sách model: {exc}[/red]")
        raise typer.Exit(code=1)

    table = Table(title="Available Google Gemini Models")
    table.add_column("Model Name")
    table.add_column("Display Name")
    table.add_column("Supported Actions")
    for m in models:
        table.add_row(m["name"], m["display_name"], m["supported_actions"])
    console.print(table)


@app.command("serve-api")
def cmd_serve_api(
    host: str = typer.Option(settings.api_host, "--host", help="Địa chỉ host FastAPI"),
    port: int = typer.Option(settings.api_port, "--port", help="Cổng lắng nghe FastAPI (REST + SSE + Webhook + A2A)"),
) -> None:
    """Khởi chạy FastAPI Gateway (REST API, SSE Streaming, Webhook, A2A AgentCard `/.well-known/agent.json`)."""
    import uvicorn

    console.print(
        Panel(
            f"FastAPI Gateway đang khởi chạy tại [bold cyan]http://{host}:{port}[/bold cyan]\n"
            f"- Swagger UI : http://{host}:{port}/docs\n"
            f"- A2A Card   : http://{host}:{port}/.well-known/agent.json",
            title="Layer 1 & Layer 5 API Gateway",
        )
    )
    uvicorn.run("api.main:app", host=host, port=port, reload=False)


@app.command("serve-mcp")
def cmd_serve_mcp() -> None:
    """Khởi chạy MCP Server qua stdio (JSON-RPC 2.0) để kết nối với Claude Desktop, Cursor, Antigravity..."""
    from src.protocols.mcp_server import serve_stdio

    serve_stdio()


@app.command("run-evals")
def cmd_run_evals() -> None:
    """Chạy bộ kiểm định tự động Golden Evaluation Suite cho toàn bộ kiến trúc 6 lớp."""
    from evals.golden_eval_suite import run_golden_eval_suite

    with console.status("Đang chạy 6 kịch bản Golden Benchmarks trên kiến trúc 6 lớp..."):
        scorecard = run_golden_eval_suite(save_scorecard=True)
    table = Table(title=f"Golden Evaluation Scorecard — {scorecard['passed']}/{scorecard['total']} ({scorecard['score_pct']}%)")
    table.add_column("Kịch bản")
    table.add_column("Lớp kiến trúc")
    table.add_column("Kết quả")
    table.add_column("Chi tiết")
    for c in scorecard["cases"]:
        status_txt = "[green]PASS[/green]" if c["passed"] else "[red]FAIL[/red]"
        table.add_row(c["case"], c["layer"], status_txt, c["details"])
    console.print(table)
    if not scorecard["all_passed"]:
        raise typer.Exit(code=1)


@app.command("chat")
def cmd_chat(
    csv_path: Optional[Path] = typer.Option(None, "--csv", help="File CSV cần phân tích"),
    session_id: Optional[str] = typer.Option(None, "--session", help="Tiếp tục một session chat cũ"),
) -> None:
    """Chat tương tác với AI Data Analyst Agent có lưu lịch sử SQLite."""
    mm = get_memory_manager()
    sid = session_id or mm.create_session(title=f"CLI Chat ({csv_path.name if csv_path else 'General'})")
    agent = DataAnalystAgent(session_id=sid, csv_path=csv_path)
    console.print(
        Panel(
            f"Session ID: [bold]{sid}[/bold]\n"
            f"Fast Model: [cyan]{settings.gemini_fast_model}[/cyan] | Pro Model: [magenta]{settings.gemini_pro_model}[/magenta]\n"
            f"Gõ [bold]exit[/bold] hoặc [bold]quit[/bold] để thoát.",
            title="AI Data Analyst Agent (LangChain + Google Gemini)",
        )
    )
    try:
        while True:
            user_input = console.input("\n[bold blue]Bạn > [/bold blue]").strip()
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                break
            with console.status("Agent đang phân tích và gọi công cụ..."):
                out = agent.chat(user_input)
            if out["tool_calls"]:
                tools_used = ", ".join(tc["tool"] for tc in out["tool_calls"])
                console.print(f"[dim]Tools đã dùng: {tools_used}[/dim]")
            console.print(Markdown(out["response"]))
            if out["charts"]:
                console.print(f"[green]Biểu đồ đã tạo:[/green] {', '.join(out['charts'])}")
    finally:
        agent.close()


if __name__ == "__main__":
    app()
