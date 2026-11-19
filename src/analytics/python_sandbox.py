"""Safe Python analysis & custom Matplotlib/Seaborn plotting runner for the AI Agent."""

from __future__ import annotations

import contextlib
import io
import re
from pathlib import Path
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

BLOCKED_PATTERNS = [
    r"\bsubprocess\b",
    r"\bos\.system\b",
    r"\bos\.popen\b",
    r"\bshutil\.rmtree\b",
    r"\beval\s*\(",
    r"\bexec\s*\(",
    r"\b__import__\s*\(",
    r"\bsocket\b",
    r"\burllib\b",
    r"\brequests\b",
]


def run_python_analysis(
    code: str,
    df: pd.DataFrame,
    chart_output_dir: str | Path,
    extra_tables: Dict[str, pd.DataFrame] | None = None,
) -> Dict[str, Any]:
    """Execute analytical Python code with preloaded `df`, `pd`, `np`, `plt`, `sns`.

    Any matplotlib figure left open (or saved via `plt.savefig(...)`) is captured automatically.
    """
    for pat in BLOCKED_PATTERNS:
        if re.search(pat, code):
            raise ValueError(f"Mã Python chứa thao tác không được phép trong sandbox: {pat}")

    out_dir = Path(chart_output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    before_files = set(out_dir.glob("*.png"))

    plt.close("all")
    stdout_buf = io.StringIO()

    safe_globals: Dict[str, Any] = {
        "__builtins__": __builtins__,
        "pd": pd,
        "np": np,
        "plt": plt,
        "sns": sns,
        "df": df.copy(),
        "OUTPUT_DIR": str(out_dir),
        "tables": extra_tables or {},
    }

    error_msg = ""
    try:
        with contextlib.redirect_stdout(stdout_buf):
            exec(code, safe_globals)
    except Exception as exc:
        error_msg = f"{type(exc).__name__}: {exc}"

    saved_charts: List[str] = []

    # Auto-save any open matplotlib figures that the script didn't explicitly close
    fig_nums = plt.get_fignums()
    for idx, num in enumerate(fig_nums, start=1):
        fig = plt.figure(num)
        target = out_dir / f"custom_chart_{len(before_files) + idx}.png"
        fig.savefig(target, bbox_inches="tight", dpi=140)
        saved_charts.append(str(target))
    plt.close("all")

    # Also detect any PNGs saved directly to OUTPUT_DIR by the script
    after_files = set(out_dir.glob("*.png"))
    for new_file in sorted(after_files - before_files):
        s_path = str(new_file)
        if s_path not in saved_charts:
            saved_charts.append(s_path)

    return {
        "success": not bool(error_msg),
        "stdout": stdout_buf.getvalue().strip(),
        "error": error_msg,
        "generated_charts": saved_charts,
    }
