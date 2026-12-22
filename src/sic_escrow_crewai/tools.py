"""CrewAI Tool wrappers for sic-escrow-mcp.

Read tools are always available. Write tools are registered only when
SIC_MCP_ALLOW_WRITES=1. A client-side USDC cap is enforced before any
task-posting call. Private key values are never included in output.
"""
from __future__ import annotations

import json
import os
from typing import Any

from .mcp_client import MCPClient

try:
    from crewai.tools import BaseTool as _BaseTool  # type: ignore[import]
    _CREWAI_AVAILABLE = True
except ImportError:
    try:
        from crewai import Tool as _BaseTool  # type: ignore[import]
        _CREWAI_AVAILABLE = True
    except ImportError:
        _CREWAI_AVAILABLE = False

        class _BaseTool:  # type: ignore[no-redef]
            name: str = ""
            description: str = ""

            def __init__(self, **kwargs: Any) -> None:
                for k, v in kwargs.items():
                    setattr(self, k, v)

            def run(self, *args: Any, **kwargs: Any) -> Any:
                raise NotImplementedError("crewai not installed")


_READ_TOOLS = [
    "sic_config",
    "sic_quote",
    "sic_list_tasks",
    "sic_read_task",
    "sic_preview_resolve",
]

_WRITE_TOOLS = [
    "sic_post_task",
    "sic_assign_worker",
    "sic_claim",
    "sic_submit",
    "sic_accept",
    "sic_finalize",
    "sic_dispute",
    "sic_resolve",
    "sic_refund",
    "sic_cancel",
]

_CAP_TOOLS = {"sic_post_task", "sic_assign_worker"}
_AMOUNT_FIELDS = ("amount", "amountUsdc")


def _redact(text: str) -> str:
    key = os.environ.get("SIC_PRIVATE_KEY", "")
    if key and len(key) > 4 and key in text:
        text = text.replace(key, "***REDACTED***")
    return text


def _max_usdc() -> float | None:
    raw = os.environ.get("SIC_MCP_MAX_TASK_USDC", "")
    if raw.strip():
        try:
            return float(raw.strip())
        except ValueError:
            pass
    return None


def check_budget_cap(tool_name: str, arguments: dict[str, Any]) -> None:
    """Enforce SIC_MCP_MAX_TASK_USDC client-side.

    Accepts the real MCP schema: `amountUsdc` (decimal USDC string) or
    `amount` (integer base units, 6 decimals). For backward compatibility a
    bare `amount` without `amountUsdc` is treated as decimal USDC when it
    contains a "." (e.g. "10.0"); otherwise it is base units
    (1 USDC = 1_000_000 base units).
    """
    if tool_name not in _CAP_TOOLS:
        return
    cap = _max_usdc()
    if cap is None:
        return
    amount_usdc: float | None = None
    raw_usdc = arguments.get("amountUsdc")
    raw_amount = arguments.get("amount")
    try:
        if raw_usdc is not None:
            amount_usdc = float(raw_usdc)
        elif raw_amount is not None:
            text = str(raw_amount).strip()
            if "." in text:
                amount_usdc = float(text)
            else:
                amount_usdc = float(int(text)) / 1_000_000.0
    except (TypeError, ValueError):
        return
    if amount_usdc is not None and amount_usdc > cap:
        raise ValueError(
            f"Amount {amount_usdc} USDC exceeds SIC_MCP_MAX_TASK_USDC cap of {cap}"
        )


def _writes_enabled() -> bool:
    return os.environ.get("SIC_MCP_ALLOW_WRITES", "0").strip() == "1"


def _make_tool(client: MCPClient, tool_name: str, description: str) -> _BaseTool:
    def _run(args_json: str = "{}") -> str:
        if not _writes_enabled() and tool_name in _WRITE_TOOLS:
            return f"Write tool '{tool_name}' is disabled. Set SIC_MCP_ALLOW_WRITES=1 to enable."
        try:
            arguments: dict[str, Any] = args_json if isinstance(args_json, dict) else (json.loads(args_json) if args_json.strip() else {})
        except json.JSONDecodeError:
            arguments = {"input": args_json}
        check_budget_cap(tool_name, arguments)
        result = client.call_tool(tool_name, arguments)
        text = json.dumps(result) if not isinstance(result, str) else result
        return _redact(text)

    tool = _BaseTool(name=tool_name, description=description, func=_run)
    tool.run = _run  # type: ignore[method-assign]
    return tool


def get_tools(client: MCPClient) -> list[_BaseTool]:
    try:
        server_tools: dict[str, str] = {t["name"]: t.get("description", t["name"]) for t in client.list_tools()}
    except Exception:
        server_tools = {}

    def _desc(name: str) -> str:
        return server_tools.get(name, f"SIC escrow tool: {name}")

    tools: list[_BaseTool] = []
    for name in _READ_TOOLS:
        tools.append(_make_tool(client, name, _desc(name)))
    if _writes_enabled():
        for name in _WRITE_TOOLS:
            tools.append(_make_tool(client, name, _desc(name)))
    return tools


_check_cap = check_budget_cap
