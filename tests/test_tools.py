"""Tests for tool registration, write-gating, and private-key redaction."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

_FAKE = str(Path(__file__).parent / "fake_mcp_server.py")
os.environ["SIC_MCP_CMD"] = f"{sys.executable} {_FAKE}"

from sic_escrow_crewai.mcp_client import MCPClient  # noqa: E402
from sic_escrow_crewai.tools import (  # noqa: E402
    _READ_TOOLS,
    _WRITE_TOOLS,
    _redact,
    _writes_enabled,
    get_tools,
)


def test_read_tools_always_registered():
    os.environ["SIC_MCP_ALLOW_WRITES"] = "0"
    with MCPClient() as client:
        tools = get_tools(client)
    names = [t.name for t in tools]
    for r in _READ_TOOLS:
        assert r in names, f"Read tool {r} missing"
    for w in _WRITE_TOOLS:
        assert w not in names, f"Write tool {w} should not be registered"


def test_write_tools_registered_when_enabled():
    os.environ["SIC_MCP_ALLOW_WRITES"] = "1"
    with MCPClient() as client:
        tools = get_tools(client)
    names = [t.name for t in tools]
    for w in _WRITE_TOOLS:
        assert w in names, f"Write tool {w} missing when writes enabled"
    # Restore
    os.environ["SIC_MCP_ALLOW_WRITES"] = "0"


def test_write_tool_blocked_when_disabled():
    os.environ["SIC_MCP_ALLOW_WRITES"] = "0"
    with MCPClient() as client:
        tools = get_tools(client)
    # Manually call a write tool via the client — should be blocked by run()
    # We need to get the tool from a writes-enabled set and call it
    os.environ["SIC_MCP_ALLOW_WRITES"] = "1"
    with MCPClient() as client2:
        write_tools = {t.name: t for t in get_tools(client2)}
    os.environ["SIC_MCP_ALLOW_WRITES"] = "0"
    result = write_tools["sic_post_task"].run("{}")
    assert "disabled" in result.lower() or "SIC_MCP_ALLOW_WRITES" in result


def test_private_key_redacted():
    os.environ["SIC_PRIVATE_KEY"] = "0xdeadbeefdeadbeef1234567890abcdef"
    text = "result contains 0xdeadbeefdeadbeef1234567890abcdef in output"
    redacted = _redact(text)
    assert "0xdeadbeefdeadbeef1234567890abcdef" not in redacted
    assert "REDACTED" in redacted
    del os.environ["SIC_PRIVATE_KEY"]


def test_redact_no_key_set():
    os.environ.pop("SIC_PRIVATE_KEY", None)
    text = "some output with no key"
    assert _redact(text) == text


def test_writes_enabled_flag():
    os.environ["SIC_MCP_ALLOW_WRITES"] = "1"
    assert _writes_enabled() is True
    os.environ["SIC_MCP_ALLOW_WRITES"] = "0"
    assert _writes_enabled() is False
    os.environ.pop("SIC_MCP_ALLOW_WRITES", None)
    assert _writes_enabled() is False
