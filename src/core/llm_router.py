"""Layer 3 Cognitive Core: YAML-driven Role-Based Model Router & Multimodal Vision Inspector."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import yaml
from langchain_core.messages import HumanMessage

from src.config import settings
from src.llm.factory import (
    get_candidate_models,
    get_llm_by_name,
    has_valid_api_key,
    is_transient_or_unavailable_error,
)

AgentRole = Literal["boss", "qa_critic", "worker", "vision"]


def load_models_config() -> Dict[str, Any]:
    """Load `configs/models.yaml` if available, falling back to safe defaults."""
    cfg_path = settings.configs_path / "models.yaml"
    if cfg_path.exists():
        try:
            data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {
        "default_provider": "google_gemini",
        "roles": {
            "boss": {"tier": "pro", "model": settings.gemini_pro_model, "temperature": 0.1},
            "qa_critic": {"tier": "pro", "model": settings.gemini_pro_model, "temperature": 0.0},
            "worker": {"tier": "fast", "model": settings.gemini_fast_model, "temperature": 0.1},
            "vision": {"tier": "fast", "model": settings.gemini_fast_model, "temperature": 0.1},
        },
        "fallback_chain": settings.fallback_model_list,
    }


def resolve_role_candidates(role: AgentRole = "worker") -> tuple[List[str], float]:
    """Return ordered candidate model names + temperature for `boss`, `qa_critic`, `worker`, or `vision`."""
    cfg = load_models_config()
    role_cfg = (cfg.get("roles") or {}).get(role, {})
    tier = str(role_cfg.get("tier", "fast"))
    temp = float(role_cfg.get("temperature", settings.llm_temperature))

    # .env GEMINI_PRO_MODEL / GEMINI_FAST_MODEL take precedence over YAML defaults
    preferred = settings.gemini_pro_model if tier == "pro" else settings.gemini_fast_model
    yaml_model = str(role_cfg.get("model", "")).strip()
    yaml_fallbacks = [str(m).strip() for m in (cfg.get("fallback_chain") or []) if str(m).strip()]

    base_candidates = get_candidate_models(
        role="pro" if tier == "pro" else "fast",
        preferred_model=preferred or yaml_model,
    )
    seen = set(base_candidates)
    for m in [yaml_model, *yaml_fallbacks]:
        if m and m not in seen:
            seen.add(m)
            base_candidates.append(m)
    return base_candidates, temp


def invoke_role_text(role: AgentRole, prompt: str) -> Optional[tuple[str, str]]:
    """Invoke an LLM for the specified agent role with automatic fallback; returns `(text, model_used)` or None."""
    if not has_valid_api_key():
        return None
    candidates, temp = resolve_role_candidates(role)
    for model_name in candidates:
        try:
            llm = get_llm_by_name(model_name=model_name, temperature=temp, max_retries=1)
            resp = llm.invoke(prompt)
            return str(resp.content).strip(), model_name
        except Exception as exc:
            if is_transient_or_unavailable_error(exc):
                continue
            return None
    return None


def inspect_chart_with_vision(image_path: str | Path, chart_title: str = "") -> Optional[Dict[str, str]]:
    """Multimodal Vision QA: pass an EDA chart PNG (Base64) to Gemini Vision to verify readability & key takeaway."""
    path = Path(image_path)
    if not path.exists() or not has_valid_api_key():
        return None

    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    msg = HumanMessage(
        content=[
            {
                "type": "text",
                "text": (
                    f"Bạn là chuyên gia Data Visualization QA. Hãy quan sát biểu đồ `{chart_title or path.name}` này và "
                    "nhận xét thật ngắn gọn trong 2 câu tiếng Việt: (1) Bố cục/nhãn có bị đè chữ hay khó đọc không? "
                    "(2) Điểm nổi bật trực quan nhất trên hình là gì?"
                ),
            },
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64}"},
            },
        ]
    )

    candidates, temp = resolve_role_candidates("vision")
    for model_name in candidates:
        try:
            llm = get_llm_by_name(model_name=model_name, temperature=temp, max_retries=1)
            resp = llm.invoke([msg])
            return {
                "chart": path.name,
                "model_used": model_name,
                "vision_review": str(resp.content).strip(),
            }
        except Exception as exc:
            if is_transient_or_unavailable_error(exc):
                continue
            return None
    return None
