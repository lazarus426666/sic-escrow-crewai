"""Two-agent crew definition and offline deterministic round-trip runner.

The OfflineLLM class satisfies the minimal interface CrewAI expects from
an LLM so the crew can be instantiated without a live API key. The
run_offline_roundtrip function drives the full escrow lifecycle through
MCP tool calls directly (no LLM inference) and returns a dict of step
results suitable for CI assertions.
"""
from __future__ import annotations

import json
import os
from typing import Any

from .mcp_client import MCPClient, MCPError
from .tools import _writes_enabled, _check_cap, _redact

try:
    from crewai import Agent, Crew, Task  # type: ignore[import]
    _CREWAI_AVAILABLE = True
except ImportError:
    _CREWAI_AVAILABLE = False
    Agent = None  # type: ignore[assignment,misc]
    Crew = None   # type: ignore[assignment,misc]
    Task = None   # type: ignore[assignment,misc]

# Anvil account #3 (0x90F7...b906): the address DeployLocal.s.sol mints mock USDC to
POSTER_KEY = "0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6"
# Anvil account #4 (0x15d3...6A65)
WORKER_KEY = "0x47e179ec197488593b187f80a00eb0da91f1b9d0b13f8733639f19c30a34926a"
DEMO_AMOUNT_USDC = "1"
DEMO_IN_SECONDS = "86400"
DEMO_SPEC = "Deterministic offline escrow demo task"
DEMO_RESULT = "done"


class OfflineLLM:
    model: str = "offline-stub"

    def __init__(self, model: str = "offline-stub") -> None:
        self.model = model

    def call(self, messages: list[dict[str, Any]], **_: Any) -> str:
        last = messages[-1].get("content", "") if messages else ""
        return f"[OfflineLLM] Acknowledged: {str(last)[:120]}"

    def __call__(self, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        return self.call(messages, **kwargs)

    def get_num_tokens(self, text: str) -> int:
        return len(text.split())

    def supports_function_calling(self) -> bool:
        return False


def build_crew(client: MCPClient) -> Any:
    if not _CREWAI_AVAILABLE:
        return None

    from .tools import get_tools
    all_tools = get_tools(client)
    llm = OfflineLLM()

    poster = Agent(
        role="Task Poster",
        goal="Post a task to the SIC escrow and confirm it is live.",
        backstory="An autonomous agent that funds and posts work orders.",
        tools=all_tools,
        llm=llm,
        verbose=False,
    )
    worker = Agent(
        role="Task Worker",
        goal="Claim an open task, submit a result, and collect payment.",
        backstory="An autonomous agent that completes posted tasks.",
        tools=all_tools,
        llm=llm,
        verbose=False,
    )

    post_task = Task(
        description="Quote fees, then post a task with a 1 USDC reward.",
        expected_output="Task ID of the newly posted task.",
        agent=poster,
    )
    work_task = Task(
        description="Claim the posted task, submit result 'done', and accept.",
        expected_output="Transaction hash of the acceptance.",
        agent=worker,
    )

    return Crew(agents=[poster, worker], tasks=[post_task, work_task], verbose=False)


class RoundtripError(RuntimeError):
    """Raised when the deterministic demo cannot complete successfully."""


def _parse_result(raw: Any) -> Any:
    text = json.dumps(raw) if not isinstance(raw, str) else raw
    text = _redact(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _expect_success(step: str, result: Any) -> Any:
    if isinstance(result, dict) and result.get("error"):
        raise RoundtripError(f"{step} failed: {result['error']}")
    if isinstance(result, dict) and result.get("isError"):
        raise RoundtripError(f"{step} returned MCP error: {result}")
    return result


def _result_get(result: Any, key: str, default: Any = None) -> Any:
    if isinstance(result, dict):
        return result.get(key, default)
    return default


def _call(client: MCPClient, tool_name: str, args: dict[str, Any], *, dry_run: bool) -> Any:
    is_write = tool_name not in {"sic_quote", "sic_read_task"}
    if is_write:
        _check_cap(tool_name, args)
        if dry_run:
            return {"dry_run": True, "skipped": True, "tool": tool_name, "arguments": args}
        if not _writes_enabled():
            raise RoundtripError(f"{tool_name} skipped because SIC_MCP_ALLOW_WRITES is not enabled")
    parsed = _parse_result(client.call_tool(tool_name, args))
    return _expect_success(tool_name, parsed)


def _client_for_key(key: str) -> MCPClient:
    env = os.environ
    previous = env.get("SIC_PRIVATE_KEY")
    env["SIC_PRIVATE_KEY"] = key
    client = MCPClient()
    client._sic_previous_key = previous  # type: ignore[attr-defined]
    return client


def _close_client(client: MCPClient) -> None:
    previous = getattr(client, "_sic_previous_key", None)
    client.stop()
    if previous is None:
        os.environ.pop("SIC_PRIVATE_KEY", None)
    else:
        os.environ["SIC_PRIVATE_KEY"] = previous


def run_offline_roundtrip(dry_run: bool = False) -> dict[str, Any]:
    results: dict[str, Any] = {}
    task_id = "DRY_RUN_TASK_0"
    poster: MCPClient | None = None
    worker: MCPClient | None = None
    try:
        poster = _client_for_key(POSTER_KEY)
        poster.start()
        worker = _client_for_key(WORKER_KEY)
        worker.start()

        results["sic_quote"] = _call(poster, "sic_quote", {"amountUsdc": DEMO_AMOUNT_USDC}, dry_run=dry_run)

        post_args = {
            "amountUsdc": DEMO_AMOUNT_USDC,
            "inSeconds": DEMO_IN_SECONDS,
            "spec": DEMO_SPEC,
        }
        results["sic_post_task"] = _call(poster, "sic_post_task", post_args, dry_run=dry_run)
        if dry_run:
            if not isinstance(results["sic_post_task"], dict) or not results["sic_post_task"].get("skipped"):
                raise RoundtripError("sic_post_task dry run did not return a skipped placeholder")
        else:
            task_id = str(_result_get(results["sic_post_task"], "taskId") or "")
            if not task_id:
                raise RoundtripError(f"sic_post_task did not return taskId: {results['sic_post_task']}")

        claim_args = {"taskId": task_id}
        results["sic_claim"] = _call(worker, "sic_claim", claim_args, dry_run=dry_run)

        submit_args = {"taskId": task_id, "result": DEMO_RESULT}
        results["sic_submit"] = _call(worker, "sic_submit", submit_args, dry_run=dry_run)

        accept_args = {"taskId": task_id}
        results["sic_accept"] = _call(poster, "sic_accept", accept_args, dry_run=dry_run)

        read_args = {"taskId": task_id}
        results["sic_read_task"] = _call(poster, "sic_read_task", read_args, dry_run=dry_run)
        if not dry_run:
            status = str(_result_get(results["sic_read_task"], "statusName") or _result_get(results["sic_read_task"], "status") or (results["sic_read_task"] if isinstance(results["sic_read_task"], str) else "") or "")
            if status != "Accepted":
                raise RoundtripError(f"final task status is {status!r}, expected 'Accepted'")
        return results
    except (MCPError, Exception) as exc:
        if isinstance(exc, RoundtripError):
            raise
        raise RoundtripError(str(exc)) from exc
    finally:
        if worker is not None:
            _close_client(worker)
        if poster is not None:
            _close_client(poster)
