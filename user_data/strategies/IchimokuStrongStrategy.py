"""
Ichimoku strong-signal strategy, BTC only, spot, long, 4h.

Signal strength = how many of the 5 Ichimoku confirmations are true (0 to 5):
  1. close above the cloud top
  2. Tenkan above Kijun
  3. close above Kijun
  4. future cloud bullish (Senkou A > Senkou B)
  5. Chikou: close above the close 26 candles ago

Entry, on the candle where the state first becomes strong (score >= 4 and close above cloud),
and only if close is above the EMA200 (long-term uptrend filter):
  - score 5/5 -> stake 100 USDT
  - score 4/5 -> stake 50 USDT
Exit: close below the cloud bottom. Hard stop -8 %. At most one new entry per 6 hours.

Research (scripts/sweep.sh, BTC, 4h, fees 0.1 %): the EMA200 filter is what turns Ichimoku
positive in 2025-2026, and it stays positive on 2021-2024. Exiting on Kijun or using 1h loses.
"""

from datetime import datetime, timedelta

import talib.abstract as ta
from pandas import DataFrame, Series

from common_indicators import ichimoku_strength
from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy
from IchimokuStrategy import add_ichimoku

FULL_STAKE = 100.0
HALF_STAKE = 50.0


def entry_signals(df: DataFrame) -> tuple[Series, Series]:
    """Returns (full_stake_entry, half_stake_entry)."""
    strong = (df["strength"] >= 4) & (df["close"] > df["cloud_top"])
    fresh = strong & ~strong.shift(1, fill_value=False) & (df["close"] > df["ema200"])
    return fresh & (df["strength"] == 5), fresh & (df["strength"] == 4)


def exit_signal(df: DataFrame) -> Series:
    return df["close"] < df["cloud_bottom"]


class IchimokuStrongStrategy(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "4h"
    can_short = False
    # EMA200 is recursive: recursive-analysis showed 1.3 % drift at 250 candles, ~0 at 500+
    startup_candle_count = 600
    process_only_new_candles = True

    minimal_roi = {"0": 100}
    stoploss = -0.08
    use_exit_signal = True

    # Max one new entry per this many hours (rolling window, not calendar)
    entry_window_hours = 6

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        df = add_ichimoku(dataframe)
        df["strength"] = ichimoku_strength(df)
        df["ema200"] = ta.EMA(df, timeperiod=200)
        return df

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        full, half = entry_signals(dataframe)
        has_volume = dataframe["volume"] > 0
        dataframe.loc[full & has_volume, ["enter_long", "enter_tag"]] = (1, "strong_100")
        dataframe.loc[half & has_volume, ["enter_long", "enter_tag"]] = (1, "strong_50")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe.loc[exit_signal(dataframe) & (dataframe["volume"] > 0), ["exit_long", "exit_tag"]] = (
            1,
            "below_cloud",
        )
        return dataframe

    def custom_stake_amount(
        self, pair: str, current_time: datetime, current_rate: float, proposed_stake: float,
        min_stake: float | None, max_stake: float, leverage: float, entry_tag: str | None,
        side: str, **kwargs,
    ) -> float:
        desired = HALF_STAKE if entry_tag == "strong_50" else FULL_STAKE
        return min(desired, max_stake)

    def confirm_trade_entry(
        self, pair: str, order_type: str, amount: float, rate: float, time_in_force: str,
        current_time: datetime, entry_tag: str | None, side: str, **kwargs,
    ) -> bool:
        if pair.split("/")[0] != "BTC":
            return False
        since = current_time - timedelta(hours=self.entry_window_hours)
        return len(Trade.get_trades_proxy(open_date=since)) == 0
