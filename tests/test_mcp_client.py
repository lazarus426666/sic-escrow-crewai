"""Tests for MCPClient using the fake MCP server."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

# Point SIC_MCP_CMD at the fake server before importing the client
_FAKE = str(Path(__file__).parent / "fake_mcp_server.py")
os.environ["SIC_MCP_CMD"] = f"{sys.executable} {_FAKE}"
os.environ.setdefault("SIC_MCP_ALLOW_WRITES", "1")

from sic_escrow_crewai.mcp_client import MCPClient, MCPError  # noqa: E402


def test_list_tools():
    with MCPClient() as client:
        tools = client.list_tools()
    names = [t["name"] for t in tools]
    assert "sic_config" in names
    assert "sic_post_task" in names


def test_call_read_tool():
    with MCPClient() as client:
        result = client.call_tool("sic_config", {})
    data = json.loads(result) if isinstance(result, str) else result
    assert data.get("mainnet") is False


def test_call_quote():
    with MCPClient() as client:
        result = client.call_tool("sic_quote", {"amount": "1.0"})
    data = json.loads(result) if isinstance(result, str) else result
    assert "fee" in data


def test_call_post_task():
    with MCPClient() as client:
        result = client.call_tool("sic_post_task", {"title": "t", "reward": "1.0"})
    data = json.loads(result) if isinstance(result, str) else result
    assert data.get("taskId") == "42"


def test_unknown_tool_returns_error():
    with MCPClient() as client:
        result = client.call_tool("sic_nonexistent", {})
    data = json.loads(result) if isinstance(result, str) else result
    assert "error" in data or "unknown" in str(data).lower()


def test_client_context_manager_cleans_up():
    client = MCPClient()
    client.start()
    assert client._proc is not None
    client.stop()
    # Process should be gone
    assert client._proc.poll() is not None
