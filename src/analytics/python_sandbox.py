"""Layer 5 Hardened Python Sandbox: AST static Guardrails + isolated subprocess execution with strict timeout."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from src.config import settings
from src.core.guardrails import validate_python_ast

_SANDBOX_RUNNER_SCRIPT = r"""
import contextlib
import io
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
csv_path = payload["csv_path"]
out_dir = Path(payload["out_dir"])
user_code = payload["code"]

df = pd.read_csv(csv_path)
before_files = set(out_dir.glob("*.png"))
plt.close("all")
stdout_buf = io.StringIO()

# Restricted safe builtins (no open/eval/exec/__import__/input)
safe_builtin_names = [
    "abs", "all", "any", "bool", "dict", "enumerate", "filter", "float",
    "frozenset", "int", "isinstance", "len", "list", "map", "max", "min",
    "pow", "print", "range", "reversed", "round", "set", "slice", "sorted",
    "str", "sum", "tuple", "type", "zip",
]
raw_builtins = __builtins__ if isinstance(__builtins__, dict) else vars(__builtins__)
safe_builtins = {k: raw_builtins[k] for k in safe_builtin_names if k in raw_builtins}

env = {
    "__builtins__": safe_builtins,
    "pd": pd,
    "np": np,
    "plt": plt,
    "sns": sns,
    "df": df,
    "OUTPUT_DIR": str(out_dir),
}

error_msg = ""
try:
    with contextlib.redirect_stdout(stdout_buf):
        exec(user_code, env)
except Exception as exc:
    error_msg = f"{type(exc).__name__}: {exc}"

saved_charts = []
for idx, num in enumerate(plt.get_fignums(), start=1):
    fig = plt.figure(num)
    target = out_dir / f"custom_chart_{len(before_files) + idx}.png"
    fig.savefig(target, bbox_inches="tight", dpi=140)
    saved_charts.append(str(target))
plt.close("all")

after_files = set(out_dir.glob("*.png"))
for new_file in sorted(after_files - before_files):
    s_path = str(new_file)
    if s_path not in saved_charts:
        saved_charts.append(s_path)

result = {
    "success": not bool(error_msg),
    "stdout": stdout_buf.getvalue().strip(),
    "error": error_msg,
    "generated_charts": saved_charts,
}
Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
"""


def run_python_analysis(
    code: str,
    df: pd.DataFrame,
    chart_output_dir: str | Path,
    extra_tables: Dict[str, pd.DataFrame] | None = None,
    timeout_seconds: int | None = None,
) -> Dict[str, Any]:
    """Execute analytical Python code inside an AST-validated, timeout-bounded isolated subprocess.

    Preloads `df`, `pd`, `np`, `plt`, `sns`, `OUTPUT_DIR`. Automatically captures stdout & matplotlib PNGs.
    """
    ast_check = validate_python_ast(code)
    if not ast_check.allowed:
        raise ValueError(f"Sandbox Guardrail chặn mã Python: {ast_check.reason}")

    out_dir = Path(chart_output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    timeout = timeout_seconds or settings.sandbox_timeout_seconds

    with tempfile.TemporaryDirectory(prefix="analyst_sandbox_") as tmp:
        tmp_path = Path(tmp)
        data_csv = tmp_path / "input_df.csv"
        df.to_csv(data_csv, index=False, encoding="utf-8")

        runner_py = tmp_path / "runner.py"
        runner_py.write_text(_SANDBOX_RUNNER_SCRIPT, encoding="utf-8")

        in_json = tmp_path / "payload.json"
        out_json = tmp_path / "result.json"
        in_json.write_text(
            json.dumps({"csv_path": str(data_csv), "out_dir": str(out_dir), "code": code}, ensure_ascii=False),
            encoding="utf-8",
        )

        try:
            proc = subprocess.run(
                [sys.executable, str(runner_py), str(in_json), str(out_json)],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "stdout": "",
                "error": f"Sandbox Timeout: Mã Python chạy quá giới hạn {timeout}s và đã bị dừng an toàn.",
                "generated_charts": [],
            }

        if out_json.exists():
            return json.loads(out_json.read_text(encoding="utf-8"))

        return {
            "success": False,
            "stdout": proc.stdout.strip(),
            "error": proc.stderr.strip() or f"Sandbox process exited with code {proc.returncode}",
            "generated_charts": [],
        }
