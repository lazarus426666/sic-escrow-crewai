#!/usr/bin/env bash
# Offline, deterministic demo: uses an existing local anvil + deployment when
# available, otherwise deploys locally, then runs the two-party escrow round trip.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"

foundry_bin="${SIC_FOUNDRY_BIN:-/srv/workspace/anvil-lab/.foundry/bin}"
if [[ -d "$foundry_bin" ]]; then
  export PATH="$foundry_bin:$PATH"
fi

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

deploy_env="$here/artifacts/deploy.env"
if [[ -f "$deploy_env" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$deploy_env"
  set +a
elif [[ -x ./scripts/deploy_local.sh ]]; then
  echo "[run.sh] artifacts/deploy.env missing — deploying mock USDC + escrow"
  ./scripts/deploy_local.sh
  if [[ -f "$deploy_env" ]]; then
    set -a
    # shellcheck disable=SC1090
    . "$deploy_env"
    set +a
  fi
fi

export PYTHONPATH="$here/src${PYTHONPATH:+:$PYTHONPATH}"

rpc_url="${SIC_RPC_URL:-http://127.0.0.1:8545}"
have_foundry=0
if command -v anvil >/dev/null 2>&1 && command -v forge >/dev/null 2>&1; then
  have_foundry=1
fi

if [[ "$have_foundry" == "1" ]]; then
  if ! curl -sS -m 2 -X POST -H 'content-type: application/json' \
      --data '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' \
      "$rpc_url" >/dev/null 2>&1; then
    echo "[run.sh] starting local anvil"
    anvil --silent > anvil.log 2>&1 &
    for _ in $(seq 1 30); do
      sleep 1
      curl -sS -m 2 -X POST -H 'content-type: application/json' \
        --data '{"jsonrpc":"2.0","id":1,"method":"eth_chainId","params":[]}' \
        "$rpc_url" >/dev/null 2>&1 && break
    done
  fi

  if [[ ! -f "$deploy_env" ]] && [[ -x ./scripts/deploy_local.sh ]]; then
    echo "[run.sh] deploying mock USDC + escrow"
    ./scripts/deploy_local.sh
    if [[ -f "$deploy_env" ]]; then
      set -a
      # shellcheck disable=SC1090
      . "$deploy_env"
      set +a
    fi
  fi

  SIC_MCP_ALLOW_WRITES="${SIC_MCP_ALLOW_WRITES:-1}" exec python3 -m sic_escrow_crewai.cli demo --offline
fi

echo "[run.sh] anvil/forge not found — falling back to --dry-run"
SIC_MCP_ALLOW_WRITES="${SIC_MCP_ALLOW_WRITES:-1}" exec python3 -m sic_escrow_crewai.cli demo --offline --dry-run
