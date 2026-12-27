#!/usr/bin/env bash
# Deploy the upstream local MockUSDC + SICEscrow pair to Anvil.
# The key below is the public, valueless Anvil default key for account #0.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ART="$REPO_ROOT/artifacts"
UPSTREAM="${SIC_UPSTREAM_DIR:-}"
UPSTREAM_URL="https://github.com/siccfo/sic-escrow.git"
UPSTREAM_PIN="834b12def092c0008672f57defca35391e0a1e04"
RPC_URL="${SIC_RPC_URL:-http://127.0.0.1:8545}"
ANVIL_DEPLOYER_KEY="0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80"

if [[ -n "${SIC_FOUNDRY_BIN:-}" ]]; then export PATH="$SIC_FOUNDRY_BIN:$PATH"; fi
for tool in git forge cast python3; do
    if ! command -v "$tool" >/dev/null; then
        printf 'Missing prerequisite: %s\n' "$tool" >&2
        exit 2
    fi
done

# Never broadcast using the public Anvil account on a non-local endpoint.
if [[ ! "$RPC_URL" =~ ^https?://(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?/?$ ]]; then
    echo 'SIC_RPC_URL must point to a loopback Anvil endpoint.' >&2
    exit 2
fi
if ! CHAIN_ID="$(cast chain-id --rpc-url "$RPC_URL" 2>/dev/null)"; then
    printf 'Start Anvil with default test accounts at %s and retry.\n' "$RPC_URL" >&2
    exit 1
fi
if [[ "$CHAIN_ID" != 31337 && "$CHAIN_ID" != 1337 ]]; then
    printf 'Expected Anvil chain ID 31337 or 1337; got %s.\n' "$CHAIN_ID" >&2
    exit 1
fi

if [[ -z "$UPSTREAM" ]]; then
    scratch="$(mktemp -d)"
    trap 'rm -rf -- "$scratch"' EXIT
    UPSTREAM="$scratch/sic-escrow"
    printf 'Fetching upstream sic-escrow at %s\n' "$UPSTREAM_PIN"
    git init --quiet "$UPSTREAM"
    git -C "$UPSTREAM" fetch --quiet --depth 1 "$UPSTREAM_URL" "$UPSTREAM_PIN"
    git -C "$UPSTREAM" checkout --quiet --detach FETCH_HEAD
fi
if [[ ! -f "$UPSTREAM/script/DeployLocal.s.sol" || ! -f "$UPSTREAM/foundry.lock" ]]; then
    echo 'SIC_UPSTREAM_DIR must point to a sic-escrow checkout with DeployLocal.s.sol and foundry.lock.' >&2
    exit 2
fi

. "$REPO_ROOT/scripts/prepare_foundry.sh"
mkdir -p "$ART"

# DeployLocal also sets the default caps and mints 10,000 mock USDC to Anvil #3.
# Keep compiler and broadcaster output out of stdout; it is useful for debugging.
if ! (
    cd "$UPSTREAM" || exit 1
    prepare_foundry || exit 1
    PRIVATE_KEY="$ANVIL_DEPLOYER_KEY" forge script script/DeployLocal.s.sol:DeployLocal \
        --broadcast \
        --rpc-url "$RPC_URL" \
        --non-interactive
) >"$ART/deploy.log" 2>&1; then
    printf 'Deployment failed; see %s (on NixOS, set FOUNDRY_SOLC to native solc 0.8.26).\n' "$ART/deploy.log" >&2
    exit 1
fi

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
printf 'SIC_RPC_URL=%q\nSIC_USDC_ADDRESS=%q\nSIC_ESCROW_ADDRESS=%q\n' \
    "$RPC_URL" "$USDC_ADDRESS" "$ESCROW_ADDRESS" >"$ART/deploy.env.tmp"
chmod 600 "$ART/deploy.env.tmp"
mv -f "$ART/deploy.env.tmp" "$ART/deploy.env"
chmod 600 "$ART/deploy.env"

cat "$ART/deploy.env"
