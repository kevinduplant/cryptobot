"""
Revolut X API helper, run inside the freqtrade container by scripts/live.sh. Loads the same
config files and the same Freqtrade exchange class as the bot, so what works here works there.

  keygen       create the Ed25519 key pair that signs API requests (nothing is sent anywhere)
  check        read-only: credentials, balance, real fees, market. Places no order.
  test-order   real account: limit buy 20 % below the market, then cancel. Nothing is bought.
  open-trades  print the number of trades still open in the live bot database.
"""

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

USER_DATA = Path("/freqtrade/user_data")
CONFIG_FILES = ["config.json", "config.live.json"]
LIVE_DB = USER_DATA / "tradesv3.live.sqlite"
# Backtested over 2025-01 -> 2026-12: +35.7 % at 0.1 % fee, +4.6 % at 0.35 %, -1.7 % at 0.4 %
MAX_REASONABLE_FEE = 0.0025
TEST_ORDER_QUOTE = 5.0
TEST_ORDER_DISCOUNT = 0.20
# A buy also pays its fee: a balance of exactly `available_capital` could be refused
BALANCE_MARGIN = 1.01


class CheckFailed(Exception):
    pass


def generate_key_pair() -> tuple[str, str]:
    """Return (private, public) Ed25519 keys, PEM encoded."""
    from cryptography.hazmat.primitives import serialization as s
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption())
    public = key.public_key().public_bytes(s.Encoding.PEM, s.PublicFormat.SubjectPublicKeyInfo)
    return private.decode().strip(), public.decode().strip()


def check_private_key(pem: str) -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    try:
        key = load_pem_private_key(pem.encode(), None)
    except Exception:  # never echo the original error: it could quote the key
        raise CheckFailed("FREQTRADE__EXCHANGE__PRIVATE_KEY is not a valid PEM key") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise CheckFailed("FREQTRADE__EXCHANGE__PRIVATE_KEY is not an Ed25519 key")


def spot_fees(response: dict) -> tuple[float, float]:
    """Return (maker, taker) of the account from the 'Get fee tiers' endpoint."""
    spot = next(product for product in response["data"] if product["type"] == "spot")
    tier = next(tier for tier in spot["tiers"] if tier["tier"] == spot["current_tier"])
    return float(tier["maker_fee"]), float(tier["taker_fee"])


def load_config() -> dict:
    from freqtrade.configuration import Configuration
    from freqtrade.enums import RunMode

    files = [str(USER_DATA / name) for name in CONFIG_FILES]
    config = Configuration({"config": files}, RunMode.UTIL_NO_EXCHANGE).get_config()
    if config["dry_run"]:
        raise CheckFailed("dry_run is still true: look for FREQTRADE__DRY_RUN in .env.")
    missing = [
        f"FREQTRADE__EXCHANGE__{name}"
        for name in ("KEY", "PRIVATE_KEY")
        if not config["exchange"].get(name.lower())
    ]
    if missing:
        raise CheckFailed(f"missing in .env: {', '.join(missing)}")
    check_private_key(config["exchange"]["private_key"])
    return config


def load_exchange(config: dict):
    from freqtrade.resolvers import ExchangeResolver

    return ExchangeResolver.load_exchange(config, validate=True)


def check(config: dict, exchange) -> None:
    api = exchange._api
    pair = config["exchange"]["pair_whitelist"][0]
    stake = config["stake_currency"]
    capital = config["available_capital"]
    errors, warnings = [], []

    free = float(exchange.get_balances().get(stake, {}).get("free") or 0)
    print(f"Account     {exchange.name}, API key accepted")
    print(f"Balance     {free:.2f} {stake} free, the bot uses at most {capital} {stake}")
    ticker = exchange.fetch_ticker(pair)
    min_stake = exchange.get_min_pair_stake_amount(pair, ticker["last"], -0.10) or 0
    if free < max(min_stake, 1):
        errors.append(f"Not enough {stake}: {free:.2f} free. Deposit {stake} on Revolut X first.")
    elif free < capital * BALANCE_MARGIN:
        warnings.append(
            f"Keep at least {capital * BALANCE_MARGIN:.0f} {stake} to trade {capital} {stake}: "
            "orders also pay a fee, and a smaller balance means smaller or refused trades."
        )

    # Not wrapped by ccxt: signed GET on the documented endpoint
    maker, taker = spot_fees(api.request("1.0/configuration/fees/tiers", ["private"], "GET"))
    print(f"Fees        maker {maker:.3%}, taker {taker:.3%} (backtests use 0.100%)")
    if max(maker, taker) > MAX_REASONABLE_FEE:
        warnings.append(
            "Fees are far above the 0.10% used in the README backtests: most of the "
            "backtested profit disappears (see README, 'Trading réel')."
        )
    spread = ticker["ask"] / ticker["bid"] - 1
    print(f"Market      {pair} bid {ticker['bid']}, ask {ticker['ask']}, spread {spread:.3%}")

    for message in warnings:
        print(f"WARNING     {message}")
    if errors:
        raise CheckFailed(" ".join(errors))
    print("OK          API ready. No order was placed.")


def test_order(config: dict, exchange) -> None:
    pair = config["exchange"]["pair_whitelist"][0]
    bid = exchange.fetch_ticker(pair)["bid"]
    rate = exchange.price_to_precision(pair, bid * (1 - TEST_ORDER_DISCOUNT))
    amount = exchange.amount_to_precision(pair, TEST_ORDER_QUOTE / rate)

    order_id = exchange.create_order(
        pair=pair, ordertype="limit", side="buy", amount=amount, rate=rate, leverage=1.0
    )["id"]
    print(f"BUY         limit order {order_id}: {amount} at {rate} (market {bid})")
    try:
        order = exchange.fetch_order(order_id, pair)
        print(f"FETCH       status {order['status']}, filled {order['filled']}")
    finally:
        try:
            exchange.cancel_order(order_id, pair)
            order = exchange.fetch_order(order_id, pair)
        except Exception as error:
            raise CheckFailed(
                f"order {order_id} may still be OPEN, cancel it in the Revolut X app ({error})"
            ) from error
    print(f"CANCEL      status {order['status']}, filled {order['filled']}")
    if order["status"] != "canceled" or order["filled"]:
        raise CheckFailed(f"unexpected state for order {order_id}, check it in the Revolut X app")
    print("OK          The bot can place, read and cancel orders. Nothing was bought.")


def open_trades() -> int:
    if not LIVE_DB.exists():
        return 0
    with sqlite3.connect(f"file:{LIVE_DB}?mode=ro", uri=True) as connection:
        return connection.execute("SELECT COUNT(*) FROM trades WHERE is_open = 1").fetchone()[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["keygen", "check", "test-order", "open-trades"])
    command = parser.parse_args().command
    logging.disable(logging.WARNING)  # keep the output to this script's own lines

    if command == "keygen":
        private, public = generate_key_pair()
        # First line: private key for .env, on one line. Then the public key.
        print(private.replace("\n", "\\n"))
        print(public)
        return 0
    if command == "open-trades":
        print(open_trades())
        return 0
    try:
        config = load_config()
        exchange = load_exchange(config)
        try:
            check(config, exchange) if command == "check" else test_order(config, exchange)
        finally:
            exchange.close()
    except Exception as error:  # one readable line instead of a traceback
        print(f"FAILED      {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
