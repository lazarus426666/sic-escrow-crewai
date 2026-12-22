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
    from pydantic import BaseModel, ConfigDict, Field, PrivateAttr
except ImportError:  # pragma: no cover
    BaseModel = None  # type: ignore[assignment]
    ConfigDict = None  # type: ignore[assignment]
    Field = None  # type: ignore[assignment]
    PrivateAttr = None  # type: ignore[assignment]

try:
    from crewai.tools import BaseTool as _CrewaiBaseTool  # type: ignore[import]

    _CREWAI_FLAVOR = "base"
except ImportError:
    try:
        from crewai import Tool as _CrewaiBaseTool  # type: ignore[import]

        _CREWAI_FLAVOR = "legacy"
    except ImportError:
        _CrewaiBaseTool = None  # type: ignore[assignment]
        _CREWAI_FLAVOR = "stub"


class _StubBaseTool:
    name: str = ""
    description: str = ""

    def __init__(self, **kwargs: Any) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)

    def run(self, *args: Any, **kwargs: Any) -> Any:
        return self._run(*args, **kwargs)

    def _run(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("crewai not installed")


_BaseTool = _CrewaiBaseTool or _StubBaseTool

if BaseModel is not None:
    class _ArgsSchema(BaseModel):
        args_json: str = Field(default="{}")
else:  # pragma: no cover
    _ArgsSchema = None  # type: ignore[assignment]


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
    def _invoke(args_json: str = "{}") -> str:
        if not _writes_enabled() and tool_name in _WRITE_TOOLS:
            return f"Write tool '{tool_name}' is disabled. Set SIC_MCP_ALLOW_WRITES=1 to enable."
        try:
            arguments: dict[str, Any]
            if isinstance(args_json, dict):
                arguments = dict(args_json)
            else:
                payload = args_json.strip() if isinstance(args_json, str) else str(args_json).strip()
                arguments = json.loads(payload) if payload else {}
        except json.JSONDecodeError:
            arguments = {"input": args_json}
        check_budget_cap(tool_name, arguments)
        result = client.call_tool(tool_name, arguments)
        text = json.dumps(result) if not isinstance(result, str) else result
        return _redact(text)

    if _CREWAI_FLAVOR == "base" and BaseModel is not None and PrivateAttr is not None:
        attrs: dict[str, Any] = {
            "__annotations__": {"name": str, "description": str, "args_schema": type},
            "name": tool_name,
            "description": description,
            "args_schema": _ArgsSchema,
            # No defaults here: pydantic v2 deep-copies private-attr defaults and
            # MCPClient holds a threading.Lock (not deepcopy-able). Both are set
            # in __init__ below instead.
            "_invoke": PrivateAttr(),
            "_client": PrivateAttr(),
        }
        if ConfigDict is not None:
            attrs["model_config"] = ConfigDict(arbitrary_types_allowed=True, extra="allow")
        # pydantic v2's inspect_namespace() indexes namespace["__module__"] and
        # reads namespace["__qualname__"] when a class object is present in the
        # namespace; type() does not set them, so provide them explicitly.
        cls_name = f"{tool_name.title().replace('_', '')}Tool"
        attrs["__module__"] = __name__
        attrs["__qualname__"] = cls_name

        def __init__(self, **data: Any) -> None:
            super(ToolImpl, self).__init__(**data)
            self._invoke = _invoke
            self._client = client

        def _run(self, args_json: str = "{}") -> str:
            return self._invoke(args_json)

        def run(self, args_json: str = "{}") -> str:
            return self._run(args_json)

        attrs["__init__"] = __init__
        attrs["_run"] = _run
        attrs["run"] = run
        ToolImpl = type(cls_name, (_BaseTool,), attrs)
        return ToolImpl()

    if _CREWAI_FLAVOR == "legacy":
        try:
            tool = _BaseTool(name=tool_name, description=description, func=_invoke)
        except TypeError:
            tool = _BaseTool(name=tool_name, description=description)
        tool.run = _invoke  # type: ignore[method-assign]
        if not hasattr(tool, "_run"):
            tool._run = _invoke  # type: ignore[attr-defined]
        return tool

    class ToolImpl(_BaseTool):
        def __init__(self) -> None:
            super().__init__(name=tool_name, description=description)
            self._invoke = _invoke

        def _run(self, args_json: str = "{}") -> str:
            return self._invoke(args_json)

        def run(self, args_json: str = "{}") -> str:
            return self._run(args_json)

    return ToolImpl()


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
