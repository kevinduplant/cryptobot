#!/usr/bin/env bash
# Backtest one scenario with the full Freqtrade report.
# Usage: scripts/backtest.sh <scenario> [timerange]
#   scenario  name in user_data/scenarios/ (without .json), e.g. baseline, ichimoku_macd
#   timerange default 20250101-   (format YYYYMMDD-YYYYMMDD, open-ended allowed)
# Example: scripts/backtest.sh ichimoku_rsi 20240101-20250101
set -euo pipefail
cd "$(dirname "$0")/.."

SCENARIO="${1:?usage: scripts/backtest.sh <scenario> [timerange]}"
TIMERANGE="${2:-20250101-}"
FILE="user_data/scenarios/${SCENARIO%.json}.json"
[ -f "$FILE" ] || { echo "unknown scenario: $FILE"; ls user_data/scenarios; exit 1; }

echo "Scenario: $(python3 -c "import json;print(json.load(open('$FILE'))['scenario'].get('description',''))")"
docker compose run --rm freqtrade backtesting \
  --config /freqtrade/user_data/config.json --config "/freqtrade/$FILE" \
  --strategy PlaygroundStrategy --timerange "$TIMERANGE" \
  --fee 0.001 --export none 2>&1 | grep -v -E " - INFO - |^\s*$| Container "
