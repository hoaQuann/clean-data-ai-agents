"""Layer 1 Interface & Triggers: FastAPI REST API, SSE Streaming, Webhook Trigger, A2A AgentCard & Observability."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from evals.golden_eval_suite import run_golden_eval_suite
from src.agent.orchestrator import run_full_automated_pipeline
from src.config import settings
from src.core.llm_router import load_models_config
from src.core.observability import compute_observability_summary, read_recent_traces, trace_span
from src.graphs.analyst_workflow import get_analyst_workflow_graph
from src.protocols.a2a_server import build_agent_card, get_a2a_task_manager
from src.rag.knowledge_base import get_knowledge_base
from src.scheduler.morning_runner import run_morning_batch

app = FastAPI(
    title="AI Data Analyst & Power BI Agent Platform (6-Layer Architecture)",
    version="0.2.0",
    description=(
        "REST API, SSE Streaming, Event-Driven Webhooks, A2A Protocol (`/.well-known/agent.json`), "
        "Agentic Hybrid RAG, LangGraph Multi-Agent QA Critic Workflow, Guardrails & Observability."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class PipelineRunRequest(BaseModel):
    csv_path: str = Field(..., description="Đường dẫn tới file CSV đầu vào")
    output_dir: Optional[str] = None
    domain: str = ""
    use_llm: bool = False
    cap_outliers: bool = False
    auto_approve_hitl: bool = True
    cleaning_plan: Optional[Dict[str, Any]] = None


class WebhookTriggerRequest(BaseModel):
    event_type: str = Field(default="morning_batch", description="'morning_batch' hoặc 'csv_uploaded'")
    csv_path: Optional[str] = None
    domain: str = ""
    use_llm: bool = False


@app.get("/health")
def health() -> Dict[str, Any]:
    kb = get_knowledge_base()
    return {
        "status": "ok",
        "version": "0.2.0",
        "architecture": "6-Layer Universal Code-Based AI Agent Platform",
        "models_config": load_models_config().get("roles", {}),
        "rag_domains": kb.list_domains(),
        "observability": compute_observability_summary(limit=100),
    }


# ------------------------------------------------------------------
# Layer 5: A2A Protocol Discovery & JSON-RPC Endpoints
# ------------------------------------------------------------------
@app.get("/.well-known/agent.json")
def a2a_agent_card() -> Dict[str, Any]:
    return build_agent_card(settings.a2a_base_url)


@app.post("/a2a")
def a2a_jsonrpc_endpoint(payload: Dict[str, Any]) -> Dict[str, Any]:
    return get_a2a_task_manager().handle_jsonrpc(payload)


# ------------------------------------------------------------------
# Layer 1 & 2: Pipeline Execution (REST + SSE Streaming)
# ------------------------------------------------------------------
@app.post("/api/v1/pipeline/run")
def api_run_pipeline(req: PipelineRunRequest) -> Dict[str, Any]:
    if not Path(req.csv_path).exists():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy file CSV: {req.csv_path}")
    try:
        return run_full_automated_pipeline(
            csv_path=req.csv_path,
            output_dir=req.output_dir,
            use_llm=req.use_llm,
            cap_outliers=req.cap_outliers,
            cleaning_plan=req.cleaning_plan,
            domain=req.domain,
            auto_approve_hitl=req.auto_approve_hitl,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/v1/pipeline/stream")
def api_stream_pipeline(req: PipelineRunRequest) -> StreamingResponse:
    """Stream real-time LangGraph Multi-Agent node execution events via Server-Sent Events (SSE)."""
    if not Path(req.csv_path).exists():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy file CSV: {req.csv_path}")

    def _event_generator() -> Iterator[str]:
        wf = get_analyst_workflow_graph()
        initial_state = {
            "csv_path": str(Path(req.csv_path).resolve()),
            "output_dir": str(Path(req.output_dir).resolve()) if req.output_dir else "",
            "domain": req.domain,
            "use_llm": req.use_llm,
            "cap_outliers": req.cap_outliers,
            "cleaning_plan": req.cleaning_plan,
            "auto_approve_hitl": req.auto_approve_hitl,
            "qa_max_retries": settings.qa_max_retries,
        }
        yield f"event: started\ndata: {json.dumps({'csv_path': req.csv_path}, ensure_ascii=False)}\n\n"
        try:
            for chunk in wf.stream(initial_state, stream_mode="updates"):
                for node_name, node_out in chunk.items():
                    payload = {
                        "node": node_name,
                        "status": node_out.get("status", "running") if isinstance(node_out, dict) else "ok",
                        "qa_summary": (node_out.get("qa_report") or {}).get("summary", "") if isinstance(node_out, dict) else "",
                        "output_dir": node_out.get("output_dir", "") if isinstance(node_out, dict) else "",
                    }
                    yield f"event: node_update\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
            yield f"event: completed\ndata: {json.dumps({'status': 'done'}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"event: error\ndata: {json.dumps({'error': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(_event_generator(), media_type="text/event-stream")


# ------------------------------------------------------------------
# Layer 1: Event-Driven Webhook Trigger
# ------------------------------------------------------------------
@app.post("/api/v1/webhooks/trigger")
def api_webhook_trigger(
    req: WebhookTriggerRequest,
    x_webhook_secret: str = Header(default=""),
) -> Dict[str, Any]:
    if settings.webhook_secret and x_webhook_secret != settings.webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid X-Webhook-Secret header.")

    with trace_span("api:webhook_trigger", metadata={"event_type": req.event_type}):
        if req.event_type == "csv_uploaded" and req.csv_path:
            if not Path(req.csv_path).exists():
                raise HTTPException(status_code=404, detail=f"CSV không tồn tại: {req.csv_path}")
            res = run_full_automated_pipeline(
                csv_path=req.csv_path,
                domain=req.domain,
                use_llm=req.use_llm,
                auto_approve_hitl=True,
            )
            return {"event_type": req.event_type, "status": res.get("status"), "output_dir": res.get("output_dir"), "qa_report": res.get("qa_report")}

        batch = run_morning_batch(use_llm=req.use_llm, move_processed=True)
        return {"event_type": "morning_batch", "processed_count": len(batch), "results": batch}


# ------------------------------------------------------------------
# Layer 4: Agentic Hybrid RAG Search API
# ------------------------------------------------------------------
@app.get("/api/v1/rag/search")
def api_rag_search(
    q: str = Query(..., min_length=1),
    k: int = Query(default=4, ge=1, le=12),
    domain: str = Query(default=""),
    applies_to: str = Query(default=""),
    include_global: bool = Query(default=True),
) -> Dict[str, Any]:
    kb = get_knowledge_base()
    hits = kb.search(query=q, k=k, domain=domain, applies_to=applies_to, include_global=include_global)
    return {
        "query": q,
        "domain": domain or "all",
        "applies_to": applies_to or "all",
        "hits": [
            {
                "score": score,
                "metadata": doc.metadata,
                "content": doc.page_content,
            }
            for doc, score in hits
        ],
    }


# ------------------------------------------------------------------
# Layer 6: Observability & Automated Golden Evals
# ------------------------------------------------------------------
@app.get("/api/v1/observability/summary")
def api_observability_summary(limit: int = Query(default=200, ge=1, le=1000)) -> Dict[str, Any]:
    return compute_observability_summary(limit=limit)


@app.get("/api/v1/observability/traces")
def api_observability_traces(limit: int = Query(default=50, ge=1, le=300)) -> Dict[str, Any]:
    return {"traces": read_recent_traces(limit=limit)}


@app.post("/api/v1/evals/run")
def api_run_evals() -> Dict[str, Any]:
    return run_golden_eval_suite()
