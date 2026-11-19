"""DuckDB SQL analytics engine for querying raw CSVs, cleaned datasets, and Star Schema tables."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List

import duckdb
import pandas as pd

FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(DROP|DELETE|TRUNCATE|ALTER|INSERT|UPDATE|COPY|ATTACH|DETACH|INSTALL|LOAD)\b",
    re.IGNORECASE,
)


class SQLAnalyticsEngine:
    """In-process DuckDB SQL engine bound to active datasets and Star Schema CSVs."""

    def __init__(self) -> None:
        self.conn = duckdb.connect(database=":memory:")
        self.registered_tables: Dict[str, str] = {}

    @staticmethod
    def _safe_table_name(name: str) -> str:
        cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name.strip())
        if not cleaned or cleaned[0].isdigit():
            cleaned = f"t_{cleaned}"
        return cleaned

    def register_dataframe(self, table_name: str, df: pd.DataFrame, source_label: str = "memory") -> str:
        safe_name = self._safe_table_name(table_name)
        self.conn.register(safe_name, df)
        self.registered_tables[safe_name] = source_label
        return safe_name

    def register_csv(self, table_name: str, csv_path: str | Path) -> str:
        path = Path(csv_path).resolve()
        if not path.exists():
            raise FileNotFoundError(f"Không tìm thấy CSV: {path}")
        safe_name = self._safe_table_name(table_name)
        posix_path = path.as_posix().replace("'", "''")
        self.conn.execute(
            f"CREATE OR REPLACE VIEW {safe_name} AS SELECT * FROM read_csv_auto('{posix_path}', header=true)"
        )
        self.registered_tables[safe_name] = str(path)
        return safe_name

    def register_star_schema_dir(self, dim_fact_dir: str | Path) -> List[str]:
        directory = Path(dim_fact_dir)
        loaded: List[str] = []
        if not directory.exists():
            return loaded
        for csv_file in sorted(directory.glob("*.csv")):
            tname = self.register_csv(csv_file.stem, csv_file)
            loaded.append(tname)
        return loaded

    def list_tables(self) -> Dict[str, str]:
        return dict(self.registered_tables)

    def execute_query(self, sql: str, max_rows: int = 100) -> Dict[str, Any]:
        """Run a read-only analytical SQL query and return preview records + Markdown table."""
        query = sql.strip().rstrip(";")
        if not query:
            raise ValueError("Câu lệnh SQL đang rỗng.")
        if FORBIDDEN_SQL_PATTERN.search(query):
            raise ValueError("Chỉ cho phép truy vấn đọc (SELECT / WITH / DESCRIBE / SHOW) trong SQL tool.")

        rel = self.conn.execute(query)
        result_df = rel.df()
        total_rows = len(result_df)
        preview_df = result_df.head(max_rows)

        return {
            "row_count": total_rows,
            "columns": preview_df.columns.tolist(),
            "rows": preview_df.to_dict(orient="records"),
            "markdown": preview_df.to_markdown(index=False) if len(preview_df) > 0 else "_(0 dòng kết quả)_",
            "truncated": total_rows > max_rows,
        }
