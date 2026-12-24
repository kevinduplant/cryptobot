#!/usr/bin/env bash
# Trade with real money through the Revolut X API (BTC/EUR) instead of the local simulation.
# The mode is saved in .env (TRADING_MODE), so it survives deploys and reboots.
# Usage:
#   scripts/live.sh keygen       create the key pair, save the private key in .env, show the public key
#   scripts/live.sh check        read-only API check: key, balance, fees, market
#   scripts/live.sh test-order   place a buy order 20 % below the market, then cancel it
#   scripts/live.sh live         run the bot with REAL money (asks for confirmation)
#   scripts/live.sh off          back to dry-run
#   scripts/live.sh status       current mode and strategy
set -euo pipefail
cd "$(dirname "$0")/.."

CONFIRM_PHRASE="REAL MONEY"

env_value() { { grep "^$1=" .env 2>/dev/null || true; } | tail -n 1 | cut -d= -f2-; }

current_mode() { local mode; mode="$(env_value TRADING_MODE)"; echo "${mode:-dryrun}"; }

set_env() {
  ( umask 077   # .env holds the API private key
    { grep -v "^$1=" .env 2>/dev/null || true; } > .env.tmp
    printf '%s=%s\n' "$1" "$2" >> .env.tmp )
  mv .env.tmp .env
}

exchange() {
  docker compose --progress quiet run --rm -T -v "$PWD/scripts:/scripts:ro" --entrypoint python \
    freqtrade /scripts/exchange.py "$@"
}

show_strategy() {
  local strategy scenario
  strategy="$(env_value STRATEGY)"
  scenario="$(env_value SCENARIO_CONFIG)"
  echo "Strategy: ${strategy:-IchimokuTrendStrategy (default)}${scenario:+, scenario $scenario}"
}

# The stoploss is managed by the bot, not by the exchange: without the bot, no protection.
confirm_leaving_open_trades() {
  local open
  [ "$(current_mode)" = "live" ] || return 0
  open="$(exchange open-trades)"
  [ "$open" != "0" ] || return 0
  echo "WARNING: $open real trade(s) still open. Once the bot leaves live mode, NOTHING protects"
  echo "them: no stoploss and no exit signal. Unfilled orders also stay active on Revolut X."
  read -r -p "Leave them open and switch anyway? [y/N] " answer
  [ "$answer" = "y" ] || { echo "Cancelled, still in live mode."; exit 1; }
}

start() {
  set_env TRADING_MODE "$1"
  docker compose up -d --force-recreate freqtrade
  echo "Mode: $1. Logs: docker compose logs -f freqtrade"
}

case "${1:-}" in
  keygen)
    if [ -n "$(env_value FREQTRADE__EXCHANGE__PRIVATE_KEY)" ]; then
      echo "Refused: .env already has a private key. Remove FREQTRADE__EXCHANGE__PRIVATE_KEY first."
      exit 1
    fi
    KEYS="$(exchange keygen)"
    set_env FREQTRADE__EXCHANGE__PRIVATE_KEY "\"$(printf '%s\n' "$KEYS" | head -n 1)\""
    echo "Private key saved in .env (never share it). Public key to paste in Revolut X:"
    echo
    printf '%s\n' "$KEYS" | tail -n +2
    ;;
  check|test-order)
    exchange "$1"
    ;;
  live)
    exchange check
    echo
    show_strategy
    echo "The bot will place REAL orders with REAL money on Revolut X, without asking again."
    echo "The stoploss only works while the bot is running and online."
    read -r -p "Type '$CONFIRM_PHRASE' to continue: " answer
    [ "$answer" = "$CONFIRM_PHRASE" ] || { echo "Cancelled, nothing changed."; exit 1; }
    start live
    ;;
  off)
    confirm_leaving_open_trades
    start dryrun
    ;;
  status)
    echo "Mode: $(current_mode)"
    show_strategy
    ;;
  *)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
