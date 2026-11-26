"""Layer 2 Shared State Schema & QA Critic Models for LangGraph Multi-Agent Workflow."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict
from pydantic import BaseModel, Field


class QACheckItem(BaseModel):
    code: str
    criterion: str
    passed: bool
    details: str
    severity: str = "critical"  # critical | warning


class QAReviewReport(BaseModel):
    passed: bool
    score_pct: float = 100.0
    attempt_no: int = 1
    checks: List[QACheckItem] = Field(default_factory=list)
    failed_codes: List[str] = Field(default_factory=list)
    vision_reviews: List[Dict[str, str]] = Field(default_factory=list)
    summary: str = ""


class AnalystWorkflowState(TypedDict, total=False):
    """Shared state passed across Boss -> Specialists <-> QA Critic LangGraph StateGraph."""

    # Inputs & routing
    csv_path: str
    dataset_name: str
    output_dir: str
    domain: str
    use_llm: bool
    cap_outliers: bool
    cleaning_plan: Optional[Dict[str, Any]]
    auto_approve_hitl: bool
    trace_id: str

    # Boss planning
    plan_steps: List[str]
    kb_status: Dict[str, Any]

    # Specialist artifacts
    dedup_summary: Dict[str, Any]
    cleaning_proposal: Dict[str, Any]
    profile_raw: Dict[str, Any]
    profile_clean: Dict[str, Any]
    cleaning_report: Dict[str, Any]
    data_dictionary: List[Dict[str, str]]
    feature_groups: List[Dict[str, Any]]
    star_schema: Dict[str, Any]
    sql_validation: Dict[str, Any]
    kpi_report: Dict[str, Any]
    charts: List[Dict[str, Any]]
    exported_report: Dict[str, Any]

    # QA / Critic Loop controls (max_retries bounded)
    qa_attempts: int
    qa_max_retries: int
    qa_report: Dict[str, Any]
    qa_needs_repair: bool
    status: str  # running | input_required | completed | failed
    error: str
