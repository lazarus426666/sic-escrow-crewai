#!/usr/bin/env python3
"""Fake MCP stdio server for testing.

Implements the JSON-RPC framing expected by MCPClient:
  - initialize -> result with serverInfo
  - notifications/initialized -> (no response)
  - tools/list -> list of fake tools
  - tools/call -> canned responses per tool name
  - notifications/cancelled -> (no response, exit)
"""
import json
import sys

TOOLS = [
    {"name": "sic_config",         "description": "Return current config"},
    {"name": "sic_quote",          "description": "Quote fees"},
    {"name": "sic_list_tasks",     "description": "List open tasks"},
    {"name": "sic_read_task",      "description": "Read a task"},
    {"name": "sic_preview_resolve","description": "Preview resolution"},
    {"name": "sic_post_task",      "description": "Post a new task"},
    {"name": "sic_assign_worker",  "description": "Assign a worker"},
    {"name": "sic_claim",          "description": "Claim a task"},
    {"name": "sic_submit",         "description": "Submit result"},
    {"name": "sic_accept",         "description": "Accept submission"},
    {"name": "sic_finalize",       "description": "Finalize task"},
    {"name": "sic_dispute",        "description": "Dispute a task"},
    {"name": "sic_resolve",        "description": "Resolve dispute"},
    {"name": "sic_refund",         "description": "Refund task"},
    {"name": "sic_cancel",         "description": "Cancel task"},
]

CANNED: dict = {
    "sic_config":          {"rpcUrl": "http://127.0.0.1:8545", "mainnet": False},
    "sic_quote":           {"fee": "0.005", "feePercent": "0.50"},
    "sic_list_tasks":      {"tasks": []},
    "sic_read_task":       {"taskId": "1", "status": "open"},
    "sic_preview_resolve": {"workerShare": "0.995"},
    "sic_post_task":       {"taskId": "42", "txHash": "0xabc"},
    "sic_assign_worker":   {"txHash": "0xdef"},
    "sic_claim":           {"txHash": "0x111"},
    "sic_submit":          {"txHash": "0x222"},
    "sic_accept":          {"txHash": "0x333"},
    "sic_finalize":        {"txHash": "0x444"},
    "sic_dispute":         {"txHash": "0x555"},
    "sic_resolve":         {"txHash": "0x666"},
    "sic_refund":          {"txHash": "0x777"},
    "sic_cancel":          {"txHash": "0x888"},
}


def send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main() -> None:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        method = msg.get("method", "")
        req_id = msg.get("id")

        if method == "initialize":
            send({"jsonrpc": "2.0", "id": req_id, "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "fake-sic-mcp", "version": "0.0.1"},
                "capabilities": {"tools": {}},
            }})
        elif method == "notifications/initialized":
            pass  # no response for notifications
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            params = msg.get("params", {})
            name = params.get("name", "")
            result_data = CANNED.get(name, {"error": f"unknown tool {name}"})
            send({"jsonrpc": "2.0", "id": req_id, "result": {
                "content": [{"type": "text", "text": json.dumps(result_data)}]
            }})
        elif method == "notifications/cancelled":
            break
        else:
            if req_id is not None:
                send({"jsonrpc": "2.0", "id": req_id,
                      "error": {"code": -32601, "message": f"Method not found: {method}"}})


if __name__ == "__main__":
    main()
