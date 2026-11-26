"""Layer 5 A2A (Agent2Agent Protocol) Server: AgentCard (`/.well-known/agent.json`) & JSON-RPC Task Lifecycle."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from src.agent.orchestrator import run_full_automated_pipeline
from src.config import settings
from src.core.guardrails import check_prompt_injection
from src.core.observability import trace_span


def build_agent_card(base_url: str | None = None) -> Dict[str, Any]:
    """Return standard A2A AgentCard published at `/.well-known/agent.json`."""
    url = (base_url or settings.a2a_base_url).rstrip("/")
    return {
        "name": "AI Data Analyst & Power BI Modeling Agent",
        "description": (
            "Multi-Agent AI platform (LangGraph + Google Gemini + Hybrid RAG + DuckDB) for "
            "business-aware CSV/SQL/Google Sheets cleaning (HITL), Power BI Data Dictionary & Star Schema "
            "(mandatory 8-col DimDate + 7-col Model Relationship), RAG+AI KPI Discovery, Monochrome EDA Charts, "
            "and Multi-Format Executive Reports (.docx/.html/.md/.xlsx) verified by a QA Critic Agent."
        ),
        "url": f"{url}/a2a",
        "version": "0.2.0",
        "protocolVersion": "0.2.5",
        "provider": {
            "organization": "AI Data Analyst Platform",
            "url": url,
        },
        "capabilities": {
            "streaming": True,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "defaultInputModes": ["text/plain", "application/json"],
        "defaultOutputModes": ["application/json", "text/markdown", "text/html"],
        "skills": [
            {
                "id": "auto_dedup_and_hitl_cleaning",
                "name": "Auto Pre-Deduplication & Business-Aware Cleaning (HITL)",
                "description": "Removes 100% duplicate columns/rows, diagnoses nulls/outliers/typos, tags money/KPI anomalies in Attention_Tag.",
                "tags": ["cleaning", "hitl", "outliers", "attention_tag"],
            },
            {
                "id": "powerbi_star_schema",
                "name": "Power BI Data Dictionary & Star Schema Modeling",
                "description": "Builds 4-col Power BI Data Dictionary, mandatory 8-col DimDate, Dim/Fact CSVs, and 7-col Model Relationship.",
                "tags": ["powerbi", "star_schema", "dimdate", "data_dictionary"],
            },
            {
                "id": "kpi_discovery_and_eda_reports",
                "name": "RAG+AI KPI Discovery, Python EDA Charts & Executive Reports",
                "description": "Extracts core & derived KPIs with DAX/SQL formulas, renders 5 monochrome charts, exports .docx/.html/.md/.xlsx.",
                "tags": ["kpi", "dax", "eda", "docx", "adelaide"],
            },
            {
                "id": "hybrid_rag_knowledge_base",
                "name": "Agentic Hybrid RAG Knowledge Base",
                "description": "Hybrid BM25 + Vector (RRF) search with hard YAML/domain filtering over .md/.txt/.docx/.pdf.",
                "tags": ["rag", "hybrid_search", "bm25", "domain_filter"],
            },
        ],
    }


class A2ATaskManager:
    """In-memory A2A JSON-RPC Task lifecycle manager (`submitted -> working -> input-required | completed | failed`)."""

    def __init__(self) -> None:
        self._tasks: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _transition(self, task: Dict[str, Any], state: str, message: str = "") -> None:
        ts = self._now_iso()
        task["status"] = {"state": state, "message": message, "timestamp": ts}
        task["history"].append({"state": state, "message": message, "timestamp": ts})

    def get_task(self, task_id: str) -> Dict[str, Any]:
        if task_id not in self._tasks:
            raise KeyError(f"A2A task not found: {task_id}")
        return self._tasks[task_id]

    def list_tasks(self) -> List[Dict[str, Any]]:
        return list(self._tasks.values())

    def cancel_task(self, task_id: str) -> Dict[str, Any]:
        task = self.get_task(task_id)
        self._transition(task, "canceled", "Task canceled by caller.")
        return task

    def send_task(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Handle A2A `tasks/send` request.

        Accepts `params = {"id": optional, "message": {"role": "user", "parts": [...]}, "metadata": {"csv_path": ..., "domain": ..., "auto_approve_hitl": True, "use_llm": False}}`.
        """
        task_id = str(params.get("id") or f"a2a_{uuid.uuid4().hex[:10]}")
        metadata = params.get("metadata") or {}
        message = params.get("message") or {}
        parts = message.get("parts") or []
        text_input = " ".join(
            str(p.get("text", "")) for p in parts if isinstance(p, dict) and p.get("type") == "text"
        ).strip()

        task: Dict[str, Any] = {
            "id": task_id,
            "sessionId": str(params.get("sessionId") or task_id),
            "status": {},
            "history": [],
            "artifacts": [],
        }
        self._tasks[task_id] = task
        self._transition(task, "submitted", "Task accepted by AI Data Analyst Agent.")

        guard = check_prompt_injection(text_input)
        if not guard.allowed:
            self._transition(task, "failed", guard.reason)
            return task

        csv_path = str(metadata.get("csv_path") or "").strip()
        if not csv_path or not Path(csv_path).exists():
            self._transition(
                task,
                "input-required",
                "Vui lòng cung cấp `metadata.csv_path` hợp lệ (hoặc gọi endpoint `/api/v1/pipeline/run`) để chạy phân tích.",
            )
            return task

        self._transition(task, "working", f"Đang chạy Multi-Agent LangGraph Workflow cho `{Path(csv_path).name}`...")
        with trace_span("a2a:tasks/send", session_id=task["sessionId"], metadata={"task_id": task_id}):
            try:
                res = run_full_automated_pipeline(
                    csv_path=csv_path,
                    domain=str(metadata.get("domain", "")),
                    use_llm=bool(metadata.get("use_llm", False)),
                    cap_outliers=bool(metadata.get("cap_outliers", False)),
                    cleaning_plan=metadata.get("cleaning_plan"),
                    auto_approve_hitl=bool(metadata.get("auto_approve_hitl", True)),
                )
                if res.get("status") == "input_required":
                    task["artifacts"].append(
                        {
                            "name": "cleaning_proposal",
                            "parts": [{"type": "data", "data": res.get("cleaning_proposal", {})}],
                        }
                    )
                    self._transition(task, "input-required", "Chờ Data Analyst duyệt bảng đề xuất làm sạch (HITL).")
                else:
                    task["artifacts"].append(
                        {
                            "name": "analysis_deliverables",
                            "parts": [
                                {
                                    "type": "data",
                                    "data": {
                                        "dataset_name": res.get("dataset_name"),
                                        "output_dir": res.get("output_dir"),
                                        "exported_report": res.get("exported_report"),
                                        "qa_report": res.get("qa_report"),
                                        "kpi_count": len((res.get("kpi_report") or {}).get("core_kpis", [])),
                                        "charts_count": len(res.get("charts", [])),
                                    },
                                }
                            ],
                        }
                    )
                    self._transition(task, "completed", (res.get("qa_report") or {}).get("summary", "Hoàn tất phân tích."))
            except Exception as exc:
                self._transition(task, "failed", f"{type(exc).__name__}: {exc}")
        return task

    def handle_jsonrpc(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        req_id = payload.get("id")
        method = str(payload.get("method", ""))
        params = payload.get("params") or {}
        try:
            if method == "tasks/send":
                res = self.send_task(params)
            elif method == "tasks/get":
                res = self.get_task(str(params.get("id", "")))
            elif method == "tasks/cancel":
                res = self.cancel_task(str(params.get("id", "")))
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
            return {"jsonrpc": "2.0", "id": req_id, "result": res}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32000, "message": f"{type(exc).__name__}: {exc}"}}


_a2a_singleton: A2ATaskManager | None = None


def get_a2a_task_manager() -> A2ATaskManager:
    global _a2a_singleton
    if _a2a_singleton is None:
        _a2a_singleton = A2ATaskManager()
    return _a2a_singleton
