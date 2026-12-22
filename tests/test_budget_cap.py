"""Budget-cap + dry-run contract tests (stdlib only, no network, no npm)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

_FAKE = str(Path(__file__).resolve().parent / "fake_mcp_server.py")


def _fake_cmd() -> str:
    return f"{sys.executable} {_FAKE}"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SIC_MCP_CMD", _fake_cmd())
    monkeypatch.setenv("SIC_MCP_ALLOW_WRITES", "1")
    monkeypatch.delenv("SIC_MCP_MAX_TASK_USDC", raising=False)
    monkeypatch.delenv("SIC_PRIVATE_KEY", raising=False)
    monkeypatch.setenv("SIC_PRIVATE_KEY", "0x" + "ab" * 32)


def test_cap_blocks_over_limit(monkeypatch):
    from sic_escrow_crewai.tools import check_budget_cap

    monkeypatch.setenv("SIC_MCP_MAX_TASK_USDC", "5")
    with pytest.raises(ValueError):
        check_budget_cap("sic_post_task", {"amount": "10.0"})


def test_cap_allows_under_and_at_limit(monkeypatch):
    from sic_escrow_crewai.tools import check_budget_cap

    monkeypatch.setenv("SIC_MCP_MAX_TASK_USDC", "5")
    check_budget_cap("sic_post_task", {"amount": "4.99"})
    check_budget_cap("sic_post_task", {"amount": "5.0"})


def test_cap_ignores_read_tools(monkeypatch):
    from sic_escrow_crewai.tools import check_budget_cap

    monkeypatch.setenv("SIC_MCP_MAX_TASK_USDC", "0.001")
    check_budget_cap("sic_quote", {"amount": "999.0"})


def test_cap_unset_is_noop():
    from sic_escrow_crewai.tools import check_budget_cap

    check_budget_cap("sic_post_task", {"amount": "999999.0"})


def test_write_tools_gated_without_allow_writes(monkeypatch):
    from sic_escrow_crewai.tools import get_tools
    from sic_escrow_crewai.mcp_client import MCPClient

    monkeypatch.setenv("SIC_MCP_ALLOW_WRITES", "0")
    with MCPClient() as client:
        names = {t.name for t in get_tools(client)}
    assert "sic_read_task" in names or "sic_list_tasks" in names
    assert "sic_post_task" not in names


def test_private_key_redacted_in_tool_output(monkeypatch):
    from sic_escrow_crewai.tools import get_tools
    from sic_escrow_crewai.mcp_client import MCPClient

    key = os.environ["SIC_PRIVATE_KEY"]
    with MCPClient() as client:
        tools = {t.name: t for t in get_tools(client)}
    out = tools["sic_config"].run({})
    assert key not in out


def test_offline_roundtrip_accepts_string_read_task_payload(monkeypatch):
    from sic_escrow_crewai import crew

    monkeypatch.setenv("SIC_MCP_ALLOW_WRITES", "1")

    class StubClient:
        def __init__(self, key: str):
            self.key = key
        def start(self):
            return None
        def stop(self):
            return None

    def fake_client_for_key(key: str):
        return StubClient(key)

    def fake_call(client, tool_name: str, args, *, dry_run: bool):
        if tool_name == "sic_quote":
            return {"fee": "0.005"}
        if tool_name == "sic_post_task":
            return {"taskId": "42", "txHash": "0xabc"}
        if tool_name in {"sic_claim", "sic_submit", "sic_accept"}:
            return {"txHash": f"0x{tool_name}"}
        if tool_name == "sic_read_task":
            return "Accepted"
        raise AssertionError(tool_name)

    monkeypatch.setattr(crew, "_client_for_key", fake_client_for_key)
    monkeypatch.setattr(crew, "_close_client", lambda client: None)
    monkeypatch.setattr(crew, "_call", fake_call)

    results = crew.run_offline_roundtrip(dry_run=False)
    assert results["sic_read_task"] == "Accepted"
