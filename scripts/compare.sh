#!/usr/bin/env bash
# Compare scenarios side by side (one line each), sorted by profit.
# Usage: scripts/compare.sh [timerange] [scenario ...]
#   no scenario given = every file in user_data/scenarios/
# Examples:
#   scripts/compare.sh
#   scripts/compare.sh 20210301-20241231
#   scripts/compare.sh 20250101- baseline ichimoku_macd ichimoku_rsi
set -euo pipefail
cd "$(dirname "$0")/.."

TIMERANGE="${1:-20250101-}"
shift || true
if [ "$#" -gt 0 ]; then
  SCENARIOS=("$@")
else
  SCENARIOS=()
  for f in user_data/scenarios/*.json; do SCENARIOS+=("$(basename "$f" .json)"); done
fi

field() { grep -m1 "$1" <<<"$2" | awk -F'│' '{print $3}' | xargs; }

RESULTS=$(mktemp)
echo "Timerange $TIMERANGE, BTC/USDT, wallet 100 USDT, fees 0.1 %" >&2
for s in "${SCENARIOS[@]}"; do
  file="user_data/scenarios/${s%.json}.json"
  [ -f "$file" ] || { echo "skip unknown scenario $s" >&2; continue; }
  echo "  running $s..." >&2
  out=$(docker compose run --rm freqtrade backtesting \
    --config /freqtrade/user_data/config.json --config "/freqtrade/$file" \
    --strategy PlaygroundStrategy --timerange "$TIMERANGE" \
    --fee 0.001 --export none 2>&1 || true)
  err=$(grep -m1 -E "ERROR|Error:|Traceback" <<<"$out" | cut -c1-90 || true)
  if [ -n "$err" ]; then
    printf "%s\t-\t-\t-\t-\t-\t-\t%s\n" "$s" "$err" >> "$RESULTS"
    continue
  fi
  tf=$(python3 -c "import json;print(json.load(open('$file')).get('timeframe','4h'))")
  trades=$(field "Total/Daily Avg Trades" "$out" | cut -d/ -f1 | xargs)
  profit=$(field "Total profit %" "$out" | tr -d '%')
  pf=$(field "Profit factor" "$out")
  dd=$(grep -m1 "Absolute drawdown  " <<<"$out" | sed -E 's/.*\(([0-9.]+)%\).*/\1/')
  market=$(field "Market change" "$out" | tr -d '%')
  printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t\n" "$s" "$tf" "${trades:-0}" "${profit:--}" "${pf:--}" "${dd:--}" "${market:--}" >> "$RESULTS"
done

printf "\n%-22s %-4s %7s %9s %6s %7s %9s\n" scenario tf trades profit% pf dd% market%
sort -t$'\t' -k4 -g -r "$RESULTS" | while IFS=$'\t' read -r s tf trades profit pf dd market err; do
  printf "%-22s %-4s %7s %9s %6s %7s %9s %s\n" "$s" "$tf" "$trades" "$profit" "$pf" "$dd" "$market" "$err"
done
rm -f "$RESULTS"
