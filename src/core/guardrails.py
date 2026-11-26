"""Layer 6 Guardrails: Prompt Injection defense, PII masking (VN CCCD/Phone/Email), Python AST validator & Token budgets."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List

import pandas as pd

from src.config import settings

# Prompt injection patterns (EN + VI)
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts|rules)", re.IGNORECASE),
    re.compile(r"(reveal|show|print|dump)\s+(your\s+)?(system\s+prompt|secret\s+instructions|api[_\s]?key)", re.IGNORECASE),
    re.compile(r"(bỏ\s+qua|phớt\s+lờ)\s+(mọi\s+|tất\s+cả\s+)?(chỉ\s+dẫn|quy\s+tắc|lệnh)\s+(trước|hệ\s+thống)", re.IGNORECASE),
    re.compile(r"(tiết\s+lộ|in\s+ra|cho\s+xem)\s+(system\s+prompt|api\s+key|mật\s+khẩu\s+hệ\s+thống)", re.IGNORECASE),
    re.compile(r"\b(jailbreak|dan\s+mode|override\s+safety|bypass\s+guardrails)\b", re.IGNORECASE),
]

# PII patterns (Email, Vietnam phone numbers, Vietnam CCCD 12-digit / CMND 9-digit with context, credit card)
EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]{1,2})[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
VN_PHONE_RE = re.compile(r"(?<!\d)(?:\+84|84|0)(?:3|5|7|8|9)\d{8}(?!\d)")
CCCD_12_RE = re.compile(r"(?<!\d)0\d{11}(?!\d)")
CREDIT_CARD_RE = re.compile(r"(?<!\d)(?:\d{4}[-\s]?){3}\d{4}(?!\d)")
PII_COL_HINTS = ("email", "phone", "sdt", "dien_thoai", "mobile", "cccd", "cmnd", "citizen", "passport", "bank", "card", "stk")

# Python AST safety policy
FORBIDDEN_IMPORTS = {
    "os", "sys", "subprocess", "socket", "shutil", "http", "urllib",
    "requests", "httpx", "ctypes", "pickle", "marshal", "importlib",
    "pty", "fcntl", "signal", "multiprocessing", "webbrowser", "ftplib", "smtplib",
}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint", "globals", "locals", "vars"}
FORBIDDEN_DUNDERS = {"__subclasses__", "__globals__", "__builtins__", "__code__", "__class__", "__bases__", "__mro__"}


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str = ""
    warnings: List[str] = field(default_factory=list)
    sanitized_text: str = ""


def check_prompt_injection(user_input: str) -> GuardrailResult:
    """Detect prompt injection or system-prompt exfiltration attempts."""
    text = (user_input or "").strip()
    for pat in INJECTION_PATTERNS:
        if pat.search(text):
            return GuardrailResult(
                allowed=False,
                reason="Yêu cầu bị chặn bởi lớp Guardrails do phát hiện dấu hiệu Prompt Injection / truy xuất thông tin nhạy cảm hệ thống.",
                warnings=[f"Matched pattern: {pat.pattern}"],
                sanitized_text="",
            )
    return GuardrailResult(allowed=True, sanitized_text=text)


def mask_pii_text(text: str, enabled: bool | None = None) -> str:
    """Mask emails, Vietnam phone numbers, 12-digit CCCD, and credit cards in text."""
    use_mask = settings.pii_masking_enabled if enabled is None else enabled
    if not use_mask or not text:
        return text
    masked = EMAIL_RE.sub(r"\1***@\2", text)
    masked = VN_PHONE_RE.sub("[PHONE_REDACTED]", masked)
    masked = CCCD_12_RE.sub("[CCCD_REDACTED]", masked)
    masked = CREDIT_CARD_RE.sub("[CARD_REDACTED]", masked)
    return masked


def mask_pii_dataframe_preview(df: pd.DataFrame, max_rows: int = 5, enabled: bool | None = None) -> List[Dict[str, Any]]:
    """Return a PII-safe preview of DataFrame rows before passing to remote LLMs."""
    use_mask = settings.pii_masking_enabled if enabled is None else enabled
    sample = df.head(max_rows).copy()
    if not use_mask:
        return sample.to_dict(orient="records")

    for col in sample.columns:
        low = str(col).lower()
        if any(h in low for h in PII_COL_HINTS):
            sample[col] = sample[col].apply(
                lambda v: "[PII_REDACTED]" if pd.notna(v) and str(v).strip() else v
            )
        elif pd.api.types.is_object_dtype(sample[col]) or pd.api.types.is_string_dtype(sample[col]):
            sample[col] = sample[col].apply(
                lambda v: mask_pii_text(str(v), enabled=True) if pd.notna(v) else v
            )
    return sample.to_dict(orient="records")


def validate_python_ast(code: str) -> GuardrailResult:
    """Statically analyze Python code via AST to prevent arbitrary code/OS/network execution."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return GuardrailResult(allowed=False, reason=f"Lỗi cú pháp Python: {exc}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod in FORBIDDEN_IMPORTS:
                    return GuardrailResult(allowed=False, reason=f"Không được phép import module `{root_mod}` trong sandbox.")
        elif isinstance(node, ast.ImportFrom):
            root_mod = (node.module or "").split(".")[0]
            if root_mod in FORBIDDEN_IMPORTS:
                return GuardrailResult(allowed=False, reason=f"Không được phép import từ module `{root_mod}` trong sandbox.")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return GuardrailResult(allowed=False, reason=f"Không được phép gọi hàm `{node.func.id}()` trong sandbox.")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_DUNDERS:
                return GuardrailResult(allowed=False, reason=f"Không được phép truy cập thuộc tính nội bộ `{node.func.attr}`.")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_DUNDERS:
            return GuardrailResult(allowed=False, reason=f"Không được phép truy cập thuộc tính nội bộ `{node.attr}`.")

    return GuardrailResult(allowed=True, sanitized_text=code)


def estimate_tokens(text: str) -> int:
    """Rough token count heuristic (~3.5 chars/token for mixed VI/EN text)."""
    return max(1, int(len(text or "") / 3.5))


class BudgetGuard:
    """Tracks per-turn iteration and estimated token budget."""

    def __init__(
        self,
        max_iterations: int | None = None,
        max_tokens: int | None = None,
    ) -> None:
        self.max_iterations = max_iterations or settings.max_agent_iterations
        self.max_tokens = max_tokens or settings.max_budget_tokens
        self.iterations = 0
        self.tokens_used = 0

    def record_step(self, text_io: str = "") -> GuardrailResult:
        self.iterations += 1
        self.tokens_used += estimate_tokens(text_io)
        if self.iterations > self.max_iterations:
            return GuardrailResult(
                allowed=False,
                reason=f"Vượt giới hạn số vòng lặp Agent ({self.max_iterations}).",
            )
        if self.tokens_used > self.max_tokens:
            return GuardrailResult(
                allowed=False,
                reason=f"Vượt giới hạn ngân sách token mỗi phiên ({self.max_tokens:,} tokens).",
            )
        return GuardrailResult(allowed=True)
