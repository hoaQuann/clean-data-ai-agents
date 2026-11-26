"""Layer 5 MCP (Model Context Protocol) Server over stdio (JSON-RPC 2.0).

Exposes AI Data Analyst tools (`search_knowledge_base`, `profile_dataset`, `propose_cleaning_plan`,
`clean_dataset`, `build_star_schema_model`, `discover_and_recommend_kpis`, `run_sql_query`,
`export_complete_report`) and Knowledge Base resources (`kb://<path>`) to any MCP Client
(Claude Desktop, Cursor, Antigravity, LangChain MCP adapters, Google ADK).

Run via: `uv run python -m src.protocols.mcp_server`
"""

from __future__ import annotations

import json
import sys
from typing import Any, Dict, List

from src.rag.knowledge_base import get_knowledge_base
from src.tools.agent_tools import AnalysisWorkspaceContext, build_agent_tools

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "ai-data-analyst-mcp", "version": "0.2.0"}

EXPOSED_TOOL_NAMES = {
    "search_knowledge_base",
    "profile_dataset",
    "propose_cleaning_plan",
    "clean_dataset",
    "build_star_schema_model",
    "discover_and_recommend_kpis",
    "run_sql_query",
    "export_complete_report",
}


class DataAnalystMCPServer:
    """Self-contained JSON-RPC 2.0 MCP Server exposing Tools, Resources & Prompts."""

    def __init__(self) -> None:
        self.ctx = AnalysisWorkspaceContext()
        self.tools_map = {
            t.name: t
            for t in build_agent_tools(self.ctx)
            if t.name in EXPOSED_TOOL_NAMES
        }

    def list_tools_payload(self) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for name, tool_obj in self.tools_map.items():
            schema = tool_obj.args_schema.model_json_schema() if tool_obj.args_schema else {"type": "object", "properties": {}}
            out.append(
                {
                    "name": name,
                    "description": (tool_obj.description or "").strip(),
                    "inputSchema": schema,
                }
            )
        return out

    def list_resources_payload(self) -> List[Dict[str, Any]]:
        kb = get_knowledge_base()
        return [
            {
                "uri": f"kb://{doc['source']}",
                "name": doc.get("title") or doc["source"],
                "description": f"Domain: {doc.get('domain', 'global')} | Applies to: {', '.join(doc.get('applies_to', ['all']))}",
                "mimeType": "text/markdown",
            }
            for doc in kb.list_documents_detailed()
        ]

    def read_resource_payload(self, uri: str) -> Dict[str, Any]:
        if not uri.startswith("kb://"):
            raise ValueError(f"Unsupported resource URI: {uri}")
        rel = uri[len("kb://") :].lstrip("/")
        kb = get_knowledge_base()
        target = (kb.kb_dir / rel).resolve()
        if not str(target).startswith(str(kb.kb_dir.resolve())) or not target.exists():
            raise FileNotFoundError(f"Resource not found: {uri}")
        text = target.read_text(encoding="utf-8", errors="replace") if target.suffix.lower() in {".md", ".txt"} else f"[Binary KB file: {rel}]"
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "text/markdown",
                    "text": text,
                }
            ]
        }

    def handle_request(self, request: Dict[str, Any]) -> Dict[str, Any]:
        req_id = request.get("id")
        method = str(request.get("method", ""))
        params = request.get("params") or {}

        try:
            if method == "initialize":
                result: Any = {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "serverInfo": SERVER_INFO,
                    "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                }
            elif method == "tools/list":
                result = {"tools": self.list_tools_payload()}
            elif method == "tools/call":
                tool_name = str(params.get("name", ""))
                tool_args = params.get("arguments") or {}
                if tool_name not in self.tools_map:
                    raise ValueError(f"Unknown MCP tool: {tool_name}")
                output_text = str(self.tools_map[tool_name].invoke(tool_args))
                result = {"content": [{"type": "text", "text": output_text}], "isError": False}
            elif method == "resources/list":
                result = {"resources": self.list_resources_payload()}
            elif method == "resources/read":
                result = self.read_resource_payload(str(params.get("uri", "")))
            elif method == "prompts/list":
                result = {
                    "prompts": [
                        {
                            "name": "full_powerbi_eda_workflow",
                            "description": "Quy trình chuẩn: Pre-Dedup -> Đề xuất Clean (HITL) -> Star Schema DimDate -> KPIs -> EDA -> Report",
                        }
                    ]
                }
            elif method == "prompts/get":
                result = {
                    "messages": [
                        {
                            "role": "user",
                            "content": {
                                "type": "text",
                                "text": (
                                    "Hãy profile dữ liệu sau khử trùng lặp, đề xuất phương án làm sạch để tôi duyệt, "
                                    "xây dựng Star Schema bắt buộc có DimDate 8 cột, trích xuất KPIs (RAG + AI), "
                                    "vẽ 5 biểu đồ EDA đơn sắc và xuất trọn bộ báo cáo (.docx, .html, .md, .xlsx)."
                                ),
                            },
                        }
                    ]
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }

            return {"jsonrpc": "2.0", "id": req_id, "result": result}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": f"{type(exc).__name__}: {exc}"},
            }


def serve_stdio() -> None:
    """Run line-delimited JSON-RPC 2.0 MCP server on stdin/stdout."""
    server = DataAnalystMCPServer()
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
        else:
            if req.get("id") is None and str(req.get("method", "")).startswith("notifications/"):
                continue
            resp = server.handle_request(req)
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    serve_stdio()
