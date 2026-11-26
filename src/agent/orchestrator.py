"""LangGraph ReAct Agent with persistent SQLite checkpointer + End-to-End Automated Pipeline."""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.prebuilt import create_react_agent

from src.agent.prompts import SYSTEM_PROMPT
from src.config import settings
from src.core.guardrails import check_prompt_injection, estimate_tokens
from src.core.observability import trace_span
from src.graphs.analyst_workflow import get_analyst_workflow_graph
from src.llm.factory import (
    get_candidate_models,
    get_llm_by_name,
    is_transient_or_unavailable_error,
)
from src.memory.store import get_langgraph_checkpoint_db_path, get_memory_manager
from src.rag.knowledge_base import get_knowledge_base
from src.tools.agent_tools import AnalysisWorkspaceContext, build_agent_tools


def run_full_automated_pipeline(
    csv_path: str | Path,
    output_dir: str | Path | None = None,
    use_llm: bool = True,
    cap_outliers: bool = False,
    cleaning_plan: Optional[Dict[str, Any]] = None,
    domain: str = "",
    auto_approve_hitl: bool = True,
) -> Dict[str, Any]:
    """Run the complete Layer-2 LangGraph Multi-Agent Workflow (Boss -> Specialists <-> QA Critic)."""
    wf = get_analyst_workflow_graph()
    initial_state: Dict[str, Any] = {
        "csv_path": str(Path(csv_path).resolve()),
        "output_dir": str(Path(output_dir).resolve()) if output_dir else "",
        "domain": domain,
        "use_llm": use_llm,
        "cap_outliers": cap_outliers,
        "cleaning_plan": cleaning_plan,
        "auto_approve_hitl": auto_approve_hitl,
        "qa_max_retries": settings.qa_max_retries,
    }
    final_state = wf.invoke(initial_state)

    return {
        "trace_id": final_state.get("trace_id", ""),
        "status": final_state.get("status", "completed"),
        "dataset_name": final_state.get("dataset_name", ""),
        "output_dir": final_state.get("output_dir", ""),
        "kb_status": final_state.get("kb_status", {}),
        "dedup_summary": final_state.get("dedup_summary", {}),
        "cleaning_proposal": final_state.get("cleaning_proposal", {}),
        "profile_raw": final_state.get("profile_raw", {}),
        "profile_clean": final_state.get("profile_clean", {}),
        "cleaning_report": final_state.get("cleaning_report", {}),
        "data_dictionary": final_state.get("data_dictionary", []),
        "feature_groups": final_state.get("feature_groups", []),
        "star_schema": final_state.get("star_schema", {}),
        "kpi_report": final_state.get("kpi_report", {}),
        "sql_validation": final_state.get("sql_validation", {}),
        "charts": final_state.get("charts", []),
        "exported_report": final_state.get("exported_report", {}),
        "qa_report": final_state.get("qa_report", {}),
    }


class DataAnalystAgent:
    """Conversational LangChain + LangGraph AI Agent with persistent SQLite history, RAG & auto-fallback."""

    def __init__(
        self,
        session_id: str,
        csv_path: str | Path | None = None,
        model_name: str = "",
    ) -> None:
        self.session_id = session_id
        self.preferred_model = model_name.strip() or settings.gemini_fast_model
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
        self._agents_by_model: Dict[str, Any] = {}

    def set_model(self, model_name: str) -> None:
        cleaned = (model_name or "").strip()
        if cleaned:
            self.preferred_model = cleaned

    def attach_csv(self, csv_path: str | Path) -> str:
        self.ctx.load_dataset(csv_path)
        self.memory_manager.update_session(
            self.session_id,
            active_dataset=str(Path(csv_path).resolve()),
        )
        return self.ctx.dataset_name

    def _get_agent_for_model(self, model_name: str):
        if model_name not in self._agents_by_model:
            llm = get_llm_by_name(model_name=model_name, max_retries=1)
            self._agents_by_model[model_name] = create_react_agent(
                model=llm,
                tools=self.tools,
                prompt=SYSTEM_PROMPT,
                checkpointer=self._checkpointer,
            )
        return self._agents_by_model[model_name]

    def chat(self, user_message: str) -> Dict[str, Any]:
        """Send a user turn to the LangGraph agent with Guardrails, Observability tracing & auto-fallback."""
        self.ctx.latest_turn_charts = []

        # Layer 6 Guardrail: Prompt Injection check before calling LLM
        guard = check_prompt_injection(user_message)
        if not guard.allowed:
            return {
                "session_id": self.session_id,
                "model_used": "guardrails_blocked",
                "response": f"**[Guardrails]** {guard.reason}",
                "tool_calls": [],
                "charts": [],
                "output_dir": str(self.ctx.output_dir),
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

        # Build contextual hint if a dataset is currently attached
        contextual_prefix = ""
        if self.ctx.raw_csv_path:
            tables_list = ", ".join(self.ctx.sql_engine.list_tables().keys())
            contextual_prefix = (
                f"[Ngữ cảnh phiên làm việc — Dataset đang mở: `{self.ctx.dataset_name}` "
                f"| File: `{self.ctx.raw_csv_path}` | Output: `{self.ctx.output_dir}` "
                f"| Bảng SQL sẵn có: {tables_list}]\n\n"
            )

        config = {
            "configurable": {"thread_id": self.session_id},
            "recursion_limit": max(8, settings.max_agent_iterations * 2),
        }
        candidates = get_candidate_models(role="fast", preferred_model=self.preferred_model)
        result = None
        used_model = candidates[0]
        failed_attempts: List[str] = []

        with trace_span(
            "agent:chat_turn",
            session_id=self.session_id,
            model_used=candidates[0],
            metadata={"dataset": self.ctx.dataset_name},
        ) as tbox:
            for idx, model_name in enumerate(candidates):
                agent = self._get_agent_for_model(model_name)
                attempts_for_model = 2 if idx == 0 else 1
                for attempt in range(attempts_for_model):
                    try:
                        result = agent.invoke(
                            {"messages": [HumanMessage(content=contextual_prefix + user_message)]},
                            config=config,
                        )
                        used_model = model_name
                        tbox["model_used"] = used_model
                        break
                    except Exception as exc:
                        if is_transient_or_unavailable_error(exc):
                            failed_attempts.append(f"{model_name}: {str(exc)[:140]}")
                            if attempt + 1 < attempts_for_model:
                                time.sleep(1.5)
                                continue
                            break
                        raise
                if result is not None:
                    break

            if result is None:
                summary_err = "\n".join(f"- `{item}`" for item in failed_attempts)
                raise RuntimeError(
                    "Tất cả các model Google Gemini cấu hình đều đang quá tải tạm thời (503/429) hoặc không khả dụng:\n"
                    f"{summary_err}\n\n"
                    "Bạn hãy thử bấm gửi lại sau vài giây, hoặc đổi model ở thanh bên trái / chạy tab **Pipeline Tự động**."
                )
            tbox["tokens_est"] = estimate_tokens(contextual_prefix + user_message + str(result.get("messages", [])[-1:]))

        self.memory_manager.add_message(self.session_id, role="user", content=user_message)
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

        if used_model != candidates[0]:
            final_text = (
                f"_Lưu ý: Model `{candidates[0]}` đang quá tải (503/429), Agent đã tự động chuyển dự phòng sang `{used_model}`._\n\n"
                + final_text
            )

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
            "model_used": used_model,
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
