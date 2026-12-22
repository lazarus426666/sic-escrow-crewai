"""Minimal MCP stdio JSON-RPC client for sic-escrow-mcp.

Spawns the MCP server process, performs the initialize handshake,
lists tools, and dispatches tool calls. All I/O is line-delimited JSON.
No secrets are logged.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_ARTIFACTS = Path("artifacts")
_DEFAULT_CMD = "npx -y sic-escrow-mcp"
_CALL_TIMEOUT = 30  # seconds per tool call
_INIT_TIMEOUT = 15  # seconds for initialize handshake


class MCPError(Exception):
    """Raised when the MCP server returns an error or times out."""


class MCPClient:
    """Synchronous MCP stdio client.

    Usage::

        with MCPClient() as client:
            tools = client.list_tools()
            result = client.call_tool("sic_config", {})
    """

    def __init__(self, cmd: str | None = None, log_file: str | None = None) -> None:
        raw_cmd = cmd or os.environ.get("SIC_MCP_CMD") or _DEFAULT_CMD
        self._cmd: list[str] = raw_cmd.split() if isinstance(raw_cmd, str) else list(raw_cmd)
        _ARTIFACTS.mkdir(exist_ok=True)
        self._log_path = log_file or str(_ARTIFACTS / "mcp_stderr.log")
        self._proc: subprocess.Popen[bytes] | None = None
        self._req_id = 0
        self._lock = threading.Lock()
        self._stderr_thread: threading.Thread | None = None
        self._log_fh: Any = None

    def __enter__(self) -> "MCPClient":
        self.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self.stop()

    def start(self) -> None:
        """Spawn the MCP server and complete the initialize handshake."""
        if self._proc is not None and self._proc.poll() is None:
            return

        self.stop()

        env = {**os.environ}
        self._log_fh = open(self._log_path, "ab")
        self._proc = subprocess.Popen(
            self._cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._log_fh,
            env=env,
        )
        self._stderr_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr_thread.start()
        self._initialize()

    def stop(self) -> None:
        """Send shutdown notification and terminate the process."""
        proc = self._proc
        if proc and proc.poll() is None:
            try:
                payload = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {}}
                line = json.dumps(payload) + "\n"
                if proc.stdin is not None and not proc.stdin.closed:
                    proc.stdin.write(line.encode())
                    proc.stdin.flush()
            except Exception:
                pass
            try:
                if proc.stdin is not None and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    pass
        if self._log_fh:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None
        self._stderr_thread = None

    def list_tools(self) -> list[dict[str, Any]]:
        """Return the list of tools advertised by the MCP server."""
        resp = self._rpc("tools/list", {})
        return resp.get("tools", [])

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Call a named tool and return its content payload."""
        resp = self._rpc("tools/call", {"name": name, "arguments": arguments})
        content = resp.get("content", [])
        if isinstance(content, list) and content:
            first = content[0]
            if isinstance(first, dict):
                return first.get("text", first)
        return content

    def _drain_stderr(self) -> None:
        """Background thread: drain stderr so the pipe never blocks."""
        pass

    def _next_id(self) -> int:
        with self._lock:
            self._req_id += 1
            return self._req_id

    def _send(self, obj: dict[str, Any]) -> None:
        if self._proc is None or self._proc.poll() is not None:
            self.start()
        if self._proc is None or self._proc.stdin is None or self._proc.stdin.closed:
            self.start()
        if self._proc is None or self._proc.stdin is None:
            raise MCPError("MCP process not started")
        line = json.dumps(obj) + "\n"
        self._proc.stdin.write(line.encode())
        self._proc.stdin.flush()

    def _recv(self, timeout: float) -> dict[str, Any]:
        """Read one JSON line from stdout within *timeout* seconds."""
        if self._proc is None or self._proc.stdout is None:
            raise MCPError("MCP process not started")
        deadline = time.monotonic() + timeout
        buf = b""
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise MCPError(f"MCP process exited with code {self._proc.returncode}")
            import select
            ready, _, _ = select.select([self._proc.stdout], [], [], 0.1)
            if ready:
                chunk = self._proc.stdout.read1(4096)  # type: ignore[attr-defined]
                if not chunk:
                    raise MCPError("MCP stdout closed unexpectedly")
                buf += chunk
                if b"\n" in buf:
                    line, _, buf = buf.partition(b"\n")
                    return json.loads(line.decode())
        raise MCPError(f"Timed out waiting for MCP response after {timeout}s")

    def _rpc(self, method: str, params: dict[str, Any], timeout: float = _CALL_TIMEOUT) -> dict[str, Any]:
        req_id = self._next_id()
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        resp = self._recv(timeout)
        if "error" in resp:
            err = resp["error"]
            raise MCPError(f"MCP error {err.get('code')}: {err.get('message')}")
        return resp.get("result", {})

    def _initialize(self) -> None:
        """Perform the MCP initialize / initialized handshake."""
        req_id = self._next_id()
        self._send({
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "sic-escrow-crewai", "version": "0.1.0"},
            },
        })
        resp = self._recv(_INIT_TIMEOUT)
        if "error" in resp:
            raise MCPError(f"Initialize failed: {resp['error']}")
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
