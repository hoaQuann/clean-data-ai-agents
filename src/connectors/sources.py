"""External data connectors for PostgreSQL, SQL Server (MSSQL), and Google Sheets."""

from __future__ import annotations

import io
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple
from urllib.parse import quote_plus

import pandas as pd
import requests
from sqlalchemy import create_engine, inspect, text

from src.config import settings

FORBIDDEN_EXTERNAL_SQL = re.compile(
    r"\b(DROP|DELETE|TRUNCATE|ALTER|INSERT|UPDATE|MERGE|CREATE|GRANT|REVOKE|EXEC|EXECUTE|CALL)\b",
    re.IGNORECASE,
)

VALID_TABLE_IDENT = re.compile(r"^[A-Za-z0-9_.\[\]\"`]+$")


def normalize_postgres_url(url: str) -> str:
    """Normalize PostgreSQL URL to use the installed pure-Python `pg8000` driver when no driver is specified."""
    raw = (url or "").strip()
    if not raw:
        raw = (settings.postgres_url or "").strip()
    if not raw:
        raise ValueError(
            "Chưa có chuỗi kết nối PostgreSQL. Hãy truyền connection_url hoặc cấu hình POSTGRES_URL trong .env."
        )
    if raw.startswith("postgres://"):
        return "postgresql+pg8000://" + raw[len("postgres://") :]
    if raw.startswith("postgresql://"):
        return "postgresql+pg8000://" + raw[len("postgresql://") :]
    return raw


def normalize_sqlserver_url(url: str) -> str:
    """Normalize SQL Server URL (supports both SQLAlchemy mssql+pyodbc:// and raw ODBC connection strings)."""
    raw = (url or "").strip()
    if not raw:
        raw = (settings.sqlserver_url or "").strip()
    if not raw:
        raise ValueError(
            "Chưa có chuỗi kết nối SQL Server. Hãy truyền connection_url hoặc cấu hình SQLSERVER_URL trong .env."
        )
    if raw.lower().startswith(("driver=", "server=", "dsn=")):
        return f"mssql+pyodbc:///?odbc_connect={quote_plus(raw)}"
    if raw.startswith("mssql://"):
        return "mssql+pyodbc://" + raw[len("mssql://") :]
    return raw


def build_postgres_url(
    host: str,
    database: str,
    username: str,
    password: str,
    port: int = 5432,
) -> str:
    return (
        f"postgresql+pg8000://{quote_plus(username)}:{quote_plus(password)}"
        f"@{host.strip()}:{int(port)}/{database.strip()}"
    )


def build_sqlserver_url(
    host: str,
    database: str,
    username: str = "",
    password: str = "",
    port: int = 1433,
    driver: str = "ODBC Driver 17 for SQL Server",
    trusted_connection: bool = False,
) -> str:
    if trusted_connection:
        odbc = (
            f"DRIVER={{{driver}}};SERVER={host.strip()},{int(port)};"
            f"DATABASE={database.strip()};Trusted_Connection=yes;TrustServerCertificate=yes;"
        )
        return f"mssql+pyodbc:///?odbc_connect={quote_plus(odbc)}"
    return (
        f"mssql+pyodbc://{quote_plus(username)}:{quote_plus(password)}"
        f"@{host.strip()}:{int(port)}/{database.strip()}"
        f"?driver={quote_plus(driver)}&TrustServerCertificate=yes"
    )


def list_sql_tables(connection_url: str, schema: Optional[str] = None) -> List[str]:
    """List tables and views in a SQLAlchemy-supported database (PostgreSQL / SQL Server / SQLite)."""
    engine = create_engine(connection_url)
    try:
        insp = inspect(engine)
        tables = insp.get_table_names(schema=schema or None)
        views = []
        try:
            views = insp.get_view_names(schema=schema or None)
        except Exception:
            pass
        prefix = f"{schema}." if schema else ""
        combined = [f"{prefix}{t}" for t in tables] + [f"{prefix}{v} (view)" for v in views]
        return sorted(combined)
    finally:
        engine.dispose()


def _prepare_readonly_sql(table_or_query: str, dialect_name: str, row_limit: int) -> str:
    raw = table_or_query.strip().rstrip(";")
    if not raw:
        raise ValueError("Vui lòng nhập tên bảng hoặc câu lệnh SELECT.")

    upper = raw.upper()
    if upper.startswith("SELECT ") or upper.startswith("WITH "):
        if FORBIDDEN_EXTERNAL_SQL.search(raw):
            raise ValueError("Chỉ cho phép truy vấn đọc (SELECT / WITH) khi kết nối database.")
        return raw

    # Treat as table name (supports optional schema like dbo.Orders or public.sales)
    if not VALID_TABLE_IDENT.match(raw):
        raise ValueError(
            f"Tên bảng không hợp lệ: `{raw}`. Nếu bạn muốn viết SQL tùy chỉnh, hãy bắt đầu bằng SELECT hoặc WITH."
        )
    if dialect_name.startswith("mssql"):
        return f"SELECT TOP {int(row_limit)} * FROM {raw}"
    return f"SELECT * FROM {raw} LIMIT {int(row_limit)}"


def load_from_sql(
    connection_url: str,
    table_or_query: str,
    row_limit: int = 100_000,
) -> pd.DataFrame:
    """Load data from any SQLAlchemy database (PostgreSQL, SQL Server, SQLite) via read-only table or SELECT query."""
    engine = create_engine(connection_url)
    try:
        sql_str = _prepare_readonly_sql(table_or_query, engine.dialect.name, row_limit=row_limit)
        with engine.connect() as conn:
            df = pd.read_sql_query(text(sql_str), conn)
        df.columns = [str(c).strip() for c in df.columns]
        return df
    finally:
        engine.dispose()


def load_from_postgres(
    table_or_query: str,
    connection_url: str = "",
    row_limit: int = 100_000,
) -> pd.DataFrame:
    """Load a table or SELECT query from PostgreSQL."""
    url = normalize_postgres_url(connection_url)
    return load_from_sql(url, table_or_query=table_or_query, row_limit=row_limit)


def load_from_sqlserver(
    table_or_query: str,
    connection_url: str = "",
    row_limit: int = 100_000,
) -> pd.DataFrame:
    """Load a table or SELECT query from Microsoft SQL Server."""
    url = normalize_sqlserver_url(connection_url)
    return load_from_sql(url, table_or_query=table_or_query, row_limit=row_limit)


def extract_gsheet_id_and_gid(sheet_url_or_id: str) -> Tuple[str, str]:
    """Extract (spreadsheet_id, gid) from a Google Sheets URL or raw spreadsheet ID."""
    raw = (sheet_url_or_id or "").strip()
    if not raw:
        raise ValueError("Vui lòng nhập URL Google Sheets hoặc Spreadsheet ID.")

    id_match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", raw)
    sheet_id = id_match.group(1) if id_match else raw

    gid_match = re.search(r"[#?&]gid=([0-9]+)", raw)
    gid = gid_match.group(1) if gid_match else "0"
    return sheet_id, gid


def build_gsheet_public_csv_url(sheet_url_or_id: str, worksheet_name: str = "") -> str:
    """Build direct CSV export URL for public ('Anyone with the link') Google Sheets."""
    sheet_id, gid = extract_gsheet_id_and_gid(sheet_url_or_id)
    if worksheet_name.strip():
        return (
            f"https://docs.google.com/spreadsheets/d/{sheet_id}"
            f"/gviz/tq?tqx=out:csv&sheet={quote_plus(worksheet_name.strip())}"
        )
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


def load_from_google_sheets(
    sheet_url_or_id: str,
    worksheet_name: str = "",
    service_account_file: str = "",
    timeout_seconds: int = 30,
) -> pd.DataFrame:
    """Load data from Google Sheets.

    - If `service_account_file` (or `GOOGLE_SERVICE_ACCOUNT_FILE` in `.env`) points to an existing JSON file,
      authenticates via `gspread` (works for both private and shared spreadsheets).
    - Otherwise fetches directly via the public CSV export endpoint (works for 'Anyone with the link' sheets).
    """
    sheet_id, _ = extract_gsheet_id_and_gid(sheet_url_or_id)
    sa_path_str = (service_account_file or settings.google_service_account_file or "").strip()

    if sa_path_str:
        sa_path = Path(sa_path_str)
        if not sa_path.is_absolute():
            sa_path = settings.resolve_path(sa_path_str)
        if not sa_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file Google Service Account JSON: {sa_path}")

        import gspread

        gc = gspread.service_account(filename=str(sa_path))
        sh = gc.open_by_key(sheet_id)
        ws = sh.worksheet(worksheet_name.strip()) if worksheet_name.strip() else sh.sheet1
        records = ws.get_all_records()
        df = pd.DataFrame(records)
        df.columns = [str(c).strip() for c in df.columns]
        return df

    # Public link CSV download
    csv_url = build_gsheet_public_csv_url(sheet_url_or_id, worksheet_name=worksheet_name)
    resp = requests.get(csv_url, timeout=timeout_seconds)
    if resp.status_code in (401, 403):
        raise PermissionError(
            "Google Sheet đang ở chế độ riêng tư (Private). Hãy bật 'Anyone with the link (Viewer)' "
            "HOẶC cấu hình `GOOGLE_SERVICE_ACCOUNT_FILE` trong file `.env` và chia sẻ sheet cho email Service Account."
        )
    resp.raise_for_status()

    content_type = (resp.headers.get("content-type") or "").lower()
    if "text/html" in content_type and "<html" in resp.text[:300].lower():
        raise PermissionError(
            "Google trả về trang đăng nhập HTML thay vì CSV — sheet có thể chưa bật chia sẻ công khai. "
            "Hãy chia sẻ công khai hoặc cấu hình `GOOGLE_SERVICE_ACCOUNT_FILE`."
        )

    df = pd.read_csv(io.StringIO(resp.text))
    df.columns = [str(c).strip() for c in df.columns]
    return df


def save_connector_snapshot(
    df: pd.DataFrame,
    dataset_name: str,
    source_type: str = "external",
    snapshot_dir: Path | None = None,
) -> Path:
    """Save an external DataFrame snapshot as UTF-8-SIG CSV for seamless downstream analysis & audit."""
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", dataset_name.strip()) or f"{source_type}_data"
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    folder = snapshot_dir or (settings.output_path / "_snapshots")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{safe_name}_{ts}.csv"
    df.to_csv(target, index=False, encoding="utf-8-sig")
    return target
