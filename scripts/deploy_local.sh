#!/usr/bin/env bash
# Deploy the upstream local MockUSDC + SICEscrow pair to Anvil.
# The key below is the public, valueless Anvil default key for account #0.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ART="$REPO_ROOT/artifacts"
UPSTREAM="${SIC_UPSTREAM_DIR:-/srv/workspace/anvil-lab/sic-escrow}"
RPC_URL="http://127.0.0.1:8545"
ANVIL_DEPLOYER_KEY="0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"

mkdir -p "$ART"
if [[ -d "${SIC_FOUNDRY_BIN:-/srv/workspace/anvil-lab/.foundry/bin}" ]]; then export PATH="${SIC_FOUNDRY_BIN:-/srv/workspace/anvil-lab/.foundry/bin}:$PATH"; fi

rpc_chain_id() {
    cast chain-id --rpc-url "$RPC_URL" 2>/dev/null
}

CHAIN_ID=""
if ! CHAIN_ID="$(rpc_chain_id)"; then
    nohup anvil --silent --port 8545 >"$ART/anvil.log" 2>&1 </dev/null &
    ANVIL_PID=$!
    printf '%s\n' "$ANVIL_PID" >"$ART/anvil.pid"

    # Poll eth_chainId for at most 30 seconds.
    for ((attempt = 0; attempt < 300; attempt++)); do
        if CHAIN_ID="$(rpc_chain_id)"; then
            break
        fi
        if ! kill -0 "$ANVIL_PID" 2>/dev/null; then
            break
        fi
        sleep 0.1
    done

    if [[ ! "$CHAIN_ID" =~ ^[0-9]+$ ]]; then
        printf 'Anvil did not become ready on %s; see %s\n' "$RPC_URL" "$ART/anvil.log" >&2
        exit 1
    fi
fi

# DeployLocal also sets the default caps and mints 10,000 mock USDC to Anvil #3.
# Keep compiler and broadcaster output out of stdout; it is useful for debugging.
(
    cd "$UPSTREAM"
    PRIVATE_KEY="$ANVIL_DEPLOYER_KEY" forge script script/DeployLocal.s.sol:DeployLocal \
        --broadcast \
        --rpc-url "$RPC_URL" \
        --non-interactive
) >"$ART/deploy.log" 2>&1

DEPLOY_JSON="$UPSTREAM/broadcast/DeployLocal.s.sol/$CHAIN_ID/run-latest.json"
if ! ADDRESS_LINES="$(python3 - "$DEPLOY_JSON" <<'PY'
import json
import re
import sys

with open(sys.argv[1], encoding="utf-8") as handle:
    run = json.load(handle)

addresses = {}
for tx in run.get("transactions", []):
    name = tx.get("contractName")
    address = tx.get("contractAddress", "")
    if name in {"MockUSDC", "SICEscrow"} and re.fullmatch(r"0x[0-9a-fA-F]{40}", address):
        addresses[name] = address

missing = {"MockUSDC", "SICEscrow"} - addresses.keys()
if missing:
    raise SystemExit(f"Missing deployed address(es) in broadcast: {', '.join(sorted(missing))}")
print(addresses["MockUSDC"])
print(addresses["SICEscrow"])
PY
)"; then
    printf 'Could not extract deployment addresses; see %s and %s\n' "$ART/deploy.log" "$DEPLOY_JSON" >&2
    exit 1
fi

mapfile -t DEPLOYED_ADDRESSES <<<"$ADDRESS_LINES"
USDC_ADDRESS="${DEPLOYED_ADDRESSES[0]:-}"
ESCROW_ADDRESS="${DEPLOYED_ADDRESSES[1]:-}"
if [[ ! "$USDC_ADDRESS" =~ ^0x[0-9a-fA-F]{40}$ ]] || [[ ! "$ESCROW_ADDRESS" =~ ^0x[0-9a-fA-F]{40}$ ]]; then
    printf 'Invalid deployment addresses; see %s\n' "$ART/deploy.log" >&2
    exit 1
fi

# Reject stale broadcast data or a reverted deployment before recording it.
for address in "$USDC_ADDRESS" "$ESCROW_ADDRESS"; do
    if [[ "$(cast code --rpc-url "$RPC_URL" "$address")" == "0x" ]]; then
        printf 'No contract bytecode at %s on %s\n' "$address" "$RPC_URL" >&2
        exit 1
    fi
done

umask 077
printf 'SIC_RPC_URL=%s\nSIC_USDC_ADDRESS=%s\nSIC_ESCROW_ADDRESS=%s\n' \
    "$RPC_URL" "$USDC_ADDRESS" "$ESCROW_ADDRESS" >"$ART/deploy.env.tmp"
chmod 600 "$ART/deploy.env.tmp"
mv -f "$ART/deploy.env.tmp" "$ART/deploy.env"
chmod 600 "$ART/deploy.env"

cat "$ART/deploy.env"
