"""Daily morning automated batch runner for fixed CSV inbox folder (`data/inbox/`)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from src.agent.orchestrator import run_full_automated_pipeline
from src.config import settings
from src.connectors.sources import (
    load_from_google_sheets,
    load_from_postgres,
    load_from_sqlserver,
    save_connector_snapshot,
)


def get_pending_inbox_csvs(inbox_dir: Path | None = None) -> List[Path]:
    folder = inbox_dir or settings.inbox_path
    folder.mkdir(parents=True, exist_ok=True)
    return sorted(folder.glob("*.csv"))


def _append_run_log(entry: Dict[str, Any]) -> None:
    log_file = settings.output_path / "morning_runs_log.jsonl"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_morning_run_logs(limit: int = 30) -> List[Dict[str, Any]]:
    log_file = settings.output_path / "morning_runs_log.jsonl"
    if not log_file.exists():
        return []
    lines = log_file.read_text(encoding="utf-8").strip().splitlines()
    entries = []
    for line in reversed(lines[-limit:]):
        try:
            entries.append(json.loads(line))
        except Exception:
            continue
    return entries


def load_scheduled_external_sources(sources_file: Path | None = None) -> List[Dict[str, Any]]:
    cfg_path = sources_file or settings.morning_sources_path
    if not cfg_path.exists():
        return []
    try:
        payload = json.loads(cfg_path.read_text(encoding="utf-8"))
        items = payload.get("sources", []) if isinstance(payload, dict) else []
        return [item for item in items if isinstance(item, dict) and item.get("enabled", False)]
    except Exception:
        return []


def run_morning_batch(
    inbox_dir: Path | None = None,
    processed_dir: Path | None = None,
    sources_file: Path | None = None,
    use_llm: bool = True,
    move_processed: bool = True,
) -> List[Dict[str, Any]]:
    """Scan `data/inbox/` for CSVs AND optional `data/morning_sources.json` (PostgreSQL, SQL Server, Google Sheets),
    running the full Clean + EDA + Star Schema + Report (.docx/.html/.md/.xlsx) pipeline on each.
    """
    inbox = inbox_dir or settings.inbox_path
    processed = processed_dir or settings.processed_path
    inbox.mkdir(parents=True, exist_ok=True)
    processed.mkdir(parents=True, exist_ok=True)

    csv_files = get_pending_inbox_csvs(inbox)
    external_sources = load_scheduled_external_sources(sources_file)
    results: List[Dict[str, Any]] = []

    if not csv_files and not external_sources:
        return results

    for csv_file in csv_files:
        started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_dir = settings.output_path / f"{csv_file.stem}_{ts_tag}"

        try:
            pipeline_res = run_full_automated_pipeline(
                csv_path=csv_file,
                output_dir=out_dir,
                use_llm=use_llm,
            )

            archived_path = ""
            if move_processed:
                target = processed / f"{ts_tag}_{csv_file.name}"
                shutil.move(str(csv_file), str(target))
                archived_path = str(target)

            record = {
                "timestamp": started_at,
                "status": "success",
                "source_type": "csv",
                "source_csv": csv_file.name,
                "archived_csv": archived_path,
                "output_dir": str(out_dir),
                "docx_report": pipeline_res["exported_report"]["docx_report"],
                "html_report": pipeline_res["exported_report"]["html_report"],
                "markdown_report": pipeline_res["exported_report"]["markdown_report"],
                "excel_docs": pipeline_res["exported_report"]["excel_documentation"],
                "rows_after_clean": pipeline_res["cleaning_report"]["rows_after"],
                "charts_generated": len(pipeline_res["charts"]),
            }
        except Exception as exc:
            record = {
                "timestamp": started_at,
                "status": "error",
                "source_type": "csv",
                "source_csv": csv_file.name,
                "error": str(exc),
                "output_dir": str(out_dir),
            }

        _append_run_log(record)
        results.append(record)

    # Also process enabled external sources (PostgreSQL / SQL Server / Google Sheets)
    for src in external_sources:
        started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        ts_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
        src_name = str(src.get("name") or "external_source")
        src_type = str(src.get("type") or "").strip().lower()
        out_dir = settings.output_path / f"{src_name}_{ts_tag}"

        try:
            if src_type in ("postgres", "postgresql"):
                df = load_from_postgres(
                    table_or_query=str(src.get("table_or_query", "")),
                    connection_url=str(src.get("connection_url", "")),
                )
            elif src_type in ("sqlserver", "mssql"):
                df = load_from_sqlserver(
                    table_or_query=str(src.get("table_or_query", "")),
                    connection_url=str(src.get("connection_url", "")),
                )
            elif src_type in ("gsheet", "google_sheets", "googlesheets"):
                df = load_from_google_sheets(
                    sheet_url_or_id=str(src.get("sheet_url_or_id", "")),
                    worksheet_name=str(src.get("worksheet_name", "")),
                    service_account_file=str(src.get("service_account_file", "")),
                )
            else:
                raise ValueError(f"Loại nguồn không hỗ trợ trong morning_sources.json: {src_type}")

            snap_csv = save_connector_snapshot(df, dataset_name=src_name, source_type=src_type)
            pipeline_res = run_full_automated_pipeline(
                csv_path=snap_csv,
                output_dir=out_dir,
                use_llm=use_llm,
            )
            record = {
                "timestamp": started_at,
                "status": "success",
                "source_type": src_type,
                "source_csv": src_name,
                "archived_csv": str(snap_csv),
                "output_dir": str(out_dir),
                "docx_report": pipeline_res["exported_report"]["docx_report"],
                "html_report": pipeline_res["exported_report"]["html_report"],
                "markdown_report": pipeline_res["exported_report"]["markdown_report"],
                "excel_docs": pipeline_res["exported_report"]["excel_documentation"],
                "rows_after_clean": pipeline_res["cleaning_report"]["rows_after"],
                "charts_generated": len(pipeline_res["charts"]),
            }
        except Exception as exc:
            record = {
                "timestamp": started_at,
                "status": "error",
                "source_type": src_type,
                "source_csv": src_name,
                "error": str(exc),
                "output_dir": str(out_dir),
            }

        _append_run_log(record)
        results.append(record)

    return results


def start_morning_scheduler(
    schedule_time: str | None = None,
    use_llm: bool = True,
) -> None:
    """Start a blocking APScheduler job that processes `data/inbox/` every morning."""
    time_str = (schedule_time or settings.morning_schedule_time).strip()
    hour_str, minute_str = time_str.split(":")
    hour, minute = int(hour_str), int(minute_str)

    scheduler = BlockingScheduler(timezone=settings.timezone)
    scheduler.add_job(
        run_morning_batch,
        trigger=CronTrigger(hour=hour, minute=minute, timezone=settings.timezone),
        kwargs={"use_llm": use_llm, "move_processed": True},
        id="daily_morning_csv_pipeline",
        replace_existing=True,
    )

    print(
        f"[Morning Scheduler] Đã kích hoạt! Tự động quét thư mục `{settings.inbox_path}` "
        f"vào lúc {hour:02d}:{minute:02d} ({settings.timezone}) mỗi sáng. Nhấn Ctrl+C để dừng."
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\n[Morning Scheduler] Đã dừng lịch chạy tự động.")
