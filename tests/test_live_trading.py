import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "user_data" / "strategies"))
sys.path.insert(0, str(ROOT / "scripts_cryptobot"))

import IchimokuStrongStrategy as strong  # noqa: E402
import IchimokuTrendStrategy as trend  # noqa: E402
from exchange import CheckFailed, check_private_key, generate_key_pair, spot_fees  # noqa: E402


def config(name: str) -> dict:
    return json.loads((ROOT / "user_data" / f"config.{name}.json").read_text())


@pytest.mark.parametrize("module", [trend, strong])
@pytest.mark.parametrize(("pair", "allowed"), [("BTC/USDT", True), ("BTC/EUR", True), ("ETH/EUR", False)])
def test_only_btc_is_traded_whatever_the_quote_currency(monkeypatch, module, pair, allowed):
    monkeypatch.setattr(module.Trade, "get_trades_proxy", staticmethod(lambda **_: []))
    cls = getattr(module, module.__name__)
    strategy = cls.__new__(cls)
    result = strategy.confirm_trade_entry(
        pair=pair, order_type="limit", amount=0.001, rate=50_000, time_in_force="GTC",
        current_time=datetime.now(UTC), entry_tag=None, side="long",
    )
    assert result is allowed


def test_generated_key_is_accepted_even_after_a_round_trip_through_env():
    private, public = generate_key_pair()
    check_private_key(private.replace("\n", "\\n").replace("\\n", "\n"))
    assert public.startswith("-----BEGIN PUBLIC KEY-----")
    assert "PRIVATE" not in public


def test_invalid_private_key_error_does_not_leak_the_key():
    with pytest.raises(CheckFailed) as error:
        check_private_key("my-secret-value")
    assert "my-secret-value" not in str(error.value)


def test_spot_fees_use_the_current_tier_of_the_account():
    # Sample response of the Revolut X documentation ("Get fee tiers")
    response = {"data": [
        {"type": "futures", "current_tier": 0, "tiers": [
            {"tier": 0, "maker_fee": "0.0001", "taker_fee": "0.0009"}]},
        {"type": "spot", "current_tier": 1, "tiers": [
            {"tier": 0, "maker_fee": "0", "taker_fee": "0.0010"},
            {"tier": 1, "maker_fee": "0", "taker_fee": "0.0008"}]},
    ]}
    assert spot_fees(response) == (0.0, 0.0008)


def test_real_orders_are_opt_in_and_capped():
    assert config("dryrun")["dry_run"] is True
    live = config("live")
    assert live["dry_run"] is False
    assert live["available_capital"] == 100 and live["max_open_trades"] == 1
    assert live["exchange"]["name"] == "revolutx"
    assert live["stake_currency"] == "EUR"
    assert live["exchange"]["pair_whitelist"] == ["BTC/EUR"]


def test_live_stoploss_is_a_market_order():
    # Not placed on the exchange (unsupported by the connector), so it must at least fill at once
    order_types = config("live")["order_types"]
    assert order_types["stoploss"] == "market"
    assert order_types["stoploss_on_exchange"] is False
