#!/usr/bin/env bash
# Switch the dry-run bot to a scenario (or back to the default strategy) and restart it.
# The choice is saved in .env so it survives `docker compose up -d` and reboots.
# Usage:
#   scripts/dry-run.sh <scenario>     e.g. scripts/dry-run.sh ichimoku_macd
#   scripts/dry-run.sh --default      back to IchimokuTrendStrategy
set -euo pipefail
cd "$(dirname "$0")/.."

ARG="${1:?usage: scripts/dry-run.sh <scenario>|--default}"
touch .env

MODE="$({ grep '^TRADING_MODE=' .env || true; } | tail -n 1 | cut -d= -f2-)"
if [ -n "$MODE" ] && [ "$MODE" != "dryrun" ]; then
  echo "Refused: the bot is in $MODE mode, this would change the strategy trading on the exchange."
  echo "Go back to dry-run first: scripts/live.sh off"
  exit 1
fi

set_env() {
  local key="$1" value="$2"
  grep -v "^${key}=" .env > .env.tmp || true
  [ -n "$value" ] && echo "${key}=${value}" >> .env.tmp
  mv .env.tmp .env
}

if [ "$ARG" = "--default" ]; then
  set_env STRATEGY ""
  set_env SCENARIO_CONFIG ""
  echo "Dry-run: default strategy (IchimokuTrendStrategy)"
else
  FILE="user_data/scenarios/${ARG%.json}.json"
  [ -f "$FILE" ] || { echo "unknown scenario: $FILE"; ls user_data/scenarios; exit 1; }
  set_env STRATEGY PlaygroundStrategy
  set_env SCENARIO_CONFIG "/freqtrade/$FILE"
  echo "Dry-run: PlaygroundStrategy with $FILE"
fi

docker compose up -d --force-recreate freqtrade
echo "Logs: docker compose logs -f freqtrade"
