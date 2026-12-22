"""sic-escrow-crewai: CrewAI + MCP stdio integration for sic-escrow-mcp."""
from __future__ import annotations

__version__ = "0.1.0"

from .mcp_client import MCPClient, MCPError
from .tools import get_tools

__all__ = ["__version__", "MCPClient", "MCPError", "get_tools"]
