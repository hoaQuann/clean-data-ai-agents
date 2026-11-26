"""Layer 6 Observability: Structured JSONL tracing, latency & token telemetry (Langfuse/LangSmith compatible)."""

from __future__ import annotations

import contextlib
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from src.config import settings
from src.core.guardrails import estimate_tokens


def _trace_file() -> Path:
    settings.traces_path.mkdir(parents=True, exist_ok=True)
    return settings.traces_path / "agent_traces.jsonl"


def record_trace_event(
    span_name: str,
    status: str = "ok",
    latency_ms: float = 0.0,
    session_id: str = "",
    trace_id: str = "",
    model_used: str = "",
    tokens_est: int = 0,
    error: str = "",
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Append a structured observability span event to `data/traces/agent_traces.jsonl`."""
    event = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "trace_id": trace_id or uuid.uuid4().hex[:12],
        "session_id": session_id,
        "span_name": span_name,
        "status": status,
        "latency_ms": round(float(latency_ms), 2),
        "model_used": model_used,
        "tokens_est": int(tokens_est),
        "error": error[:400] if error else "",
        "metadata": metadata or {},
    }
    try:
        with _trace_file().open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass
    return event


@contextlib.contextmanager
def trace_span(
    span_name: str,
    session_id: str = "",
    trace_id: str = "",
    model_used: str = "",
    metadata: Optional[Dict[str, Any]] = None,
) -> Iterator[Dict[str, Any]]:
    """Context manager measuring execution time, capturing errors and writing trace span."""
    tid = trace_id or uuid.uuid4().hex[:12]
    ctx_box: Dict[str, Any] = {
        "trace_id": tid,
        "model_used": model_used,
        "tokens_est": 0,
        "metadata": dict(metadata or {}),
    }
    t0 = time.perf_counter()
    try:
        yield ctx_box
        elapsed = (time.perf_counter() - t0) * 1000.0
        record_trace_event(
            span_name=span_name,
            status="ok",
            latency_ms=elapsed,
            session_id=session_id,
            trace_id=tid,
            model_used=str(ctx_box.get("model_used", model_used)),
            tokens_est=int(ctx_box.get("tokens_est", 0)),
            metadata=ctx_box.get("metadata"),
        )
    except Exception as exc:
        elapsed = (time.perf_counter() - t0) * 1000.0
        record_trace_event(
            span_name=span_name,
            status="error",
            latency_ms=elapsed,
            session_id=session_id,
            trace_id=tid,
            model_used=str(ctx_box.get("model_used", model_used)),
            tokens_est=int(ctx_box.get("tokens_est", 0)),
            error=f"{type(exc).__name__}: {exc}",
            metadata=ctx_box.get("metadata"),
        )
        raise


def read_recent_traces(limit: int = 100) -> List[Dict[str, Any]]:
    path = _trace_file()
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out: List[Dict[str, Any]] = []
    for raw in reversed(lines[-limit:]):
        try:
            out.append(json.loads(raw))
        except Exception:
            continue
    return out


def compute_observability_summary(limit: int = 300) -> Dict[str, Any]:
    traces = read_recent_traces(limit=limit)
    if not traces:
        return {
            "total_spans": 0,
            "error_count": 0,
            "error_rate_pct": 0.0,
            "avg_latency_ms": 0.0,
            "total_tokens_est": 0,
            "by_span": {},
            "by_model": {},
        }
    total = len(traces)
    errors = sum(1 for t in traces if t.get("status") != "ok")
    avg_lat = sum(float(t.get("latency_ms", 0.0)) for t in traces) / total
    tot_tok = sum(int(t.get("tokens_est", 0)) for t in traces)
    by_span: Dict[str, int] = {}
    by_model: Dict[str, int] = {}
    for t in traces:
        sp = str(t.get("span_name", "unknown"))
        by_span[sp] = by_span.get(sp, 0) + 1
        mdl = str(t.get("model_used", "")).strip()
        if mdl:
            by_model[mdl] = by_model.get(mdl, 0) + 1

    return {
        "total_spans": total,
        "error_count": errors,
        "error_rate_pct": round(errors / total * 100, 2),
        "avg_latency_ms": round(avg_lat, 2),
        "total_tokens_est": tot_tok,
        "by_span": by_span,
        "by_model": by_model,
    }


__all__ = [
    "estimate_tokens",
    "record_trace_event",
    "trace_span",
    "read_recent_traces",
    "compute_observability_summary",
]
