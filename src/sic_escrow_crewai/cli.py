"""Command-line interface for sic-escrow-crewai."""
from __future__ import annotations

import argparse
import json
import os
import sys


def _mask(val: str) -> str:
    if not val:
        return "(not set)"
    if len(val) <= 8:
        return "***"
    return val[:4] + "***" + val[-2:]


_ENV_VARS = [
    ("SIC_RPC_URL", False),
    ("SIC_ESCROW_ADDRESS", False),
    ("SIC_USDC_ADDRESS", False),
    ("SIC_MAINNET", False),
    ("SIC_MCP_ALLOW_WRITES", False),
    ("SIC_MCP_MAX_TASK_USDC", False),
    ("SIC_PRIVATE_KEY", True),
    ("SIC_MCP_CMD", False),
]


def cmd_doctor(_args: argparse.Namespace) -> int:
    print("Environment variable status:")
    print(f"  {'Variable':<28} {'Status'}")
    print(f"  {'-'*28} {'-'*20}")
    for name, secret in _ENV_VARS:
        val = os.environ.get(name, "")
        display = "(not set)" if not val else (_mask(val) if secret else val)
        print(f"  {name:<28} {display}")
    return 0


def cmd_tools(_args: argparse.Namespace) -> int:
    from .tools import _READ_TOOLS, _WRITE_TOOLS, _writes_enabled
    writes = _writes_enabled()
    print(f"Write tools enabled: {writes}")
    print("\nRead tools (always registered):")
    for t in _READ_TOOLS:
        print(f"  {t}")
    print(f"\nWrite tools ({'registered' if writes else 'gated — set SIC_MCP_ALLOW_WRITES=1'}):")
    for t in _WRITE_TOOLS:
        status = "registered" if writes else "disabled"
        print(f"  {t}  [{status}]")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    from .crew import RoundtripError, run_offline_roundtrip

    dry_run: bool = args.dry_run
    if dry_run:
        print("Running in --dry-run mode: write calls will be skipped.")

    print("Running deterministic offline escrow lifecycle...")
    try:
        results = run_offline_roundtrip(dry_run=dry_run)
    except RoundtripError as exc:
        print(f"Demo failed: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"Could not start MCP server: {exc}", file=sys.stderr)
        print("Ensure 'npx' is available or set SIC_MCP_CMD.", file=sys.stderr)
        return 1

    print("\nRound-trip results:")
    for step, result in results.items():
        print(f"  {step}: {json.dumps(result)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sic-crewai",
        description="sic-escrow-crewai: CrewAI + MCP integration for SIC escrow",
    )
    sub = parser.add_subparsers(dest="command")

    demo_p = sub.add_parser("demo", help="Run the offline round-trip demo")
    demo_p.add_argument("--offline", action="store_true", default=True, help="Use offline/stub mode (default)")
    demo_p.add_argument("--dry-run", action="store_true", default=False, help="Skip all write calls")

    sub.add_parser("tools", help="List registered tools")
    sub.add_parser("doctor", help="Print env var status")
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    dispatch = {
        "demo": cmd_demo,
        "tools": cmd_tools,
        "doctor": cmd_doctor,
    }
    if args.command not in dispatch:
        parser.print_help()
        sys.exit(2)
    sys.exit(dispatch[args.command](args))


if __name__ == "__main__":
    main()
