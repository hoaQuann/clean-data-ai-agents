"""Layer 2 Multi-Agent LangGraph StateGraph:
Boss/Router -> Specialist (Profile/Dedup) -> [HITL Pause Option] -> Specialist (Clean)
-> Specialist (Power BI Star Schema + SQL + KPI) -> Specialist (EDA Charts + Report)
-> QA / Critic Agent <-> Reflection Repair Loop (bounded by `qa_max_retries`).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from langgraph.graph import END, START, StateGraph

from src.agent.qa_critic import run_qa_critic_review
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
from src.analytics.report_exporter import export_full_report
from src.analytics.sql_engine import SQLAnalyticsEngine
from src.analytics.star_schema import build_star_schema
from src.config import settings
from src.core.observability import trace_span
from src.core.state import AnalystWorkflowState
from src.memory.store import get_memory_manager
from src.rag.knowledge_base import get_knowledge_base


def build_analyst_state_graph():
    """Compile the Multi-Agent LangGraph StateGraph with Boss, Specialists, HITL branch, and QA Critic loop."""

    def boss_planner_node(state: AnalystWorkflowState) -> Dict[str, Any]:
        trace_id = state.get("trace_id") or uuid.uuid4().hex[:12]
        csv_path = Path(state["csv_path"]).resolve()
        dataset_name = state.get("dataset_name") or csv_path.stem
        out_dir_str = state.get("output_dir") or str(
            (settings.output_path / f"{dataset_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}").resolve()
        )
        Path(out_dir_str).mkdir(parents=True, exist_ok=True)

        with trace_span("node:boss_planner", trace_id=trace_id, metadata={"dataset": dataset_name}):
            kb_status = get_knowledge_base().build_index(force=False)

        return {
            "trace_id": trace_id,
            "csv_path": str(csv_path),
            "dataset_name": dataset_name,
            "output_dir": out_dir_str,
            "kb_status": kb_status,
            "qa_attempts": 0,
            "qa_max_retries": int(state.get("qa_max_retries") or settings.qa_max_retries),
            "plan_steps": [
                "1. Auto Pre-Dedup + Profiling (.info/.describe/.describe('O'))",
                "2. Business-Aware Cleaning & Attention_Tag",
                "3. Power BI Data Dictionary, Feature Groups, Star Schema (DimDate) & DuckDB Validation",
                "4. RAG + AI KPI Discovery & Derived KPI Formulas",
                "5. Monochrome Python EDA Charts & Multi-Format Reports (.docx/.html/.md/.xlsx)",
                "6. QA / Critic Verification Loop (max_retries=3)",
            ],
            "status": "running",
        }

    def specialist_profile_node(state: AnalystWorkflowState) -> Dict[str, Any]:
        trace_id = state["trace_id"]
        with trace_span("node:specialist_profile_dedup", trace_id=trace_id, metadata={"dataset": state["dataset_name"]}):
            raw_df = load_csv_robust(state["csv_path"])
            _, dedup_summary = deduplicate_exact_structure(raw_df)
            profile_raw = profile_dataframe(raw_df, dataset_name=state["dataset_name"], auto_deduplicate=True)
            proposal = diagnose_and_propose_cleaning_plan(raw_df, dataset_name=state["dataset_name"])

        needs_hitl = (not state.get("auto_approve_hitl", True)) and (state.get("cleaning_plan") is None)
        return {
            "dedup_summary": dedup_summary,
            "profile_raw": profile_raw,
            "cleaning_proposal": proposal,
            "status": "input_required" if needs_hitl else "running",
        }

    def route_after_profile(state: AnalystWorkflowState) -> str:
        if state.get("status") == "input_required":
            return END
        return "specialist_clean"

    def specialist_clean_node(state: AnalystWorkflowState) -> Dict[str, Any]:
        trace_id = state["trace_id"]
        out_dir = Path(state["output_dir"])
        with trace_span("node:specialist_clean", trace_id=trace_id, metadata={"dataset": state["dataset_name"]}):
            raw_df = load_csv_robust(state["csv_path"])
            cleaned_csv = out_dir / "cleaned_data.csv"
            cleaned_df, cleaning_report = clean_dataframe(
                raw_df,
                cap_outliers=bool(state.get("cap_outliers", False)),
                cleaning_plan=state.get("cleaning_plan"),
                output_csv_path=cleaned_csv,
            )
            profile_clean = profile_dataframe(cleaned_df, dataset_name=state["dataset_name"], auto_deduplicate=False)

        return {
            "cleaning_report": cleaning_report,
            "profile_clean": profile_clean,
        }

    def specialist_model_kpi_node(state: AnalystWorkflowState) -> Dict[str, Any]:
        trace_id = state["trace_id"]
        out_dir = Path(state["output_dir"])
        use_llm = bool(state.get("use_llm", True))
        domain = state.get("domain", "")
        cleaned_csv = Path(state["cleaning_report"]["cleaned_csv_path"])

        with trace_span("node:specialist_model_and_kpi", trace_id=trace_id, metadata={"dataset": state["dataset_name"]}):
            cleaned_df = load_csv_robust(cleaned_csv)
            data_dictionary = build_data_dictionary(cleaned_df, dataset_name=state["dataset_name"], use_llm=use_llm)
            feature_groups = build_feature_groups(
                cleaned_df,
                data_dictionary=data_dictionary,
                dataset_name=state["dataset_name"],
                use_llm=use_llm,
            )
            dim_fact_dir = out_dir / "dim_fact"
            star_schema = build_star_schema(
                df=cleaned_df,
                dataset_name=state["dataset_name"],
                output_dir=dim_fact_dir,
                use_llm=use_llm,
            )

            # DuckDB SQL referential validation
            sql_engine = SQLAnalyticsEngine()
            sql_engine.register_dataframe("cleaned_data", cleaned_df, source_label=str(cleaned_csv))
            registered_tables = sql_engine.register_star_schema_dir(dim_fact_dir)
            fact_name = star_schema["fact_table"]
            sql_validation: Dict[str, Any] = {"registered_tables": registered_tables}
            try:
                cnt_res = sql_engine.execute_query(f"SELECT COUNT(*) AS fact_rows FROM {fact_name}")
                sql_validation["fact_row_check"] = cnt_res["rows"]
                active_date_rels = [
                    r
                    for r in star_schema["relationships"]
                    if r["Dimension"] == "DimDate" and r["Status / direction"].startswith("Active")
                ]
                if active_date_rels:
                    fk = active_date_rels[0]["Many-side key"]
                    join_res = sql_engine.execute_query(
                        f'SELECT d.YearMonth, COUNT(*) AS records '
                        f'FROM {fact_name} f '
                        f'LEFT JOIN DimDate d ON CAST(f."{fk}" AS VARCHAR) = CAST(d.Date AS VARCHAR) '
                        f'GROUP BY d.YearMonth, d.YearMonthSort ORDER BY d.YearMonthSort LIMIT 12'
                    )
                    sql_validation["dimdate_join_preview"] = join_res["rows"]
            except Exception as exc:
                sql_validation["warning"] = str(exc)

            kpi_report = extract_and_recommend_kpis(
                df=cleaned_df,
                dataset_name=state["dataset_name"],
                data_dictionary=data_dictionary,
                domain=domain,
                use_llm=use_llm,
            )

        return {
            "data_dictionary": data_dictionary,
            "feature_groups": feature_groups,
            "star_schema": star_schema,
            "sql_validation": sql_validation,
            "kpi_report": kpi_report,
        }

    def specialist_eda_report_node(state: AnalystWorkflowState) -> Dict[str, Any]:
        trace_id = state["trace_id"]
        out_dir = Path(state["output_dir"])
        use_llm = bool(state.get("use_llm", True))
        cleaned_csv = Path(state["cleaning_report"]["cleaned_csv_path"])

        with trace_span("node:specialist_eda_and_report", trace_id=trace_id, metadata={"dataset": state["dataset_name"]}):
            cleaned_df = load_csv_robust(cleaned_csv)
            charts = generate_eda_charts(
                df=cleaned_df,
                output_dir=out_dir / "charts",
                dataset_name=state["dataset_name"],
            )
            exported = export_full_report(
                output_dir=out_dir,
                dataset_name=state["dataset_name"],
                profile_raw=state["profile_raw"],
                profile_clean=state["profile_clean"],
                cleaning_report=state["cleaning_report"],
                data_dictionary=state["data_dictionary"],
                feature_groups=state["feature_groups"],
                star_schema=state["star_schema"],
                charts=charts,
                use_llm_insights=use_llm,
                kpi_report=state["kpi_report"],
            )

        return {
            "charts": charts,
            "exported_report": exported,
        }

    def qa_critic_node(state: AnalystWorkflowState) -> Dict[str, Any]:
        trace_id = state["trace_id"]
        attempt_no = int(state.get("qa_attempts", 0)) + 1
        max_retries = int(state.get("qa_max_retries", settings.qa_max_retries))

        with trace_span("node:qa_critic", trace_id=trace_id, metadata={"attempt": attempt_no}):
            qa_obj = run_qa_critic_review(
                cleaning_report=state["cleaning_report"],
                data_dictionary=state["data_dictionary"],
                star_schema=state["star_schema"],
                kpi_report=state["kpi_report"],
                charts=state["charts"],
                exported_report=state["exported_report"],
                attempt_no=attempt_no,
                enable_vision_qa=bool(state.get("use_llm", False)),
            )

        needs_repair = (not qa_obj.passed) and (attempt_no < max_retries)
        final_status = "running" if needs_repair else ("completed" if qa_obj.passed else "completed_with_warnings")

        if not needs_repair:
            get_memory_manager().save_memory(
                content=(
                    f"Multi-Agent Pipeline hoàn tất cho `{state['dataset_name']}`: "
                    f"{state['cleaning_report']['rows_after']} dòng sạch, Fact `{state['star_schema']['fact_table']}`, "
                    f"{len(state['charts'])} biểu đồ EDA, QA Critic {qa_obj.score_pct}% ({qa_obj.summary})."
                ),
                category="pipeline_run",
                dataset_scope=state["dataset_name"],
            )

        return {
            "qa_attempts": attempt_no,
            "qa_report": qa_obj.model_dump(),
            "qa_needs_repair": needs_repair,
            "status": final_status,
        }

    def route_after_qa(state: AnalystWorkflowState) -> str:
        if state.get("qa_needs_repair"):
            return "specialist_eda_and_report"
        return END

    graph = StateGraph(AnalystWorkflowState)
    graph.add_node("boss_planner", boss_planner_node)
    graph.add_node("specialist_profile_dedup", specialist_profile_node)
    graph.add_node("specialist_clean", specialist_clean_node)
    graph.add_node("specialist_model_and_kpi", specialist_model_kpi_node)
    graph.add_node("specialist_eda_and_report", specialist_eda_report_node)
    graph.add_node("qa_critic", qa_critic_node)

    graph.add_edge(START, "boss_planner")
    graph.add_edge("boss_planner", "specialist_profile_dedup")
    graph.add_conditional_edges(
        "specialist_profile_dedup",
        route_after_profile,
        {"specialist_clean": "specialist_clean", END: END},
    )
    graph.add_edge("specialist_clean", "specialist_model_and_kpi")
    graph.add_edge("specialist_model_and_kpi", "specialist_eda_and_report")
    graph.add_edge("specialist_eda_and_report", "qa_critic")
    graph.add_conditional_edges(
        "qa_critic",
        route_after_qa,
        {"specialist_eda_and_report": "specialist_eda_and_report", END: END},
    )
    return graph.compile()


_compiled_graph = None


def get_analyst_workflow_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_analyst_state_graph()
    return _compiled_graph
