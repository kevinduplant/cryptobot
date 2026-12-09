#!/usr/bin/env bash
# Backtest every ResearchStrategy variant on BTC/USDT for each timeframe.
# Usage: scripts/sweep.sh <timerange> [timeframes...]   e.g. scripts/sweep.sh 20250101- 1h 4h 1d
set -euo pipefail
cd "$(dirname "$0")/.."

TIMERANGE="$1"; shift
TIMEFRAMES=("${@:-1h 4h 1d}")
VARIANTS=(${VARIANTS_OVERRIDE:-ichi_kijun ichi_cloud ichi_tk_adx ichi_ema200 ema_cross supertrend supertrend_ema200 donchian macd_ema200 rsi_dip_trend})

printf "%-18s %-4s %7s %10s %8s %8s\n" variant tf trades profit_% pf dd_%
for tf in ${TIMEFRAMES[@]}; do
  for v in "${VARIANTS[@]}"; do
    tmp="user_data/config_research.json"
    echo "{\"stake_amount\": \"unlimited\", \"dry_run_wallet\": 100, \"max_open_trades\": 1, \"research_variant\": \"$v\"}" > "$tmp"
    out=$(docker compose run --rm freqtrade backtesting \
      --config /freqtrade/user_data/config.json --config "/freqtrade/$tmp" \
      --strategy ResearchStrategy --timeframe "$tf" --timerange "$TIMERANGE" \
      --fee 0.001 --export none 2>&1 || true)
    trades=$(grep -m1 "Total/Daily Avg Trades" <<<"$out" | awk -F'│' '{print $3}' | awk -F/ '{gsub(/ /,"",$1); print $1}')
    profit=$(grep -m1 "Total profit %" <<<"$out" | awk -F'│' '{gsub(/[ %]/,"",$3); print $3}')
    pf=$(grep -m1 "Profit factor" <<<"$out" | awk -F'│' '{gsub(/ /,"",$3); print $3}')
    dd=$(grep -m1 "Absolute drawdown  " <<<"$out" | sed -E 's/.*\(([0-9.]+)%\).*/\1/')
    err=$(grep -m1 -E "ERROR|Traceback" <<<"$out" || true)
    printf "%-18s %-4s %7s %10s %8s %8s %s\n" "$v" "$tf" "${trades:-0}" "${profit:--}" "${pf:--}" "${dd:--}" "${err:0:80}"
  done
done
rm -f user_data/config_research.json
