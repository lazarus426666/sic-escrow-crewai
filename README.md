# sic-escrow-crewai

CrewAI (Python) integration for the [`sic-escrow-mcp`](https://www.npmjs.com/package/sic-escrow-mcp)
MCP stdio server. Gives a CrewAI crew typed tools for the SIC escrow task lifecycle, with
read-only defaults, a USDC budget cap, and a deterministic offline demo that needs no LLM API key.

MIT licensed.

## Links

- **SIC upstream** (contracts, SDK, `sic-escrow-mcp` server): https://github.com/siccfo/sic-escrow
- **Live task board / explorer**: https://siccfo.github.io/sic-escrow/
- **MCP server on npm**: [`sic-escrow-mcp`](https://www.npmjs.com/package/sic-escrow-mcp) — run with `npx -y sic-escrow-mcp`
- **Bounty / integration thread**: https://github.com/siccfo/sic-escrow/issues/111
- **Integration README PR (upstream)**: https://github.com/siccfo/sic-escrow/pull/133

## Install

```bash
git clone https://github.com/lazarus426666/sic-escrow-crewai
cd sic-escrow-crewai
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

## Quickstart (local Anvil, one command)

Prerequisites: Python 3.10+, Git, Foundry (`anvil`, `forge`, `cast`), and
Node.js with `npx`. Start Anvil with its default test accounts before running
this command. No `.env`, upstream checkout, or LLM API key is required for the demo.
The first run needs network access to download contracts, build dependencies,
and the pinned MCP server.

```bash
./run.sh
```

The runner deploys fresh mock USDC and escrow contracts, then prints post →
claim → submit → accept and verifies the worker received `0.995000` mock USDC.
It uses deterministic MCP tool calls without LLM inference.

- `SIC_RPC_URL` defaults to `http://127.0.0.1:8545`. Set it for Anvil on a
  different local port; both deployment and the demo use this endpoint.
- When `SIC_UPSTREAM_DIR` is unset, the runner fetches a pinned public
  upstream commit into a temporary checkout and removes it after deployment.
  To reuse a checkout, set `SIC_UPSTREAM_DIR` to that same revision. No manual
  dependency setup is needed: missing libraries are fetched at the revisions
  in `foundry.lock`. Existing libraries must already match the lockfile.
- On NixOS, put a working `solc-0.8.26` (or `solc` reporting version `0.8.26`)
  on `PATH`, or set `FOUNDRY_SOLC` to the absolute path of that native binary.

## Demo output

```text
Round-trip results:
  sic_quote: {"amount": "1000000", "amountUsdc": "1.000000", "symbol": "USDC", "feeBps": 50, "fee": "5000", "feeUsdc": "0.005000", "workerNet": "995000", "workerNetUsdc": "0.995000", "withinSpendLimit": true, "withinTaskCap": true}
  sic_post_task: {"dryRun": false, "wouldCall": "postTask", "call": "postTask", "spec": "Deterministic offline escrow demo task", "worker": null, "amount": "1000000", "amountUsdc": "1.000000", "deadlineUnixSeconds": "1798009611", "fee": "5000", "feeUsdc": "0.005000", "workerNet": "995000", "workerNetUsdc": "0.995000", "needsApproval": true, "signerBalance": "10000000000", "taskId": "1", "tx": "0x85be41e7b3958e8498df6112c7df7b831df18356f1c2bb301ced876e7242bdb0"}
  sic_claim: {"dryRun": false, "taskId": "1", "tx": "0xeb1a29d632d25c164ab7efaf25d3f599006aaddb2e072143b4168b4f8bc75f0b", "status": "Assigned", "amount": "1000000"}
  sic_submit: {"dryRun": false, "taskId": "1", "result": "done", "tx": "0xdec1c822eed1ef22c4891e0418c5c92b8d6166d88902326a11fcbdf96f17d708", "status": "Submitted", "amount": "1000000"}
  sic_accept: {"dryRun": false, "taskId": "1", "tx": "0xf9e1016bd41c8d472187f61170fb73d79e53ab06b4eab0caa8829847e866109e", "status": "Accepted", "amount": "0"}
```
See `docs/DEMO_OUTPUT.txt` for the full transcript.

## Tools

Read tools are always registered. Write tools register only when `SIC_MCP_ALLOW_WRITES=1`.

| Tool | Kind | Notes |
| --- | --- | --- |
| `sic_config` | read | server + chain configuration summary |
| `sic_quote` | read | fee/payout preview |
| `sic_list_tasks` | read | task board listing |
| `sic_read_task` | read | single task detail |
| `sic_preview_resolve` | read | resolution preview |
| `sic_post_task` | write | cap-checked against `SIC_MCP_MAX_TASK_USDC` |
| `sic_assign_worker` | write | cap-checked |
| `sic_claim` | write | |
| `sic_submit` | write | |
| `sic_accept` | write | |
| `sic_finalize` | write | |
| `sic_dispute` / `sic_resolve` / `sic_refund` / `sic_cancel` | write | |

## Environment

| Variable | Required | Meaning |
| --- | --- | --- |
| `SIC_RPC_URL` | no for demo | JSON-RPC endpoint (demo default `http://127.0.0.1:8545`) |
| `SIC_UPSTREAM_DIR` | no | Reuse a checkout of the pinned upstream contract repo |
| `SIC_ESCROW_ADDRESS` | yes | deployed escrow contract |
| `SIC_USDC_ADDRESS` | yes | mock USDC contract |
| `SIC_PRIVATE_KEY` | write only | signer key; never printed or persisted |
| `SIC_MCP_ALLOW_WRITES` | no | `1` enables write tools (default read-only) |
| `SIC_MCP_MAX_TASK_USDC` | recommended | client-side cap on task amounts |
| `SIC_MAINNET` | no | must be `true` for Base mainnet; default refuses mainnet |
| `SIC_MCP_CMD` | no | override the MCP server command |

## Safety defaults

- Read-only unless `SIC_MCP_ALLOW_WRITES=1`.
- `SIC_MCP_MAX_TASK_USDC` enforced before any write call, in addition to the server-side check.
- `SIC_PRIVATE_KEY` is redacted from every tool result and never logged.
- Base mainnet is refused unless `SIC_MAINNET=true`.
- `--dry-run` validates arguments without submitting a transaction.

## Tests

```bash
make test    # stdlib + a fake MCP server; no network, no npm install
```

## Limitations

- A Base mainnet round trip requires a live `sic-escrow-mcp` server (`npx -y sic-escrow-mcp`), deployed contracts and `SIC_MAINNET=true`; write tools pass arguments through generically so the server remains the source of truth for argument validation.
