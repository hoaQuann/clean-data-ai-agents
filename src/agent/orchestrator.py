"""LangGraph ReAct Agent with persistent SQLite checkpointer + End-to-End Automated Pipeline."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.prebuilt import create_react_agent

from src.agent.prompts import SYSTEM_PROMPT
from src.analytics.cleaner import clean_dataframe
from src.analytics.eda_charts import generate_eda_charts
from src.analytics.profiler import (
    build_data_dictionary,
    build_feature_groups,
    profile_dataframe,
)
from src.analytics.report_exporter import export_full_report
from src.analytics.star_schema import build_star_schema
from src.config import settings
from src.llm.factory import get_fast_llm
from src.memory.store import get_langgraph_checkpoint_db_path, get_memory_manager
from src.rag.knowledge_base import get_knowledge_base
from src.tools.agent_tools import AnalysisWorkspaceContext, build_agent_tools


def run_full_automated_pipeline(
    csv_path: str | Path,
    output_dir: str | Path | None = None,
    use_llm: bool = True,
    cap_outliers: bool = False,
) -> Dict[str, Any]:
    """Run the complete end-to-end automated pipeline on a CSV file:
    1. Load & Profile raw CSV (.info(), .describe(), .describe('O'), nulls, duplicates, outliers)
    2. Clean data & save cleaned_data.csv
    3. Build Power BI Data Dictionary (4 required columns)
    4. Group columns semantically for EDA
    5. Build Star Schema (mandatory DimDate 8 cols + auto Dim/Fact + Model Relationship 7 cols)
    6. Validate Star Schema with DuckDB SQL JOIN check
    7. Generate 5 Python EDA Charts (Heatmap, Bar, Line, Boxplot, Combo Bar+Line)
    8. Export Markdown + Self-Contained HTML (embedded PNGs) + Styled Power BI Excel workbook.
    """
    # Ensure RAG Knowledge Base is indexed and ready
    kb_status = get_knowledge_base().build_index(force=False)

    ctx = AnalysisWorkspaceContext()
    raw_df = ctx.load_dataset(csv_path, output_dir=output_dir)

    # 1. Profile raw
    ctx.profile_raw = profile_dataframe(raw_df, dataset_name=ctx.dataset_name)

    # 2. Clean
    cleaned_csv = ctx.output_dir / "cleaned_data.csv"
    cleaned_df, cleaning_report = clean_dataframe(
        raw_df,
        cap_outliers=cap_outliers,
        output_csv_path=cleaned_csv,
    )
    ctx.cleaned_df = cleaned_df
    ctx.cleaning_report = cleaning_report
    ctx.profile_clean = profile_dataframe(cleaned_df, dataset_name=ctx.dataset_name)
    ctx.sql_engine.register_dataframe("cleaned_data", cleaned_df, source_label=str(cleaned_csv))

    # 3. Data Dictionary (Power BI)
    ctx.data_dictionary = build_data_dictionary(
        cleaned_df, dataset_name=ctx.dataset_name, use_llm=use_llm
    )

    # 4. Feature Grouping
    ctx.feature_groups = build_feature_groups(
        cleaned_df,
        data_dictionary=ctx.data_dictionary,
        dataset_name=ctx.dataset_name,
        use_llm=use_llm,
    )

    # 5. Star Schema + Mandatory DimDate + Model Relationship
    dim_fact_dir = ctx.output_dir / "dim_fact"
    ctx.star_schema = build_star_schema(
        df=cleaned_df,
        dataset_name=ctx.dataset_name,
        output_dir=dim_fact_dir,
        use_llm=use_llm,
    )
    registered_tables = ctx.sql_engine.register_star_schema_dir(dim_fact_dir)

    # 6. SQL Referential Validation via DuckDB
    fact_name = ctx.star_schema["fact_table"]
    sql_validation: Dict[str, Any] = {"registered_tables": registered_tables}
    try:
        cnt_res = ctx.sql_engine.execute_query(
            f"SELECT COUNT(*) AS fact_rows FROM {fact_name}"
        )
        sql_validation["fact_row_check"] = cnt_res["rows"]
        # Validate DimDate join if an active date relationship exists
        active_date_rels = [
            r
            for r in ctx.star_schema["relationships"]
            if r["Dimension"] == "DimDate" and r["Status / direction"].startswith("Active")
        ]
        if active_date_rels:
            fk = active_date_rels[0]["Many-side key"]
            join_res = ctx.sql_engine.execute_query(
                f'SELECT d.YearMonth, COUNT(*) AS records '
                f'FROM {fact_name} f '
                f'LEFT JOIN DimDate d ON CAST(f."{fk}" AS VARCHAR) = CAST(d.Date AS VARCHAR) '
                f'GROUP BY d.YearMonth, d.YearMonthSort '
                f'ORDER BY d.YearMonthSort LIMIT 12'
            )
            sql_validation["dimdate_join_preview"] = join_res["rows"]
    except Exception as exc:
        sql_validation["warning"] = str(exc)

    # 7. Generate 5 Python EDA Charts
    ctx.charts = generate_eda_charts(
        df=cleaned_df,
        output_dir=ctx.output_dir / "charts",
        dataset_name=ctx.dataset_name,
    )

    # 8. Export Full Report Package (MD + HTML + Excel)
    ctx.exported_report = export_full_report(
        output_dir=ctx.output_dir,
        dataset_name=ctx.dataset_name,
        profile_raw=ctx.profile_raw,
        profile_clean=ctx.profile_clean,
        cleaning_report=ctx.cleaning_report,
        data_dictionary=ctx.data_dictionary,
        feature_groups=ctx.feature_groups,
        star_schema=ctx.star_schema,
        charts=ctx.charts,
        use_llm_insights=use_llm,
    )

    # Record run summary in long-term memory for cross-session awareness
    get_memory_manager().save_memory(
        content=(
            f"Đã chạy pipeline hoàn chỉnh cho `{ctx.dataset_name}`: "
            f"{cleaning_report['rows_after']} dòng sạch, Fact `{fact_name}`, "
            f"{len(ctx.charts)} biểu đồ EDA, xuất báo cáo tại {ctx.output_dir}."
        ),
        category="pipeline_run",
        dataset_scope=ctx.dataset_name,
    )

    return {
        "dataset_name": ctx.dataset_name,
        "output_dir": str(ctx.output_dir),
        "kb_status": kb_status,
        "profile_raw": ctx.profile_raw,
        "profile_clean": ctx.profile_clean,
        "cleaning_report": ctx.cleaning_report,
        "data_dictionary": ctx.data_dictionary,
        "feature_groups": ctx.feature_groups,
        "star_schema": ctx.star_schema,
        "sql_validation": sql_validation,
        "charts": ctx.charts,
        "exported_report": ctx.exported_report,
    }


class DataAnalystAgent:
    """Conversational LangChain + LangGraph AI Agent with persistent SQLite history & RAG."""

    def __init__(self, session_id: str, csv_path: str | Path | None = None) -> None:
        self.session_id = session_id
        self.memory_manager = get_memory_manager()
        self.memory_manager.ensure_session(session_id)

        # Ensure RAG KB index is ready
        get_knowledge_base().build_index(force=False)

        self.ctx = AnalysisWorkspaceContext()
        if csv_path:
            self.attach_csv(csv_path)

        self.tools = build_agent_tools(self.ctx)
        self._conn = sqlite3.connect(str(get_langgraph_checkpoint_db_path()), check_same_thread=False)
        self._checkpointer = SqliteSaver(self._conn)
        self._agent = None

    def attach_csv(self, csv_path: str | Path) -> str:
        self.ctx.load_dataset(csv_path)
        self.memory_manager.update_session(
            self.session_id,
            active_dataset=str(Path(csv_path).resolve()),
        )
        return self.ctx.dataset_name

    def _ensure_agent(self):
        if self._agent is None:
            llm = get_fast_llm()
            self._agent = create_react_agent(
                model=llm,
                tools=self.tools,
                prompt=SYSTEM_PROMPT,
                checkpointer=self._checkpointer,
            )
        return self._agent

    def chat(self, user_message: str) -> Dict[str, Any]:
        """Send a user turn to the LangGraph agent, persisting history and capturing tool calls & charts."""
        agent = self._ensure_agent()
        self.ctx.latest_turn_charts = []

        # Build contextual hint if a dataset is currently attached
        contextual_prefix = ""
        if self.ctx.raw_csv_path:
            tables_list = ", ".join(self.ctx.sql_engine.list_tables().keys())
            contextual_prefix = (
                f"[Ngữ cảnh phiên làm việc — Dataset đang mở: `{self.ctx.dataset_name}` "
                f"| File: `{self.ctx.raw_csv_path}` | Output: `{self.ctx.output_dir}` "
                f"| Bảng SQL sẵn có: {tables_list}]\n\n"
            )

        self.memory_manager.add_message(self.session_id, role="user", content=user_message)

        config = {"configurable": {"thread_id": self.session_id}}
        result = agent.invoke(
            {"messages": [HumanMessage(content=contextual_prefix + user_message)]},
            config=config,
        )

        all_messages = result.get("messages", [])

        # Extract tool calls and final answer from this latest turn
        tool_trace: List[Dict[str, Any]] = []
        last_human_idx = -1
        for idx, msg in enumerate(all_messages):
            if isinstance(msg, HumanMessage):
                last_human_idx = idx

        turn_messages = all_messages[last_human_idx + 1 :] if last_human_idx >= 0 else all_messages
        final_text = ""

        for msg in turn_messages:
            if isinstance(msg, AIMessage):
                if getattr(msg, "tool_calls", None):
                    for tc in msg.tool_calls:
                        tool_trace.append(
                            {
                                "tool": tc.get("name", ""),
                                "args": tc.get("args", {}),
                            }
                        )
                content = msg.content
                if isinstance(content, list):
                    text_parts = [
                        p.get("text", "") if isinstance(p, dict) else str(p) for p in content
                    ]
                    candidate = "\n".join(t for t in text_parts if t).strip()
                else:
                    candidate = str(content or "").strip()
                if candidate:
                    final_text = candidate
            elif isinstance(msg, ToolMessage):
                if tool_trace:
                    preview = str(msg.content)
                    tool_trace[-1]["output_preview"] = preview[:600] + ("..." if len(preview) > 600 else "")

        if not final_text:
            final_text = "Đã hoàn tất xử lý yêu cầu."

        charts_this_turn = list(dict.fromkeys(self.ctx.latest_turn_charts))
        self.memory_manager.add_message(
            self.session_id,
            role="assistant",
            content=final_text,
            tool_calls=tool_trace,
            charts=charts_this_turn,
        )

        # Auto-title session on first turn
        msgs = self.memory_manager.get_messages(self.session_id, limit=5)
        if len(msgs) <= 2:
            short_title = (self.ctx.dataset_name + ": " if self.ctx.dataset_name else "") + user_message[:45]
            self.memory_manager.update_session(self.session_id, title=short_title)

        return {
            "session_id": self.session_id,
            "response": final_text,
            "tool_calls": tool_trace,
            "charts": charts_this_turn,
            "output_dir": str(self.ctx.output_dir),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
